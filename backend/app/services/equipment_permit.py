"""仪器准用凭证领域服务。

准用凭证是室内试验开始试验与提交报告之间的仪器准入凭据：
- 开始试验前由试验员申请，系统按仪器标定有效期与同机时段占用情况决定是否签发；
- 一台仪器同一重叠时段只允许一笔试验占用（并发受理只放一笔）；
- 同一份报告重复申请只保留一张有效凭证，更换仪器必须先改约并取得新凭证；
- 提交报告时按实际采用的仪器与当次标定核验，证号冻结进报告，后补标定不得追溯署证。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.permit_rules import overlaps, parse_dt, valid_calibration
from app.store import store


class EquipmentPermitService(BaseModuleService):
    MODULE = "equipment_permit"
    ENTITY = "仪器准用凭证"
    LIST_FIELDS = [
        "凭证编号", "试验编号", "仪器编号", "仪器名称", "标定证号",
        "准用开始", "准用结束", "申请时间", "申请试验员",
        "截止日期证明", "来源", "作废原因", "实际使用", "备注说明",
    ]
    REQUIRED_FIELDS = ["凭证编号", "试验编号", "仪器编号", "标定证号", "准用开始", "准用结束"]
    STATUS_ORDER = ["待生效", "已生效", "已作废"]
    ACTION_RULES = {"作废凭证": "已作废"}
    NEGATIVE_ACTIONS = ["作废凭证"]

    # ---------- 基础查询 ----------
    def permits_for_test(self, test_no: str) -> list[dict[str, Any]]:
        return [p for p in store.rows(self.MODULE) if p.get("试验编号") == test_no]

    def active_permit_for_test(self, test_no: str) -> dict[str, Any] | None:
        for permit in self.permits_for_test(test_no):
            if permit.get("status") != "已作废":
                return permit
        return None

    def _next_permit_no(self) -> str:
        rows = store.rows(self.MODULE)
        return f"PERMIT-{max((int(r.get('id', 0)) for r in rows), default=0) + 1:04d}"

    def _find_calibration(self, calib_id: int) -> dict[str, Any] | None:
        return store.find("equipment_calib", calib_id)

    def _calibrations_for_equipment(self, equipment_no: str) -> list[dict[str, Any]]:
        return [
            c for c in store.rows("equipment_calib")
            if c.get("仪器编号") == equipment_no
        ]

    def _pick_calibration(self, equipment_no: str, at_time: datetime) -> dict[str, Any] | None:
        """挑选仪器在指定时刻可用的标定；多张同时有效时取标定日期最早的一张。"""
        candidates = [
            c for c in self._calibrations_for_equipment(equipment_no)
            if valid_calibration(c, at_time)
        ]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda c: parse_dt(c.get("标定日期")) or datetime.max,
        )

    def _occupied_by_other(
        self, equipment_no: str, start: datetime, end: datetime, test_no: str,
    ) -> dict[str, Any] | None:
        """返回同一仪器在重叠时段已占用（未作废）的他人凭证。"""
        for permit in store.rows(self.MODULE):
            if permit.get("status") == "已作废" or permit.get("仪器编号") != equipment_no:
                continue
            if permit.get("试验编号") == test_no:
                continue
            p_start = parse_dt(permit.get("准用开始"))
            p_end = parse_dt(permit.get("准用结束"))
            if p_start and p_end and overlaps(start, end, p_start, p_end):
                return permit
        return None

    # ---------- 核心业务动作 ----------
    def apply_permit(
        self,
        *,
        test_id: int,
        equipment_no: str,
        operator: str = "",
        start: str = "",
        end: str = "",
        source: str = "开始试验申请",
    ) -> tuple[dict[str, Any] | None, str]:
        """为一笔室内试验申请仪器准用凭证。"""
        test = store.find("lab_test", test_id)
        if test is None:
            return None, f"试验记录 {test_id} 不存在，无法申请准用凭证"
        test_no = str(test.get("试验编号", ""))
        if test.get("status") == "已报告":
            return None, f"试验 {test_no} 的报告已签发，仪器证号已冻结，不得再申请或替换凭证"

        slot_start = parse_dt(start) or parse_dt(test.get("预约开始"))
        slot_end = parse_dt(end) or parse_dt(test.get("预约结束"))
        if slot_start is None or slot_end is None or slot_end <= slot_start:
            return None, f"试验 {test_no} 缺少有效的预约时段，无法申请准用凭证"

        equipment_no = equipment_no.strip() or str(test.get("预约仪器编号", ""))
        if not equipment_no:
            return None, f"试验 {test_no} 未指定仪器，无法申请准用凭证"

        # 同一台同名仪器也以仪器编号为准，禁止用另一台同名称仪器的证件放行
        calib = self._pick_calibration(equipment_no, slot_start)
        if calib is None:
            return None, (
                f"仪器 {equipment_no} 在 {slot_start:%Y-%m-%d %H:%M} 没有合格且在有效期内的标定，"
                "不准开始试验"
            )
        if slot_end > (parse_dt(calib.get("有效期至")) or slot_end):
            return None, (
                f"仪器 {equipment_no} 标定 {calib.get('标定证号')} 有效期至 "
                f"{calib.get('有效期至')}，覆盖不到预约结束 {slot_end:%H:%M}，不准开始试验"
            )

        # 同一份报告重复申请只生效一张凭证；换仪器必须先改约，不得冒用旧回执
        existing = self.active_permit_for_test(test_no)
        if existing is not None:
            if existing.get("仪器编号") == equipment_no:
                return None, (
                    f"试验 {test_no} 已持有有效凭证 {existing.get('凭证编号')}，"
                    "同一份报告重复申请只生效一张凭证"
                )
            return None, (
                f"试验 {test_no} 已改用其他仪器，须先办理改约并取得新凭证，"
                f"不得冒用 {existing.get('凭证编号')} 旧回执"
            )

        occupier = self._occupied_by_other(equipment_no, slot_start, slot_end, test_no)
        if occupier is not None:
            return None, (
                f"仪器 {equipment_no} 在该重叠时段已被试验 {occupier.get('试验编号')} 的凭证 "
                f"{occupier.get('凭证编号')} 占用，同一台仪器并发只允许一笔试验，请改约其他仪器"
            )

        rows = store.rows(self.MODULE)
        permit = {
            "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
            "status": "待生效",
            "pending": True,
            "abnormal": False,
            "凭证编号": self._next_permit_no(),
            "试验编号": test_no,
            "仪器编号": equipment_no,
            "仪器名称": calib.get("仪器名称", ""),
            "标定记录id": calib.get("id"),
            "标定证号": calib.get("标定证号", ""),
            "准用开始": slot_start.strftime("%Y-%m-%dT%H:%M"),
            "准用结束": slot_end.strftime("%Y-%m-%dT%H:%M"),
            "申请时间": datetime.now().strftime("%Y-%m-%dT%H:%M"),
            "申请试验员": operator or str(test.get("试验人", "")),
            "截止日期证明": str(test.get("截止日期证明", "")),
            "来源": source,
            "作废原因": "",
            "实际使用": False,
            "备注说明": str(test.get("交付要求", "")),
        }
        rows.append(permit)
        return permit, f"凭证 {permit['凭证编号']} 已签发，准许 {test_no} 在本时段使用 {equipment_no}"

    def start_test(
        self, test_id: int, operator: str = "", equipment_no: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """办理开始试验：无有效凭证时先按预约仪器申请，再校验占用并置为试验中。"""
        test = store.find("lab_test", test_id)
        if test is None:
            return None, f"试验记录 {test_id} 不存在"
        test_no = str(test.get("试验编号", ""))
        if test.get("status") not in ("待试验", "需重做"):
            return None, f"试验 {test_no} 当前状态为「{test.get('status')}」，不能办理开始试验"

        target_equipment = equipment_no.strip() or str(test.get("预约仪器编号", ""))
        permit = self.active_permit_for_test(test_no)
        if permit is None:
            permit, message = self.apply_permit(
                test_id=test_id, equipment_no=target_equipment,
                operator=operator, source="开始试验申请",
            )
            if permit is None:
                return None, message
        elif permit.get("仪器编号") != target_equipment:
            return None, (
                f"试验 {test_no} 有效凭证 {permit.get('凭证编号')} 指向仪器 "
                f"{permit.get('仪器编号')}，与申请使用的 {target_equipment} 不一致，请先改约"
            )

        # 二次确认并发占用：同一仪器重叠时段只能有一笔试验占用
        slot_start = parse_dt(permit.get("准用开始"))
        slot_end = parse_dt(permit.get("准用结束"))
        occupier = self._occupied_by_other(
            str(permit.get("仪器编号")), slot_start, slot_end, test_no,
        )
        if occupier is not None:
            return None, (
                f"仪器 {permit.get('仪器编号')} 已被 {occupier.get('试验编号')} 占用，"
                "开始试验被拒绝，请改约备用仪器"
            )

        permit["status"] = "已生效"
        permit["pending"] = False
        permit["实际使用"] = True
        test["status"] = "试验中"
        test["pending"] = True
        test["abnormal"] = False
        test["实际仪器编号"] = permit.get("仪器编号")
        return test, (
            f"试验 {test_no} 获准开始，占用 {permit.get('仪器编号')}，"
            f"准用凭证 {permit.get('凭证编号')}（标定证号 {permit.get('标定证号')}）"
        )

    def reschedule(
        self,
        *,
        test_id: int,
        new_equipment_no: str,
        operator: str = "",
        reason: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """把预约改约到备用仪器：原凭证作废，并为新仪器签发新凭证，试验记录继续办理。"""
        test = store.find("lab_test", test_id)
        if test is None:
            return None, f"试验记录 {test_id} 不存在"
        test_no = str(test.get("试验编号", ""))
        new_equipment_no = new_equipment_no.strip()
        if not new_equipment_no:
            return None, "改约必须指定新的仪器编号"
        if new_equipment_no == str(test.get("预约仪器编号", "")):
            return None, f"新仪器 {new_equipment_no} 与原预约仪器相同，无需改约"

        old = self.active_permit_for_test(test_no)
        # 先核验新仪器在本时段可用且无人占用，再动旧凭证，避免改约后两头落空
        slot_start = parse_dt(test.get("预约开始"))
        slot_end = parse_dt(test.get("预约结束"))
        calib = self._pick_calibration(new_equipment_no, slot_start) if slot_start else None
        if calib is None:
            return None, f"备用仪器 {new_equipment_no} 在预约时段没有有效标定，无法改约"
        if slot_end and slot_end > (parse_dt(calib.get("有效期至")) or slot_end):
            return None, f"备用仪器 {new_equipment_no} 标定有效期覆盖不到预约结束，无法改约"
        occupier = self._occupied_by_other(new_equipment_no, slot_start, slot_end, test_no)
        if occupier is not None:
            return None, (
                f"备用仪器 {new_equipment_no} 在该时段已被 {occupier.get('试验编号')} 占用，无法改约"
            )

        if old is not None:
            old["status"] = "已作废"
            old["pending"] = False
            old["作废原因"] = reason or f"改约至 {new_equipment_no}，原仪器时段不可用"

        test["预约仪器编号"] = new_equipment_no
        test["实际仪器编号"] = ""
        permit, message = self.apply_permit(
            test_id=test_id, equipment_no=new_equipment_no,
            operator=operator, source="改约新凭证",
        )
        if permit is None:
            return None, message
        return permit, (
            f"试验 {test_no} 已改约 {new_equipment_no}，原凭证作废，"
            f"新凭证 {permit.get('凭证编号')}（标定证号 {permit.get('标定证号')}），可继续办理开始试验"
        )

    def submit_report(self, test_id: int) -> tuple[dict[str, Any] | None, str]:
        """提交报告：按实际采用的仪器与标定期核验，通过后把证号冻结进报告。"""
        test = store.find("lab_test", test_id)
        if test is None:
            return None, f"试验记录 {test_id} 不存在"
        test_no = str(test.get("试验编号", ""))
        if test.get("status") == "已报告":
            return None, f"试验 {test_no} 报告已签发，证号已冻结，后补标定不得重新署证"
        if test.get("status") != "试验中":
            return None, f"试验 {test_no} 尚未开始试验，不能提交报告"

        permit = self.active_permit_for_test(test_no)
        if permit is None:
            return None, f"试验 {test_no} 没有有效准用凭证，不能提交报告"
        actual_equipment = str(test.get("实际仪器编号") or permit.get("仪器编号"))
        if actual_equipment != str(permit.get("仪器编号")):
            return None, (
                f"试验 {test_no} 实际仪器 {actual_equipment} 与凭证 "
                f"{permit.get('凭证编号')} 的 {permit.get('仪器编号')} 不一致，禁止提交"
            )

        slot_start = parse_dt(permit.get("准用开始"))
        calib = self._find_calibration(int(permit.get("标定记录id", 0)))
        if calib is None or not valid_calibration(calib, slot_start):
            return None, (
                f"凭证 {permit.get('凭证编号')} 对应的标定在试验时段已失效，"
                "须按实际仪器重新取得有效凭证后再提交"
            )

        test["status"] = "已报告"
        test["pending"] = False
        test["abnormal"] = False
        test["实际仪器编号"] = actual_equipment
        # 证号冻结：报告只记录当时实际使用的标定证号
        test["报告标定证号"] = permit.get("标定证号")
        permit["status"] = "已生效"
        permit["pending"] = False
        permit["实际使用"] = True
        return test, (
            f"试验 {test_no} 报告已提交，冻结仪器 {actual_equipment} 的标定证号 "
            f"{permit.get('标定证号')}（凭证 {permit.get('凭证编号')}）"
        )

    def void_permit(self, permit_id: int, reason: str = "") -> tuple[dict[str, Any] | None, str]:
        """作废一张待生效凭证；已生效（已实际用于试验）的凭证不得作废。"""
        permit = store.find(self.MODULE, permit_id)
        if permit is None:
            return None, f"凭证 {permit_id} 不存在"
        if permit.get("status") == "已作废":
            return None, f"凭证 {permit.get('凭证编号')} 已是作废状态"
        if permit.get("实际使用"):
            return None, (
                f"凭证 {permit.get('凭证编号')} 已对应实际完成的试验，不得作废或替换"
            )
        permit["status"] = "已作废"
        permit["pending"] = False
        permit["作废原因"] = reason or "人工作废"
        return permit, f"凭证 {permit.get('凭证编号')} 已作废"

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "作废凭证":
            return self.void_permit(entry_id)
        return super().run_action(entry_id, action)
