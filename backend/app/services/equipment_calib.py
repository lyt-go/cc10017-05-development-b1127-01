"""仪器标定领域服务"""
from __future__ import annotations

from app.services.base import BaseModuleService


class EquipmentCalibService(BaseModuleService):
    MODULE = "equipment_calib"
    ENTITY = "标定记录"
    LIST_FIELDS = ["仪器名称", "仪器编号", "标定证号", "标定日期", "标定结果", "有效期至", "标定人", "标定机构", "备注说明"]
    REQUIRED_FIELDS = ["仪器名称", "仪器编号", "标定日期"]
    STATUS_ORDER = ["待标定", "已标定", "已过期", "不合格"]
    ACTION_RULES = {"确认标定": "已标定", "标记过期": "已过期", "停用设备": "不合格"}
    NEGATIVE_ACTIONS = ["停用设备"]