import json
from datetime import datetime

from models.database import Database
from models.schemas import RiskAssessment, DetectionResult, Alert
from utils.helpers import load_config, RateLimiter
from utils.logger import get_logger

logger = get_logger("alerter")


class AlertManager:
    """告警管理器

    职责：
    - 根据火险等级和检测结果生成告警
    - 告警去重（冷却期）
    - 告警升级（持续高风险）
    - 告警生命周期管理
    """

    LEVEL_MAP = {
        1: ("blue", "关注"),
        2: ("yellow", "预警"),
        3: ("orange", "警戒"),
        4: ("red", "危险"),
        5: ("red", "危险"),
    }

    def __init__(self, config: dict):
        alert_cfg = config.get("alerts", {})
        self.cooldown = alert_cfg.get("cooldown_seconds", 120)
        self.escalation_interval = alert_cfg.get("escalation_interval", 1800)
        self.level_configs = alert_cfg.get("levels", {})
        self.db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))
        self.rate_limiter = RateLimiter(self.cooldown)
        self._last_alert_level: str = "blue"
        self._alert_count_since_escalation: dict[str, int] = {}
        self._escalation_timers: dict[str, datetime] = {}

    def _should_alert(self, key: str) -> bool:
        return self.rate_limiter.can_fire(key)

    def check_and_alert(self, assessment: RiskAssessment,
                        detection: DetectionResult) -> list[Alert]:
        """检查条件并生成告警"""
        alerts = []

        # 1. 火险等级告警
        level_key, level_name = self.LEVEL_MAP.get(assessment.risk_level, ("blue", "未知"))
        if assessment.risk_level >= 3:
            if self._should_alert(f"risk_level_{level_key}"):
                alert = Alert(
                    level=level_key,
                    level_name=level_name,
                    category="fire_risk",
                    title=f"火险等级: {assessment.risk_level}级({assessment.risk_label})",
                    message=(
                        f"当前火险指数 FRI={assessment.fri_index}, "
                        f"温度{assessment.temperature}℃, 湿度{assessment.humidity}%, "
                        f"风速{assessment.wind_speed}m/s, 连续无雨{assessment.dry_days}天, "
                        f"土壤湿度{assessment.soil_moisture}%。"
                        f"请{'启动应急响应' if assessment.risk_level >= 4 else '加强监测'}。"
                    ),
                    source="risk_assessor",
                )
                self._save_alert(alert)
                alerts.append(alert)

        # 2. 烟火检测告警
        if detection.status == DetectionResult.CONFIRMED_FIRE:
            if self._should_alert("detection_fire"):
                alert = Alert(
                    level="red",
                    level_name="危险",
                    category="fire_detection",
                    title="⚠ 确认火情！",
                    message=(
                        f"烟火识别系统确认检测到火情！"
                        f"火焰置信度:{detection.fire_confidence:.2%}, "
                        f"烟雾置信度:{detection.smoke_confidence:.2%}。"
                        f"请立即启动灭火响应！"
                    ),
                    source="smoke_fire_detector",
                )
                self._save_alert(alert)
                alerts.append(alert)

        elif detection.status == DetectionResult.SUSPECTED_FIRE:
            if self._should_alert("detection_suspected_fire"):
                alert = Alert(
                    level="orange",
                    level_name="警戒",
                    category="fire_detection",
                    title="疑似火焰检测",
                    message=(
                        f"视频分析发现疑似火焰特征，"
                        f"火焰置信度:{detection.fire_confidence:.2%}。"
                        f"请人工确认。"
                    ),
                    source="smoke_fire_detector",
                )
                self._save_alert(alert)
                alerts.append(alert)

        elif detection.status == DetectionResult.SUSPECTED_SMOKE:
            if self._should_alert("detection_smoke"):
                alert = Alert(
                    level="yellow",
                    level_name="预警",
                    category="fire_detection",
                    title="疑似烟雾检测",
                    message=(
                        f"视频分析发现疑似烟雾特征，"
                        f"烟雾置信度:{detection.smoke_confidence:.2%}。"
                        f"请关注确认。"
                    ),
                    source="smoke_fire_detector",
                )
                self._save_alert(alert)
                alerts.append(alert)

        # 3. 极端气象告警
        if assessment.temperature > 40 and assessment.humidity < 15:
            if self._should_alert("extreme_weather"):
                alert = Alert(
                    level="orange",
                    level_name="警戒",
                    category="extreme_weather",
                    title="极端火险气象",
                    message=(
                        f"高温低湿: 温度{assessment.temperature}℃, "
                        f"湿度{assessment.humidity}%, 极易引发火灾。"
                    ),
                    source="weather_station",
                )
                self._save_alert(alert)
                alerts.append(alert)

        # 4. 大风告警
        if assessment.wind_speed > 20:
            if self._should_alert("high_wind"):
                alert = Alert(
                    level="yellow",
                    level_name="预警",
                    category="high_wind",
                    title=f"大风预警: {assessment.wind_speed}m/s",
                    message="强风天气，火势蔓延风险增大，请加强巡护。",
                    source="weather_station",
                )
                self._save_alert(alert)
                alerts.append(alert)

        for a in alerts:
            self._emit_alert(a)

        return alerts

    def _save_alert(self, alert: Alert) -> int:
        return self.db.insert_alert(
            level=alert.level,
            level_name=alert.level_name,
            category=alert.category,
            title=alert.title,
            message=alert.message,
            source=alert.source,
            metadata=json.dumps({}, ensure_ascii=False),
        )

    def _emit_alert(self, alert: Alert) -> None:
        """发出告警通知"""
        color_codes = {
            "blue": "\033[94m", "yellow": "\033[93m",
            "orange": "\033[33m", "red": "\033[91m",
        }
        reset = "\033[0m"
        color = color_codes.get(alert.level, "")

        logger.warning(
            f"{color}╔══════════════════════════════════════════════╗\n"
            f"║ 告警级别: [{alert.level_name.upper()}] {alert.level_name}\n"
            f"║ 告警类型: {alert.category}\n"
            f"║ 告警标题: {alert.title}\n"
            f"║ 告警内容: {alert.message}\n"
            f"║ 时间: {alert.timestamp}\n"
            f"╚══════════════════════════════════════════════╝{reset}"
        )

        # 可扩展：发送 Webhook / 短信 / 邮件
        # self._send_webhook(alert)
        # self._send_sms(alert)

    def escalate(self, assessment: RiskAssessment) -> list[Alert]:
        """告警升级：如果高风险持续，自动提级"""
        escalated = []
        if assessment.risk_level >= 4:
            key = "escalation_risk"
            now = datetime.now()
            last = self._escalation_timers.get(key)
            if last and (now - last).total_seconds() > self.escalation_interval:
                alert = Alert(
                    level="red",
                    level_name="危险",
                    category="escalation",
                    title="火险持续高危 - 自动升级",
                    message=(
                        f"火险等级 {assessment.risk_level}级 已持续超过"
                        f"{self.escalation_interval // 60}分钟，自动升级为最高警戒。"
                    ),
                    source="auto_escalation",
                )
                self._save_alert(alert)
                self._emit_alert(alert)
                escalated.append(alert)
            self._escalation_timers[key] = now
        return escalated

    def acknowledge(self, alert_id: int) -> None:
        self.db.acknowledge_alert(alert_id)
        logger.info(f"告警 {alert_id} 已确认")

    def resolve(self, alert_id: int) -> None:
        self.db.resolve_alert(alert_id)
        logger.info(f"告警 {alert_id} 已解除")

    def get_active(self) -> list:
        return self.db.get_active_alerts()

    def get_history(self, limit: int = 50) -> list:
        return self.db.get_alerts_history(limit)
