"""森林防火监测系统 - 核心模块单元测试"""

import os
import sys
import json
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.helpers import load_config, random_range, clamp, wind_direction_text, RateLimiter
from models.schemas import SensorReading, WeatherData, SoilData, DetectionResult, RiskAssessment, Alert
from models.database import Database
from core.assessor import FireRiskAssessor
from core.detector import SmokeFireDetector
from core.alerter import AlertManager


def get_test_config():
    return load_config(os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "settings.yaml"))


class TestHelpers(unittest.TestCase):
    """工具函数测试"""

    def test_clamp(self):
        self.assertEqual(clamp(5, 0, 10), 5)
        self.assertEqual(clamp(-5, 0, 10), 0)
        self.assertEqual(clamp(15, 0, 10), 10)

    def test_wind_direction_text(self):
        self.assertEqual(wind_direction_text(0), "北")
        self.assertEqual(wind_direction_text(90), "东")
        self.assertEqual(wind_direction_text(180), "南")
        self.assertEqual(wind_direction_text(270), "西")

    def test_rate_limiter(self):
        rl = RateLimiter(1)
        self.assertTrue(rl.can_fire("test"))
        self.assertFalse(rl.can_fire("test"))
        rl.reset("test")
        self.assertTrue(rl.can_fire("test"))

    def test_random_range(self):
        val = random_range(10, 20, 1)
        self.assertTrue(10 <= val <= 20)


class TestSchemas(unittest.TestCase):
    """数据模型测试"""

    def test_sensor_reading(self):
        sr = SensorReading("weather", "temperature", 25.5, "℃", "测试站")
        d = sr.to_dict()
        self.assertEqual(d["source"], "weather")
        self.assertEqual(d["metric"], "temperature")
        self.assertEqual(d["value"], 25.5)
        self.assertEqual(d["unit"], "℃")

    def test_weather_data(self):
        w = WeatherData()
        w.temperature = 30.0
        w.humidity = 45.0
        w.wind_speed = 8.0
        w.wind_direction = 180
        d = w.to_dict()
        self.assertEqual(d["temperature"], 30.0)
        self.assertEqual(d["humidity"], 45.0)

    def test_detection_result(self):
        dr = DetectionResult()
        self.assertEqual(dr.status, DetectionResult.NORMAL)
        self.assertFalse(dr.is_danger)
        dr.status = DetectionResult.CONFIRMED_FIRE
        self.assertTrue(dr.is_danger)

    def test_risk_assessment(self):
        ra = RiskAssessment()
        ra.set_level(1)
        self.assertEqual(ra.risk_level, 1)
        self.assertEqual(ra.risk_label, "低")
        ra.set_level(5)
        self.assertEqual(ra.risk_level, 5)
        self.assertEqual(ra.risk_label, "极高")
        # 超出范围应被截断
        ra.set_level(10)
        self.assertEqual(ra.risk_level, 5)

    def test_alert(self):
        a = Alert("red", "危险", "fire_detection", "火情确认", "检测到火焰", "detector")
        d = a.to_dict()
        self.assertEqual(d["level"], "red")
        self.assertEqual(d["category"], "fire_detection")
        self.assertFalse(d["acknowledged"])


class TestDatabase(unittest.TestCase):
    """数据库操作测试"""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.tmpdir, "test.db")
        os.environ["FOREST_DB_PATH"] = cls.db_path
        # 使用独立实例
        cls.db = Database.__new__(Database)
        cls.db._init_db(cls.db_path)

    def test_insert_and_query_reading(self):
        rid = self.db.insert_reading("test_source", "test_metric", 42.0, "unit", "loc")
        self.assertGreater(rid, 0)
        readings = self.db.get_latest_readings("test_source")
        self.assertTrue(len(readings) > 0)

    def test_insert_and_query_assessment(self):
        aid = self.db.insert_assessment(8.5, 3, "高", 32.0, 20.0, 12.0, 180.0, 0.0, 15.0, 10)
        self.assertGreater(aid, 0)
        latest = self.db.get_latest_assessment()
        self.assertIsNotNone(latest)
        self.assertEqual(latest["risk_label"], "高")

    def test_alert_lifecycle(self):
        aid = self.db.insert_alert("orange", "警戒", "test", "测试告警", "测试内容")
        self.assertGreater(aid, 0)
        active = self.db.get_active_alerts()
        self.assertTrue(any(a["id"] == aid for a in active))
        self.db.acknowledge_alert(aid)
        self.db.resolve_alert(aid)
        active_after = self.db.get_active_alerts()
        self.assertFalse(any(a["id"] == aid for a in active_after))

    def test_detection_event(self):
        did = self.db.insert_detection_event("suspected_smoke", 0.75, "CAM-TEST", "测试点")
        self.assertGreater(did, 0)
        recent = self.db.get_recent_detections(5)
        self.assertTrue(len(recent) > 0)

    def test_response_log(self):
        rid = self.db.insert_response_log("fire_detected", 0, "启动喷淋", "executed", "成功")
        self.assertGreater(rid, 0)


