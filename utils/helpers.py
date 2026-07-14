import os
import random
import time
from datetime import datetime, timedelta
from typing import Any

import yaml


def load_config(config_path: str = "config/settings.yaml") -> dict:
    """加载 YAML 配置文件"""
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def ensure_dir(path: str) -> str:
    """确保目录存在"""
    os.makedirs(path, exist_ok=True)
    return path


def timestamp() -> str:
    """返回当前时间戳字符串"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def ts_iso() -> str:
    """返回 ISO 格式时间戳"""
    return datetime.now().isoformat()


def random_range(low: float, high: float, decimals: int = 1) -> float:
    """生成指定范围内的随机数"""
    return round(random.uniform(low, high), decimals)


def clamp(value: float, low: float, high: float) -> float:
    """将值限制在指定范围内"""
    return max(low, min(high, value))


def safe_get(data: dict, *keys: str, default: Any = None) -> Any:
    """安全地从嵌套字典中获取值"""
    for key in keys:
        if isinstance(data, dict):
            data = data.get(key, default)
        else:
            return default
    return data


class RateLimiter:
    """简单的冷却时间限流器"""

    def __init__(self, cooldown_seconds: int = 60):
        self.cooldown = cooldown_seconds
        self._last_trigger: dict[str, float] = {}

    def can_fire(self, key: str) -> bool:
        """检查是否可以触发"""
        now = time.time()
        last = self._last_trigger.get(key, 0)
        if now - last >= self.cooldown:
            self._last_trigger[key] = now
            return True
        return False

    def reset(self, key: str) -> None:
        """重置某个 key 的冷却"""
        self._last_trigger.pop(key, None)


def wind_direction_text(degrees: float) -> str:
    """将风向角度转为文字描述"""
    directions = [
        "北", "东北偏北", "东北", "东北偏东",
        "东", "东南偏东", "东南", "东南偏南",
        "南", "西南偏南", "西南", "西南偏西",
        "西", "西北偏西", "西北", "西北偏北",
    ]
    idx = round(degrees / 22.5) % 16
    return directions[idx]


def days_since(date_str: str) -> int:
    """计算距离某日期的天数"""
    target = datetime.strptime(date_str, "%Y-%m-%d")
    return (datetime.now() - target).days
