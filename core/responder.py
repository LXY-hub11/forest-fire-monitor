import json
from datetime import datetime

from models.database import Database
from models.schemas import RiskAssessment, DetectionResult, Alert
from utils.helpers import load_config
from utils.logger import get_logger

logger = get_logger("responder")


class AutoResponder:
    """自动响应控制器

    根据火险等级和检测结果自动执行预定义响应动作：
    - 橙色警戒: 通知值班人员、加强监测、检查设备
    - 红色危险: 启动应急指挥、消防待命、广播预警、封路
    - 确认火情: 触发火警、通知消防出警、启动喷淋、疏散
    """

    def __init__(self, config: dict):
        cfg = config.get("response", {})
        self.enabled = cfg.get("enabled", True)
        self.actions = cfg.get("actions", {})
        self.db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))
        self._executed_actions: set[str] = set()

    def respond_to_assessment(self, assessment: RiskAssessment) -> list[str]:
        """根据火险评估结果执行响应"""
        results = []
        if not self.enabled:
            return results

        if assessment.risk_level >= 5:
            results.extend(self._execute("level_red", f"assessment_{assessment.risk_level}"))
        elif assessment.risk_level >= 4:
            results.extend(self._execute("level_red", f"assessment_{assessment.risk_level}"))
        elif assessment.risk_level >= 3:
            results.extend(self._execute("level_orange", f"assessment_{assessment.risk_level}"))

        return results

    def respond_to_detection(self, detection: DetectionResult) -> list[str]:
        """根据烟火检测结果执行响应"""
        results = []
        if not self.enabled:
            return results

        if detection.status == DetectionResult.CONFIRMED_FIRE:
            results.extend(self._execute("fire_detected", "detection_fire"))
        elif detection.status == DetectionResult.SUSPECTED_FIRE:
            results.extend(self._execute("level_orange", "detection_suspected"))

        return results

    def respond_to_alert(self, alert: Alert) -> list[str]:
        """根据告警执行响应"""
        results = []
        if not self.enabled:
            return results

        if alert.level == "red":
            results.extend(self._execute("level_red", f"alert_{alert.category}"))
        elif alert.level == "orange":
            results.extend(self._execute("level_orange", f"alert_{alert.category}"))

        return results

    def _execute(self, action_key: str, trigger_id: str) -> list[str]:
        """执行响应动作（带去重）"""
        dedup_key = f"{action_key}:{trigger_id}"
        if dedup_key in self._executed_actions:
            return []
        self._executed_actions.add(dedup_key)

        action_list = self.actions.get(action_key, [])
        results = []

        for action in action_list:
            result = self._do_action(action)
            self.db.insert_response_log(
                trigger_type=action_key,
                trigger_id=0,
                action=action,
                status="executed",
                result=result,
            )
            results.append(result)

        return results

    def _do_action(self, action: str) -> str:
        """执行单个响应动作（模拟）"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        log_msg = f"[自动响应 {timestamp}] {action}"

        # 动作分级日志
        if "消防" in action or "火灾" in action or "疏散" in action:
            logger.error(f"!!! {log_msg} !!!")
        elif "应急" in action or "封闭" in action:
            logger.warning(f"!! {log_msg} !!")
        else:
            logger.info(f"[OK] {log_msg}")

        return log_msg

    def get_response_logs(self, limit: int = 50) -> list:
        return self.db.fetchall(
            "SELECT * FROM response_logs ORDER BY timestamp DESC LIMIT ?", (limit,)
        )

    def reset_dedup(self) -> None:
        """重置去重记录（用于新会话）"""
        self._executed_actions.clear()
