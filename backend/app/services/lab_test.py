"""室内试验领域服务。

开始试验与提交报告不再是无条件状态流转，而是接入仪器准用凭证：
- 开始试验：按预约仪器与时段核验标定有效期、同机时段占用，签发/启用准用凭证；
- 提交报告：按实际采用的仪器和当次标定期核验，证号冻结进报告；
- 申请重做：保留原有状态流转。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class LabTestService(BaseModuleService):
    MODULE = "lab_test"
    ENTITY = "试验记录"
    LIST_FIELDS = [
        "试验编号", "样品编号", "试验项目", "试验方法", "试验结果", "试验人", "试验日期",
        "预约仪器编号", "备用仪器编号", "预约开始", "预约结束",
        "交付要求", "截止日期证明", "实际仪器编号", "报告标定证号", "备注说明",
    ]
    REQUIRED_FIELDS = ["试验编号", "样品编号", "试验项目"]
    STATUS_ORDER = ["待试验", "试验中", "已报告", "需重做"]
    ACTION_RULES = {"开始试验": "试验中", "提交报告": "已报告", "申请重做": "需重做"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict, str]:
        # 延迟导入，避免服务注册表初始化时的循环依赖
        from app.services.equipment_permit import EquipmentPermitService

        if action == "开始试验":
            return EquipmentPermitService().start_test(entry_id)
        if action == "提交报告":
            return EquipmentPermitService().submit_report(entry_id)
        return super().run_action(entry_id, action)
