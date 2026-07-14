#!/usr/bin/env python3
"""
森林防火智能监测运维系统 - 主入口

用法:
  python main.py run         启动完整监测系统（采集 + 评估 + 告警 + 响应）
  python main.py api         启动 API + Web 仪表盘服务
  python main.py report      生成日报和周报
  python main.py test        运行单元测试
  python main.py collect     执行单次采集并评估
"""

import sys
import time
import threading
from datetime import datetime

from utils.helpers import load_config, ensure_dir
from utils.logger import setup_logger
from models.database import Database
from core.collector import SensorHub
from core.assessor import FireRiskAssessor
from core.detector import SmokeFireDetector
from core.alerter import AlertManager
from core.responder import AutoResponder
from core.reporter import ReportGenerator


class ForestFireMonitor:
    """森林防火监测系统主控制器"""

    def __init__(self, config_path: str = "config/settings.yaml"):
        self.config = load_config(config_path)
        sys_cfg = self.config.get("system", {})

        ensure_dir(sys_cfg.get("data_dir", "./data"))
        ensure_dir(sys_cfg.get("log_dir", "./logs"))

        self.logger = setup_logger("forest_fire", sys_cfg.get("log_dir", "./logs"))
        self.db = Database(sys_cfg.get("db_path", "./data/forest_fire.db"))

        self.hub = SensorHub(self.config)
        self.assessor = FireRiskAssessor(self.config)
        self.detector = SmokeFireDetector(self.config)
        self.alerter = AlertManager(self.config)
        self.responder = AutoResponder(self.config)
        self.reporter = ReportGenerator(self.config)

        self._running = False
        self._cycle_count = 0
        self._start_time: datetime | None = None

    def run_once(self) -> dict:
        """执行一次完整的监测循环"""
        self._cycle_count += 1

        # 1. 数据采集
        collected = self.hub.collect_all()

        # 2. 烟火识别
        detection = self.detector.detect(self.hub.video_frames)

        # 3. 火险评估
        assessment = self.assessor.assess(
            self.hub.weather_data, self.hub.soil_data, detection
        )

        # 4. 告警检查
        alerts = self.alerter.check_and_alert(assessment, detection)
        escalated = self.alerter.escalate(assessment)

        # 5. 自动响应
        responses = []
        responses.extend(self.responder.respond_to_assessment(assessment))
        responses.extend(self.responder.respond_to_detection(detection))
        for alert in alerts:
            responses.extend(self.responder.respond_to_alert(alert))

        return {
            "cycle": self._cycle_count,
            "weather": collected["weather"].to_dict(),
            "soil": collected["soil"].to_dict(),
            "detection": detection.to_dict(),
            "assessment": assessment.to_dict(),
            "alerts": [a.to_dict() for a in alerts],
            "escalated": [a.to_dict() for a in escalated],
            "responses": responses,
        }

    def run_loop(self, interval: int = 5):
        """循环运行监测系统"""
        self._running = True
        self._start_time = datetime.now()
        self.logger.info("=" * 60)
        self.logger.info(f"  森林防火智能监测运维系统 启动")
        self.logger.info(f"  启动时间: {self._start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        self.logger.info(f"  采集间隔: {interval}秒")
        self.logger.info("=" * 60)

        try:
            while self._running:
                result = self.run_once()
                cycle = result["cycle"]
                assessment = result["assessment"]

                # 每次循环输出摘要
                self.logger.info(
                    f"[周期 #{cycle}] 火险:{assessment['risk_label']}({assessment['risk_level']}级) "
                    f"FRI:{assessment['fri_index']} "
                    f"温度:{assessment['temperature']}℃ "
                    f"湿度:{assessment['humidity']}% "
                    f"检测:{result['detection']['label']} "
                    f"告警:{len(result['alerts'])}条 "
                    f"响应:{len(result['responses'])}项"
                )

                time.sleep(interval)
        except KeyboardInterrupt:
            self.logger.info("收到中断信号，正在停止...")
        finally:
            self._running = False
            self.logger.info("系统已停止")

    def stop(self):
        self._running = False


def cmd_run():
    """CLI: 启动监测系统"""
    interval = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    monitor = ForestFireMonitor()
    monitor.run_loop(interval)


def cmd_api():
    """CLI: 启动 API 服务"""
    from api.server import run_server
    print("启动 API + Web 仪表盘服务...")
    print("API 地址: http://localhost:5000/api/")
    print("仪表盘: http://localhost:5000/")
    run_server()


def cmd_collect():
    """CLI: 单次采集"""
    monitor = ForestFireMonitor()
    result = monitor.run_once()
    import json
    print(json.dumps({
        "cycle": result["cycle"],
        "weather": result["weather"],
        "soil": result["soil"],
        "detection": result["detection"],
        "assessment": result["assessment"],
        "alerts_count": len(result["alerts"]),
        "responses_count": len(result["responses"]),
    }, ensure_ascii=False, indent=2))


def cmd_report():
    """CLI: 生成报告"""
    monitor = ForestFireMonitor()
    daily = monitor.reporter.generate_daily()
    weekly = monitor.reporter.generate_weekly()
    print(f"日报: {daily}")
    print(f"周报: {weekly}")


def cmd_test():
    """CLI: 运行测试"""
    import subprocess
    subprocess.run([sys.executable, "-m", "pytest", "tests/", "-v", "-s"])


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        print("可用命令: run [间隔秒数], api, collect, report, test")
        sys.exit(1)

    cmd = sys.argv[1].lower()
    commands = {
        "run": cmd_run,
        "api": cmd_api,
        "collect": cmd_collect,
        "report": cmd_report,
        "test": cmd_test,
    }

    if cmd in commands:
        commands[cmd]()
    else:
        print(f"未知命令: {cmd}")
        print("可用命令: run, api, collect, report, test")
        sys.exit(1)


if __name__ == "__main__":
    main()
