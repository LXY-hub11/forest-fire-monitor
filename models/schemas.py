"""数据校验与序列化"""

from datetime import datetime
from typing import Any, Optional


class SensorReading:
    """传感器读数"""

    def __init__(self, source: str, metric: str, value: float,
                 unit: str = "", location: str = ""):
        self.source = source
        self.metric = metric
        self.value = round(value, 2)
        self.unit = unit
        self.location = location
        self.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "source": self.source,
            "metric": self.metric,
            "value": self.value,
            "unit": self.unit,
            "location": self.location,
        }

    @classmethod
    def from_row(cls, row) -> "SensorReading":
        r = cls(row["source"], row["metric"], row["value"],
                row.get("unit", ""), row.get("location", ""))
        r.timestamp = row["timestamp"]
        return r


class WeatherData:
    """气象数据聚合"""

    def __init__(self):
        self.temperature: float = 0.0
        self.humidity: float = 0.0
        self.wind_speed: float = 0.0
        self.wind_direction: float = 0.0
        self.rainfall: float = 0.0
        self.pressure: float = 1013.0
        self.timestamp: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "temperature": self.temperature,
            "humidity": self.humidity,
            "wind_speed": self.wind_speed,
            "wind_direction": self.wind_direction,
            "rainfall": self.rainfall,
            "pressure": self.pressure,
        }


class SoilData:
    """土壤数据聚合"""

    def __init__(self):
        self.moisture_5cm: float = 0.0
        self.moisture_15cm: float = 0.0
        self.moisture_30cm: float = 0.0
        self.surface_temp: float = 0.0
        self.avg_moisture: float = 0.0
        self.timestamp: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "moisture_5cm": self.moisture_5cm,
            "moisture_15cm": self.moisture_15cm,
            "moisture_30cm": self.moisture_30cm,
            "surface_temp": self.surface_temp,
            "avg_moisture": self.avg_moisture,
        }


class DetectionResult:
    """烟火检测结果"""

    NORMAL = "normal"
    SUSPECTED_SMOKE = "suspected_smoke"
    SUSPECTED_FIRE = "suspected_fire"
    CONFIRMED_FIRE = "confirmed_fire"

    def __init__(self):
        self.status: str = self.NORMAL
        self.smoke_confidence: float = 0.0
        self.fire_confidence: float = 0.0
        self.label: str = "正常"
        self.timestamp: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @property
    def is_danger(self) -> bool:
        return self.status in (self.SUSPECTED_FIRE, self.CONFIRMED_FIRE)

    @property
    def is_suspicious(self) -> bool:
        return self.status in (self.SUSPECTED_SMOKE, self.SUSPECTED_FIRE)

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "status": self.status,
            "smoke_confidence": self.smoke_confidence,
            "fire_confidence": self.fire_confidence,
            "label": self.label,
        }


class RiskAssessment:
    """火险评估结果"""

    LEVEL_LABELS = {
        1: ("低", "#4CAF50"),
        2: ("中", "#FFEB3B"),
        3: ("高", "#FF9800"),
        4: ("很高", "#F44336"),
        5: ("极高", "#B71C1C"),
    }

    def __init__(self):
        self.fri_index: float = 0.0
        self.risk_level: int = 1
        self.risk_label: str = "低"
        self.risk_color: str = "#4CAF50"
        self.temperature: float = 0.0
        self.humidity: float = 0.0
        self.wind_speed: float = 0.0
        self.wind_direction: float = 0.0
        self.rainfall: float = 0.0
        self.soil_moisture: float = 0.0
        self.dry_days: int = 0
        self.detection_status: str = "normal"
        self.timestamp: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def set_level(self, level: int) -> None:
        self.risk_level = min(5, max(1, level))
        self.risk_label, self.risk_color = self.LEVEL_LABELS[self.risk_level]

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "fri_index": round(self.fri_index, 2),
            "risk_level": self.risk_level,
            "risk_label": self.risk_label,
            "risk_color": self.risk_color,
            "temperature": self.temperature,
            "humidity": self.humidity,
            "wind_speed": self.wind_speed,
            "wind_direction": self.wind_direction,
            "rainfall": self.rainfall,
            "soil_moisture": self.soil_moisture,
            "dry_days": self.dry_days,
            "detection_status": self.detection_status,
        }


class Alert:
    """告警记录"""

    LEVELS = ["blue", "yellow", "orange", "red"]

    def __init__(self, level: str, level_name: str, category: str,
                 title: str, message: str, source: str = ""):
        self.level = level
        self.level_name = level_name
        self.category = category
        self.title = title
        self.message = message
        self.source = source
        self.timestamp: str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.acknowledged: bool = False
        self.resolved_at: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "level": self.level,
            "level_name": self.level_name,
            "category": self.category,
            "title": self.title,
            "message": self.message,
            "source": self.source,
            "acknowledged": self.acknowledged,
            "resolved_at": self.resolved_at,
        }

    @classmethod
    def from_row(cls, row) -> "Alert":
        a = cls(row["level"], row["level_name"], row["category"],
                row["title"], row["message"], row.get("source", ""))
        a.timestamp = row["timestamp"]
        a.acknowledged = bool(row.get("acknowledged", 0))
        a.resolved_at = row.get("resolved_at")
        return a
