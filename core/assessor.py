import json
from datetime import datetime

from models.database import Database
from models.schemas import RiskAssessment, WeatherData, SoilData, DetectionResult
from utils.helpers import load_config, clamp
from utils.logger import get_logger

logger = get_logger("assessor")


class FireRiskAssessor:
    """火险评估引擎

    采用综合火险指数 FRI (Fire Risk Index)，参考 Nesterov 指数和加拿大 FWI：
      FRI = Σ(归一化因子 × 权重)

    因子包括：温度、相对湿度、风速、连续无雨日、土壤湿度、烟火检测
    """

    def __init__(self, config: dict):
        cfg = config.get("risk_assessment", {})
        self.weights = cfg.get("weights", {
            "temperature": 0.20,
            "humidity": 0.20,
            "wind_speed": 0.15,
            "dry_days": 0.25,
            "soil_moisture": 0.15,
            "detection": 0.05,
        })
        self.fri_thresholds = cfg.get("fri_thresholds", {
            "level_1": 2, "level_2": 5, "level_3": 10, "level_4": 20,
        })
        self.dry_thresholds = cfg.get("dry_days_low", {})
        self.db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))
        self._dry_day_count = 0
        self._last_rain_date = None

    def _normalize_temperature(self, temp: float) -> float:
        """温度归一化：越高越危险 (0-1)"""
        # 假设: <10℃ 低风险, >40℃ 极高风险
        return clamp((temp - 5) / 40.0, 0.0, 1.0)

    def _normalize_humidity(self, humidity: float) -> float:
        """湿度归一化：越低越危险 (0-1)"""
        # RH < 20% = 极高, > 80% = 低
        return clamp(1.0 - (humidity / 100.0), 0.0, 1.0)

    def _normalize_wind(self, wind_speed: float) -> float:
        """风速归一化：越大越危险 (0-1)"""
        # Beaufort: > 20 m/s = 8级大风
        return clamp(wind_speed / 25.0, 0.0, 1.0)

    def _normalize_dry_days(self, days: int) -> float:
        """连续无雨日归一化"""
        # > 30 天 = 极高
        return clamp(days / 30.0, 0.0, 1.0)

    def _normalize_soil(self, moisture: float) -> float:
        """土壤湿度归一化：越低越危险"""
        return clamp(1.0 - (moisture / 100.0), 0.0, 1.0)

    def _calc_nesterov_index(self, temp: float, humidity: float) -> float:
        """简化的 Nesterov 指数

        G = T * (T - Td), 其中 Td ≈ T - ((100 - RH) / 5)
        每日累加，降雨后重置
        """
        dew_point = temp - ((100 - humidity) / 5.0)
        if temp <= dew_point:
            return 0.0
        return temp * (temp - dew_point)

    def _level_from_fri(self, fri: float) -> tuple[int, str, str]:
        """根据 FRI 值确定火险等级"""
        if fri >= self.fri_thresholds.get("level_4", 20):
            return 5, "极高", "#B71C1C"
        elif fri >= self.fri_thresholds.get("level_3", 10):
            return 4, "很高", "#F44336"
        elif fri >= self.fri_thresholds.get("level_2", 5):
            return 3, "高", "#FF9800"
        elif fri >= self.fri_thresholds.get("level_1", 2):
            return 2, "中", "#FFEB3B"
        else:
            return 1, "低", "#4CAF50"

    def assess(self, weather: WeatherData, soil: SoilData,
               detection_result: DetectionResult) -> RiskAssessment:
        """执行一次火险评估"""

        # 更新连续无雨日
        if weather.rainfall > 0.5:
            self._dry_day_count = 0
        else:
            self._dry_day_count += 1

        # 各因子归一化
        temp_norm = self._normalize_temperature(weather.temperature)
        humid_norm = self._normalize_humidity(weather.humidity)
        wind_norm = self._normalize_wind(weather.wind_speed)
        dry_norm = self._normalize_dry_days(self._dry_day_count)
        soil_norm = self._normalize_soil(soil.avg_moisture)

        # 检测加权：确认火情时大幅提升
        det_norm = 0.0
        if detection_result.status == DetectionResult.CONFIRMED_FIRE:
            det_norm = 1.0
        elif detection_result.status == DetectionResult.SUSPECTED_FIRE:
            det_norm = 0.7
        elif detection_result.status == DetectionResult.SUSPECTED_SMOKE:
            det_norm = 0.4

        # 加权求和
        fri = (
            self.weights["temperature"] * temp_norm * 25 +
            self.weights["humidity"] * humid_norm * 25 +
            self.weights["wind_speed"] * wind_norm * 25 +
            self.weights["dry_days"] * dry_norm * 25 +
            self.weights["soil_moisture"] * soil_norm * 25 +
            self.weights["detection"] * det_norm * 25
        )

        # 额外计算 Nesterov 分量
        nesterov = self._calc_nesterov_index(weather.temperature, weather.humidity)
        fri = fri * 0.7 + nesterov * self._dry_day_count * 0.02

        level, label, color = self._level_from_fri(fri)

        result = RiskAssessment()
        result.fri_index = round(fri, 2)
        result.risk_level = level
        result.risk_label = label
        result.risk_color = color
        result.temperature = weather.temperature
        result.humidity = weather.humidity
        result.wind_speed = weather.wind_speed
        result.wind_direction = weather.wind_direction
        result.rainfall = weather.rainfall
        result.soil_moisture = soil.avg_moisture
        result.dry_days = self._dry_day_count
        result.detection_status = detection_result.status

        # 存入数据库
        assessment_id = self.db.insert_assessment(
            fri_index=result.fri_index,
            risk_level=result.risk_level,
            risk_label=result.risk_label,
            temperature=result.temperature,
            humidity=result.humidity,
            wind_speed=result.wind_speed,
            wind_direction=result.wind_direction,
            rainfall=result.rainfall,
            soil_moisture=result.soil_moisture,
            dry_days=result.dry_days,
            detection_status=result.detection_status,
            details=json.dumps({
                "nesterov_component": round(nesterov, 2),
                "temp_norm": round(temp_norm, 3),
                "humid_norm": round(humid_norm, 3),
                "wind_norm": round(wind_norm, 3),
                "dry_norm": round(dry_norm, 3),
                "soil_norm": round(soil_norm, 3),
                "det_norm": round(det_norm, 3),
            }, ensure_ascii=False),
        )

        logger.info(
            f"[火险评估] FRI:{result.fri_index} 等级:{level}级({label}) "
            f"温度:{weather.temperature}℃ 湿度:{weather.humidity}% "
            f"风速:{weather.wind_speed}m/s 无雨:{self._dry_day_count}天 "
            f"土壤湿度:{soil.avg_moisture}% 检测:{detection_result.label}"
        )

        return result

    def get_status_summary(self) -> dict:
        """获取火险状态摘要"""
        latest = self.db.get_latest_assessment()
        if latest:
            return {
                "fri_index": latest["fri_index"],
                "risk_level": latest["risk_level"],
                "risk_label": latest["risk_label"],
                "temperature": latest["temperature"],
                "humidity": latest["humidity"],
                "wind_speed": latest["wind_speed"],
                "dry_days": latest["dry_days"],
                "timestamp": latest["timestamp"],
            }
        return {"risk_level": 1, "risk_label": "未知", "fri_index": 0}