class TestAssessor(unittest.TestCase):
    """火险评估测试"""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.tmpdir, "test_assessor.db")
        cls.config = {
            "risk_assessment": {
                "weights": {"temperature": 0.20, "humidity": 0.20, "wind_speed": 0.15,
                             "dry_days": 0.25, "soil_moisture": 0.15, "detection": 0.05},
                "fri_thresholds": {"level_1": 2, "level_2": 5, "level_3": 10, "level_4": 20},
            },
            "system": {"db_path": cls.db_path},
        }
        cls.assessor = FireRiskAssessor(cls.config)

    def _make_weather(self, temp=25, humidity=50, wind=5, rainfall=0):
        w = WeatherData()
        w.temperature = temp
        w.humidity = humidity
        w.wind_speed = wind
        w.wind_direction = 180
        w.rainfall = rainfall
        return w

    def _make_soil(self, avg_moisture=30):
        s = SoilData()
        s.avg_moisture = avg_moisture
        s.moisture_5cm = avg_moisture
        s.moisture_15cm = avg_moisture
        s.moisture_30cm = avg_moisture
        return s

    def _make_detection(self, status="normal"):
        d = DetectionResult()
        d.status = status
        return d

    def test_low_risk_conditions(self):
        """低温高湿多雨 -> 低风险"""
        w = self._make_weather(temp=15, humidity=80, wind=2, rainfall=5)
        s = self._make_soil(avg_moisture=70)
        d = self._make_detection("normal")
        result = self.assessor.assess(w, s, d)
        self.assertLessEqual(result.risk_level, 2,
                             f"低温高湿应为低风险，实际等级:{result.risk_level} FRI:{result.fri_index}")

    def test_high_risk_conditions(self):
        """高温低湿无雨 -> 高风险"""
        self.assessor._dry_day_count = 20  # 模拟长期无雨
        w = self._make_weather(temp=38, humidity=12, wind=15, rainfall=0)
        s = self._make_soil(avg_moisture=8)
        d = self._make_detection("normal")
        result = self.assessor.assess(w, s, d)
        self.assertGreaterEqual(result.risk_level, 3,
                                f"高温低湿应为高风险，实际等级:{result.risk_level} FRI:{result.fri_index}")

    def test_fire_detection_boosts_risk(self):
        """烟火检测提升风险等级"""
        self.assessor._dry_day_count = 10
        w = self._make_weather(temp=30, humidity=25, wind=10, rainfall=0)
        s = self._make_soil(avg_moisture=20)
        d = self._make_detection("confirmed_fire")
        result = self.assessor.assess(w, s, d)
        self.assertGreaterEqual(result.fri_index, 5,
                                f"确认火情应显著提升FRI，实际FRI:{result.fri_index}")

    def test_rain_resets_dry_days(self):
        """降雨重置无雨日计数"""
        self.assessor._dry_day_count = 15
        w = self._make_weather(temp=20, humidity=50, wind=5, rainfall=10)
        s = self._make_soil(50)
        d = self._make_detection("normal")
        self.assessor.assess(w, s, d)
        self.assertEqual(self.assessor._dry_day_count, 0)

    def test_level_thresholds(self):
        """验证各级别阈值"""
        self.assertEqual(self.assessor._level_from_fri(0.5), (1, "低", "#4CAF50"))
        self.assertEqual(self.assessor._level_from_fri(3.0), (2, "中", "#FFEB3B"))
        self.assertEqual(self.assessor._level_from_fri(7.0), (3, "高", "#FF9800"))
        self.assertEqual(self.assessor._level_from_fri(15.0), (4, "很高", "#F44336"))
        self.assertEqual(self.assessor._level_from_fri(25.0), (5, "极高", "#B71C1C"))


