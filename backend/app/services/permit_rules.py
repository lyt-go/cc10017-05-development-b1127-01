"""仪器准用凭证领域规则共享工具：时间解析、标定有效性与时段重叠判断。"""
from __future__ import annotations

from datetime import datetime
from typing import Any


def parse_dt(value: Any) -> datetime | None:
    """把 'YYYY-MM-DD' 或 'YYYY-MM-DDTHH:MM' 解析为 datetime；空值/非法值返回 None。"""
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def overlaps(start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime) -> bool:
    """半开区间 [start, end) 重叠判断：首尾相接不算重叠。"""
    return start_a < end_b and start_b < end_a


def valid_calibration(calib: dict[str, Any], at_time: datetime) -> bool:
    """标定记录在指定时刻是否可用：状态已标定、结论合格、且处于有效期内。"""
    if calib.get("status") != "已标定" or calib.get("标定结果") != "合格":
        return False
    valid_from = parse_dt(calib.get("标定日期"))
    valid_until = parse_dt(calib.get("有效期至"))
    if valid_from is not None and at_time < valid_from:
        return False
    if valid_until is not None and at_time > valid_until:
        return False
    return True
