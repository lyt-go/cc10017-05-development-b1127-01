"""室内试验仪器准用凭证专用接口。

通用资源路由只承担列表/登记/简单状态流转；开始试验、改约、提交报告这些
带仪器标定与时段占用核验的业务动作集中在本路由，路由层不做业务判断。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import (
    ActionResult,
    PermitApplyPayload,
    PermitReschedulePayload,
    PermitStartPayload,
)
from app.services.equipment_permit import EquipmentPermitService

router = APIRouter(prefix="/api/lab-tests", tags=["室内试验准用凭证"])


def _permit_service() -> EquipmentPermitService:
    return EquipmentPermitService()


@router.post("/{test_id}/permits", response_model=ActionResult)
def apply_permit(test_id: int, payload: PermitApplyPayload) -> ActionResult:
    """为一笔试验申请仪器准用凭证（可随报告送审）。"""
    entry, message = _permit_service().apply_permit(
        test_id=test_id,
        equipment_no=payload.equipment_no,
        operator=payload.operator,
        start=payload.start,
        end=payload.end,
        source=payload.source,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/{test_id}/permits", response_model=ActionResult)
def list_permits(test_id: int) -> ActionResult:
    """回查某笔试验的全部准用凭证（含已作废旧回执）。"""
    from app.store import store

    service = _permit_service()
    test = store.find("lab_test", test_id)
    if test is None:
        return ActionResult(ok=False, message=f"试验记录 {test_id} 不存在", entry=None)
    permits = service.permits_for_test(str(test.get("试验编号", "")))
    return ActionResult(
        ok=True,
        message=f"共 {len(permits)} 张凭证",
        entry={"permits": permits},
    )


@router.post("/{test_id}/start", response_model=ActionResult)
def start_test(test_id: int, payload: PermitStartPayload) -> ActionResult:
    """两名试验员办理开始试验：返回确切的获准或拒绝结果。"""
    entry, message = _permit_service().start_test(
        test_id, operator=payload.operator, equipment_no=payload.equipment_no,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/{test_id}/reschedule", response_model=ActionResult)
def reschedule(test_id: int, payload: PermitReschedulePayload) -> ActionResult:
    """把预约改约到备用仪器，原凭证作废并签发新凭证。"""
    entry, message = _permit_service().reschedule(
        test_id=test_id,
        new_equipment_no=payload.new_equipment_no,
        operator=payload.operator,
        reason=payload.reason,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/{test_id}/submit-report", response_model=ActionResult)
def submit_report(test_id: int) -> ActionResult:
    """提交报告：按实际采用仪器与当次标定核验，冻结证号。"""
    entry, message = _permit_service().submit_report(test_id)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