class TestDetector(unittest.TestCase):
    """烟火检测测试"""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.tmpdir, "test_detector.db")
        cls.config = {
            "detection": {"confidence_threshold": 0.65, "smoke_threshold": 0.60, "fire_threshold": 0.70},
            "system": {"db_path": cls.db_path},
        }
        cls.detector = SmokeFireDetector(cls.config)

    def test_normal_frame(self):
        frames = [{"camera_id": "CAM-001", "location": "测试点",
                    "smoke_confidence": 0.1, "fire_confidence": 0.05, "features": {}}]
        result = self.detector.detect(frames)
        self.assertEqual(result.status, DetectionResult.NORMAL)

    def test_smoke_detection(self):
        frames = [{"camera_id": "CAM-001", "location": "测试点",
                    "smoke_confidence": 0.75, "fire_confidence": 0.1,
                    "features": {"smoke_density": 0.7, "motion_pixels_pct": 10}}]
        result = self.detector.detect(frames)
        self.assertEqual(result.status, DetectionResult.SUSPECTED_SMOKE)

    def test_fire_detection(self):
        frames = [{"camera_id": "CAM-001", "location": "测试点",
                    "smoke_confidence": 0.6, "fire_confidence": 0.85,
                    "features": {"hot_spot_count": 3, "brightness_mean": 200}}]
        result = self.detector.detect(frames)
        self.assertEqual(result.status, DetectionResult.CONFIRMED_FIRE)
        self.assertTrue(result.is_danger)

    def test_multi_camera_worst_case(self):
        """多路视频取最严重状态"""
        frames = [
            {"camera_id": "CAM-001", "location": "1号", "smoke_confidence": 0.1, "fire_confidence": 0.05, "features": {}},
            {"camera_id": "CAM-002", "location": "2号", "smoke_confidence": 0.8, "fire_confidence": 0.1,
             "features": {"smoke_density": 0.8}},
            {"camera_id": "CAM-003", "location": "3号", "smoke_confidence": 0.1, "fire_confidence": 0.05, "features": {}},
        ]
        result = self.detector.detect(frames)
        self.assertEqual(result.status, DetectionResult.SUSPECTED_SMOKE)


class TestAlerter(unittest.TestCase):
    """告警系统测试"""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp()
        cls.db_path = os.path.join(cls.tmpdir, "test_alerter.db")
        cls.config = {
            "alerts": {"cooldown_seconds": 0, "escalation_interval": 1800},
            "system": {"db_path": cls.db_path},
        }
        cls.alerter = AlertManager(cls.config)

    def _make_assessment(self, level=1, fri=1.0):
        ra = RiskAssessment()
        ra.set_level(level)
        ra.fri_index = fri
        ra.temperature = 30
        ra.humidity = 20
        ra.wind_speed = 5
        ra.soil_moisture = 25
        ra.dry_days = 5
        return ra

    def _make_detection(self, status="normal"):
        d = DetectionResult()
        d.status = status
        d.fire_confidence = 0.5
        d.smoke_confidence = 0.5
        return d

    def test_no_alert_for_low_risk(self):
        ra = self._make_assessment(level=1)
        d = self._make_detection("normal")
        alerts = self.alerter.check_and_alert(ra, d)
        self.assertEqual(len(alerts), 0)

    def test_alert_for_high_risk(self):
        ra = self._make_assessment(level=3, fri=8.0)
        d = self._make_detection("normal")
        alerts = self.alerter.check_and_alert(ra, d)
        self.assertGreater(len(alerts), 0)
        self.assertEqual(alerts[0].level, "orange")

    def test_alert_for_fire_detection(self):
        ra = self._make_assessment(level=2)
        d = self._make_detection("confirmed_fire")
        d.fire_confidence = 0.9
        alerts = self.alerter.check_and_alert(ra, d)
        self.assertTrue(any(a.category == "fire_detection" for a in alerts))

    def test_extreme_weather_alert(self):
        ra = self._make_assessment(level=3)
        ra.temperature = 42
        ra.humidity = 10
        d = self._make_detection("normal")
        alerts = self.alerter.check_and_alert(ra, d)
        extreme_alerts = [a for a in alerts if a.category == "extreme_weather"]
        self.assertGreater(len(extreme_alerts), 0)


class TestEdgeCases(unittest.TestCase):
    """边界情况测试"""

    def test_sub_zero_temperature(self):
        w = WeatherData()
        w.temperature = -25
        w.humidity = 30
        w.wind_speed = 5
        d = w.to_dict()
        self.assertEqual(d["temperature"], -25)

    def test_zero_humidity(self):
        w = WeatherData()
        w.humidity = 0
        self.assertEqual(w.humidity, 0)

    def test_max_wind_speed(self):
        w = WeatherData()
        w.wind_speed = 60
        self.assertEqual(w.wind_speed, 60)

    def test_detection_all_statuses(self):
        for status in [DetectionResult.NORMAL, DetectionResult.SUSPECTED_SMOKE,
                       DetectionResult.SUSPECTED_FIRE, DetectionResult.CONFIRMED_FIRE]:
            d = DetectionResult()
            d.status = status
            self.assertIn(status, [DetectionResult.NORMAL, DetectionResult.SUSPECTED_SMOKE,
                                   DetectionResult.SUSPECTED_FIRE, DetectionResult.CONFIRMED_FIRE])

    def test_risk_assessment_all_levels(self):
        ra = RiskAssessment()
        for level in range(1, 6):
            ra.set_level(level)
            self.assertEqual(ra.risk_level, level)
            self.assertIn(ra.risk_label, ["低", "中", "高", "很高", "极高"])

    def test_alert_all_levels(self):
        for level, name in [("blue", "关注"), ("yellow", "预警"), ("orange", "警戒"), ("red", "危险")]:
            a = Alert(level, name, "test", "title", "msg")
            self.assertEqual(a.level, level)


if __name__ == "__main__":
    unittest.main(verbosity=2)
