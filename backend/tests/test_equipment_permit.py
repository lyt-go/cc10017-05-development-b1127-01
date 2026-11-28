"""仪器准用凭证业务场景测试。

覆盖题目规则：
1. 室内试验开始试验必须持有随报告送审的仪器准用凭证；
2. G01 现行标定 18:00 到期，甲 17:35 / 乙 17:38 两笔预约各 20 分钟，
   同一台仪器并发只允许一笔占用重叠时段；
3. 乙携带次日截止日期证明，普通交付的甲改约已标定的 G02；
4. 改约后从试验记录继续办理并取得 G02 新凭证，提交报告按实际仪器和标定期核验；
5. 已签发报告冻结当时证号，G01 后补新标定不得给旧报告重新署证；
6. 同名仪器证件不得串用；同一报告重复申请只生效一张凭证；
7. 换仪器后不得冒用 G01 旧回执；发给报告的证号必须对应实际完成的试验。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store import store

client = TestClient(app)

G01_OLD_CERT = "CAL-G01-202609"      # G01 现行标定，11-28 18:00 到期
G01_NEW_CERT = "CAL-G01-202611B"     # G01 18:30 后补标定
G02_CERT = "CAL-G02-202609"          # 备用仪器 G02 标定
JIA_NO = "SY-EVE-JIA"
YI_NO = "SY-EVE-YI"
OLD_TEST_NO = "SY-A1-01"


def _find_test(test_no: str) -> dict:
    rows = [t for t in store.rows("lab_test") if t.get("试验编号") == test_no]
    assert rows, f"种子数据缺少试验 {test_no}"
    return rows[0]


def _permits(test_no: str) -> list[dict]:
    return [p for p in store.rows("equipment_permit") if p.get("试验编号") == test_no]


def _active_permits(test_no: str) -> list[dict]:
    return [p for p in _permits(test_no) if p.get("status") != "已作废"]


@pytest.fixture
def fresh_seed():
    """每个用例前恢复内存仓库，保证用例之间互不污染。"""
    from app.seed import SEED_ROWS
    store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}
    yield
    store._tables = {name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()}


class TestEveningConflictScenario:
    """G01 两笔晚间预约的完整受理场景。"""

    def test_seed_fixtures_match_scenario(self, fresh_seed):
        jia = _find_test(JIA_NO)
        yi = _find_test(YI_NO)
        assert jia["预约仪器编号"] == "G01"
        assert yi["预约仪器编号"] == "G01"
        assert jia["预约开始"] == "2026-11-28T17:35"
        assert jia["预约结束"] == "2026-11-28T17:55"
        assert yi["预约开始"] == "2026-11-28T17:38"
        assert yi["预约结束"] == "2026-11-28T17:58"
        assert jia["交付要求"] == "普通交付"
        assert yi["交付要求"] == "次日必须出结果"
        assert yi["截止日期证明"]
        g01 = [c for c in store.rows("equipment_calib")
               if c["仪器编号"] == "G01" and c["标定证号"] == G01_OLD_CERT][0]
        assert g01["有效期至"] == "2026-11-28T18:00"

    def test_both_requests_on_g01_only_one_can_occupy(self, fresh_seed):
        """甲、乙分别请求开始试验：G01 重叠时段只能放行一笔，另一笔被明确拒绝。"""
        jia_id = _find_test(JIA_NO)["id"]
        yi_id = _find_test(YI_NO)["id"]

        first = client.post(f"/api/lab-tests/{jia_id}/start", json={"operator": "周试验员"})
        second = client.post(f"/api/lab-tests/{yi_id}/start", json={"operator": "吴试验员"})

        assert first.json()["ok"] is True
        assert second.json()["ok"] is False
        assert "占用" in second.json()["message"]

        jia = _find_test(JIA_NO)
        yi = _find_test(YI_NO)
        assert jia["status"] == "试验中"
        assert jia["实际仪器编号"] == "G01"
        # 乙仍停留在待试验，拿到确切的拒绝结果
        assert yi["status"] == "待试验"
        assert yi["实际仪器编号"] == ""

        jia_permit = _active_permits(JIA_NO)[0]
        assert jia_permit["仪器编号"] == "G01"
        assert jia_permit["标定证号"] == G01_OLD_CERT

    def test_priority_order_yi_first_then_jia_rejected(self, fresh_seed):
        """反过来乙先办理也成立：先到先得，后来者被拒，证明不是按项目偏向放行。"""
        jia_id = _find_test(JIA_NO)["id"]
        yi_id = _find_test(YI_NO)["id"]

        yi_start = client.post(f"/api/lab-tests/{yi_id}/start", json={"operator": "吴试验员"})
        jia_start = client.post(f"/api/lab-tests/{jia_id}/start", json={"operator": "周试验员"})

        assert yi_start.json()["ok"] is True
        assert jia_start.json()["ok"] is False
        assert _find_test(YI_NO)["实际仪器编号"] == "G01"
        assert _find_test(JIA_NO)["status"] == "待试验"

    def test_g01_calibration_expiry_blocks_slot_past_1800(self, fresh_seed):
        """若预约结束超过 18:00，G01 标定覆盖不到，直接拒绝而非占用仪器。"""
        jia = _find_test(JIA_NO)
        jia["预约开始"] = "2026-11-28T17:50"
        jia["预约结束"] = "2026-11-28T18:10"
        resp = client.post(f"/api/lab-tests/{jia['id']}/start", json={"operator": "周试验员"})
        assert resp.json()["ok"] is False
        assert "有效期" in resp.json()["message"]
        assert _find_test(JIA_NO)["status"] == "待试验"
        assert _active_permits(JIA_NO) == []

    def test_reschedule_jia_to_g02_issues_new_permit(self, fresh_seed):
        """甲改约已标定的 G02：原 G01 回执作废，新凭证指向 G02，试验记录可继续办理。"""
        jia_id = _find_test(JIA_NO)["id"]
        yi_id = _find_test(YI_NO)["id"]

        # 甲先申请到 G01 凭证（占住重叠时段），乙办理开始试验被挡
        applied = client.post(f"/api/lab-tests/{jia_id}/permits",
                              json={"equipment_no": "G01", "operator": "周试验员"})
        assert applied.json()["ok"] is True
        blocked_yi = client.post(f"/api/lab-tests/{yi_id}/start",
                                 json={"operator": "吴试验员"})
        assert blocked_yi.json()["ok"] is False

        # 普通交付的甲让出 G01，改约备用仪器 G02
        resched = client.post(
            f"/api/lab-tests/{jia_id}/reschedule",
            json={"new_equipment_no": "G02", "operator": "周试验员",
                  "reason": "G01时段让给次日截止项目，普通交付改约备用仪器"},
        )
        assert resched.json()["ok"] is True
        new_permit = resched.json()["entry"]
        assert new_permit["仪器编号"] == "G02"
        assert new_permit["标定证号"] == G02_CERT
        assert new_permit["来源"] == "改约新凭证"

        jia = _find_test(JIA_NO)
        assert jia["预约仪器编号"] == "G02"
        assert jia["status"] == "待试验"  # 改约不自动开始，从试验记录继续办理

        # G01 释放后，乙得以占用 G01 开始试验
        yi_start = client.post(f"/api/lab-tests/{yi_id}/start",
                               json={"operator": "吴试验员"})
        assert yi_start.json()["ok"] is True
        assert _find_test(YI_NO)["实际仪器编号"] == "G01"

        # 甲从试验记录继续办理开始试验，取得 G02 准用
        start = client.post(f"/api/lab-tests/{jia_id}/start", json={"operator": "周试验员"})
        assert start.json()["ok"] is True
        assert _find_test(JIA_NO)["实际仪器编号"] == "G02"

        # 旧 G01 回执保留但已作废，新凭证是唯一有效凭证
        permits = _permits(JIA_NO)
        assert len(permits) == 2
        assert len(_active_permits(JIA_NO)) == 1
        old = [p for p in permits if p["仪器编号"] == "G01"][0]
        assert old["status"] == "已作废"
        assert old["作废原因"]

    def test_yi_submits_report_with_g01_cert(self, fresh_seed):
        """乙占用 G01 完成试验后提交报告，报告冻结 G01 现行标定证号。"""
        yi_id = _find_test(YI_NO)["id"]
        client.post(f"/api/lab-tests/{yi_id}/start", json={"operator": "吴试验员"})
        submit = client.post(f"/api/lab-tests/{yi_id}/submit-report")
        assert submit.json()["ok"] is True
        yi = _find_test(YI_NO)
        assert yi["status"] == "已报告"
        assert yi["实际仪器编号"] == "G01"
        assert yi["报告标定证号"] == G01_OLD_CERT

    def test_jia_submits_report_with_g02_cert_after_reschedule(self, fresh_seed):
        """甲改约 G02 后提交报告，报告证号是 G02 标定证号，与乙的 G01 证号互不相同。"""
        jia_id = _find_test(JIA_NO)["id"]
        client.post(f"/api/lab-tests/{_find_test(YI_NO)['id']}/start",
                    json={"operator": "吴试验员"})
        client.post(f"/api/lab-tests/{jia_id}/reschedule",
                    json={"new_equipment_no": "G02", "operator": "周试验员"})
        client.post(f"/api/lab-tests/{jia_id}/start", json={"operator": "周试验员"})
        submit = client.post(f"/api/lab-tests/{jia_id}/submit-report")
        assert submit.json()["ok"] is True
        jia = _find_test(JIA_NO)
        assert jia["报告标定证号"] == G02_CERT
        assert jia["实际仪器编号"] == "G02"
        # 发给报告的证号对应各自实际完成的试验仪器
        assert jia["报告标定证号"] != _find_test(YI_NO).get("报告标定证号", "")

    def test_full_evening_flow_deterministic_outcome(self, fresh_seed):
        """端到端：乙（次日截止）占 G01、甲改约 G02，两份报告各冻结正确证号。"""
        jia_id = _find_test(JIA_NO)["id"]
        yi_id = _find_test(YI_NO)["id"]

        r_yi = client.post(f"/api/lab-tests/{yi_id}/start", json={"operator": "吴试验员"})
        r_jia_g01 = client.post(f"/api/lab-tests/{jia_id}/start",
                                json={"operator": "周试验员"})
        r_resched = client.post(
            f"/api/lab-tests/{jia_id}/reschedule",
            json={"new_equipment_no": "G02", "operator": "周试验员"})
        r_jia_g02 = client.post(f"/api/lab-tests/{jia_id}/start",
                                json={"operator": "周试验员"})

        assert r_yi.json()["ok"] is True
        assert r_jia_g01.json()["ok"] is False
        assert r_resched.json()["ok"] is True
        assert r_jia_g02.json()["ok"] is True

        client.post(f"/api/lab-tests/{yi_id}/submit-report")
        client.post(f"/api/lab-tests/{jia_id}/submit-report")

        assert _find_test(YI_NO)["报告标定证号"] == G01_OLD_CERT
        assert _find_test(JIA_NO)["报告标定证号"] == G02_CERT


class TestPermitRules:
    """凭证规则的针对性用例。"""

    def test_duplicate_apply_only_one_effective_permit(self, fresh_seed):
        """同一份报告重复申请准用，只生效一张凭证，第二次被拒绝。"""
        jia_id = _find_test(JIA_NO)["id"]
        first = client.post(f"/api/lab-tests/{jia_id}/permits",
                            json={"equipment_no": "G01", "operator": "周试验员"})
        second = client.post(f"/api/lab-tests/{jia_id}/permits",
                             json={"equipment_no": "G01", "operator": "周试验员"})
        assert first.json()["ok"] is True
        assert second.json()["ok"] is False
        assert "重复申请" in second.json()["message"]
        assert len(_active_permits(JIA_NO)) == 1

    def test_same_name_different_equipment_cert_not_shareable(self, fresh_seed):
        """G01/G02 名称相同但证件独立：G02 不能用 G01 的证件，G01 占用不影响 G02 受理。"""
        calibs_g02 = [c for c in store.rows("equipment_calib") if c["仪器编号"] == "G02"]
        calibs_g01 = [c for c in store.rows("equipment_calib") if c["仪器编号"] == "G01"]
        assert {c["仪器名称"] for c in calibs_g02} == {c["仪器名称"] for c in calibs_g01}
        # G02 的凭证只能挂 G02 自己的标定证号
        jia_id = _find_test(JIA_NO)["id"]
        resp = client.post(
            f"/api/lab-tests/{jia_id}/reschedule",
            json={"new_equipment_no": "G02", "operator": "周试验员"})
        permit = resp.json()["entry"]
        assert permit["标定记录id"] == calibs_g02[0]["id"]
        assert permit["标定证号"] not in {c["标定证号"] for c in calibs_g01}

    def test_cannot_reuse_g01_receipt_after_switching_equipment(self, fresh_seed):
        """改用 G02 后再拿 G01 申请会被拒，不得冒用旧回执。"""
        jia_id = _find_test(JIA_NO)["id"]
        client.post(f"/api/lab-tests/{jia_id}/permits",
                    json={"equipment_no": "G01", "operator": "周试验员"})
        client.post(f"/api/lab-tests/{jia_id}/reschedule",
                    json={"new_equipment_no": "G02", "operator": "周试验员"})
        cheat = client.post(f"/api/lab-tests/{jia_id}/permits",
                            json={"equipment_no": "G01", "operator": "周试验员"})
        assert cheat.json()["ok"] is False
        assert "旧回执" in cheat.json()["message"]

    def test_unknown_equipment_rejected(self, fresh_seed):
        jia_id = _find_test(JIA_NO)["id"]
        resp = client.post(f"/api/lab-tests/{jia_id}/permits",
                           json={"equipment_no": "G99", "operator": "周试验员"})
        assert resp.json()["ok"] is False
        assert "标定" in resp.json()["message"]

    def test_permits_lookup_returns_history(self, fresh_seed):
        """试验记录可回查全部凭证（含已作废旧回执）。"""
        jia_id = _find_test(JIA_NO)["id"]
        client.post(f"/api/lab-tests/{jia_id}/permits",
                    json={"equipment_no": "G01", "operator": "周试验员"})
        client.post(f"/api/lab-tests/{jia_id}/reschedule",
                    json={"new_equipment_no": "G02", "operator": "周试验员"})
        resp = client.get(f"/api/lab-tests/{jia_id}/permits")
        assert resp.status_code == 200
        permits = resp.json()["entry"]["permits"]
        assert len(permits) == 2
        assert {p["status"] for p in permits} == {"已作废", "待生效"}

    def test_start_without_valid_calibration_blocked(self, fresh_seed):
        """仪器在预约时刻没有合格标定，开始试验被拒绝且不产生占用。"""
        jia = _find_test(JIA_NO)
        jia["预约仪器编号"] = "EQUI-CPT-003"  # 待标定、无证号
        resp = client.post(f"/api/lab-tests/{jia['id']}/start",
                           json={"operator": "周试验员"})
        assert resp.json()["ok"] is False
        assert _active_permits(JIA_NO) == []


class TestIssuedReportFreeze:
    """已签发报告的证号冻结与后补标定隔离。"""

    def test_old_report_keeps_original_cert(self, fresh_seed):
        old = _find_test(OLD_TEST_NO)
        assert old["status"] == "已报告"
        assert old["报告标定证号"] == G01_OLD_CERT
        assert old["实际仪器编号"] == "G01"
        history = _permits(OLD_TEST_NO)
        assert len(history) == 1
        assert history[0]["标定证号"] == G01_OLD_CERT
        assert history[0]["实际使用"] is True

    def test_new_backdated_calibration_cannot_reissue_old_report(self, fresh_seed):
        """G01 后补新标定存在，但旧报告再次提交/申请凭证均被拒绝，证号不变。"""
        old = _find_test(OLD_TEST_NO)
        old_id = old["id"]

        resubmit = client.post(f"/api/lab-tests/{old_id}/submit-report")
        re_apply = client.post(f"/api/lab-tests/{old_id}/permits",
                               json={"equipment_no": "G01", "operator": "周试验员"})
        assert resubmit.json()["ok"] is False
        assert "冻结" in resubmit.json()["message"]
        assert re_apply.json()["ok"] is False
        assert "冻结" in re_apply.json()["message"]

        # 后补标定证号始终没有进入旧报告
        assert _find_test(OLD_TEST_NO)["报告标定证号"] == G01_OLD_CERT
        assert all(p["标定证号"] != G01_NEW_CERT for p in _permits(OLD_TEST_NO))

    def test_new_calibration_only_serves_tests_after_its_time(self, fresh_seed):
        """后补标定 18:30 生效，不能覆盖 17:35 的预约时段。"""
        from app.services.permit_rules import parse_dt, valid_calibration
        new_calib = [c for c in store.rows("equipment_calib")
                     if c["标定证号"] == G01_NEW_CERT][0]
        assert not valid_calibration(new_calib, parse_dt("2026-11-28T17:35"))
        assert valid_calibration(new_calib, parse_dt("2026-11-28T19:00"))

    def test_used_permit_cannot_be_voided(self, fresh_seed):
        """已实际用于试验的凭证不得作废；待生效凭证可以作废。"""
        jia_id = _find_test(JIA_NO)["id"]
        applied = client.post(f"/api/lab-tests/{jia_id}/permits",
                              json={"equipment_no": "G01", "operator": "周试验员"}).json()
        permit_id = applied["entry"]["id"]
        # 开始试验后凭证转为已生效并标记实际使用
        client.post(f"/api/lab-tests/{jia_id}/start", json={"operator": "周试验员"})
        resp = client.post(f"/api/equipment_permit/{permit_id}/actions",
                           json={"action": "作废凭证"})
        assert resp.json()["ok"] is False
        assert "实际完成" in resp.json()["message"]

    def test_generic_module_endpoint_serves_permit_list(self, fresh_seed):
        """准用凭证作为第19个模块接入统一资源路由，可列表、可筛选。"""
        resp = client.get("/api/equipment_permit")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1
        assert data["items"][0]["凭证编号"] == "PERMIT-0001"
