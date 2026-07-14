import json
import os
from datetime import datetime, timedelta
from typing import Optional

from models.database import Database
from utils.helpers import load_config, ensure_dir
from utils.logger import get_logger

logger = get_logger("reporter")


class ReportGenerator:
    """报告生成器

    支持生成：
    - 日报: 当日气象摘要 + 火险等级 + 告警统计
    - 周报: 趋势分析 + 高风险时段统计
    - 火情报告: 单次火情完整追溯
    """

    def __init__(self, config: dict):
        cfg = config.get("reports", {})
        self.output_dir = cfg.get("output_dir", "./reports")
        self.db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))
        ensure_dir(self.output_dir)

    def generate_daily(self, date_str: Optional[str] = None) -> str:
        """生成日报"""
        if date_str is None:
            date_str = datetime.now().strftime("%Y-%m-%d")
        target_date = f"{date_str}%"

        # 当日气象数据汇总
        weather_stats = self.db.fetchall(
            "SELECT metric, AVG(value) as avg_val, MAX(value) as max_val, "
            "MIN(value) as min_val FROM sensor_readings "
            "WHERE source='weather' AND timestamp LIKE ? "
            "GROUP BY metric",
            (target_date,),
        )

        # 当日火险评估
        assessments = self.db.fetchall(
            "SELECT * FROM fire_risk_assessments WHERE timestamp LIKE ? "
            "ORDER BY timestamp",
            (target_date,),
        )

        # 当日告警
        alerts = self.db.fetchall(
            "SELECT * FROM alerts WHERE timestamp LIKE ? ORDER BY timestamp",
            (target_date,),
        )

        # 当日检测事件
        detections = self.db.fetchall(
            "SELECT * FROM detection_events WHERE timestamp LIKE ? "
            "AND event_type != 'normal' ORDER BY timestamp",
            (target_date,),
        )

        report_lines = [
            "=" * 60,
            f"  森林防火监测日报 - {date_str}",
            "=" * 60,
            "",
            "【气象监测摘要】",
        ]

        for row in weather_stats:
            report_lines.append(
                f"  {row['metric']}: 均值 {row['avg_val']:.1f}  "
                f"最高 {row['max_val']:.1f}  最低 {row['min_val']:.1f}"
            )

        report_lines.extend(["", "【火险评估记录】"])
        if assessments:
            max_risk = max(a["risk_level"] for a in assessments)
            avg_fri = sum(a["fri_index"] for a in assessments) / len(assessments)
            report_lines.append(f"  评估次数: {len(assessments)}")
            report_lines.append(f"  最高火险: {max_risk}级")
            report_lines.append(f"  平均FRI: {avg_fri:.2f}")
            report_lines.append(f"  首次评估: {assessments[0]['timestamp']}")
            report_lines.append(f"  末次评估: {assessments[-1]['timestamp']}")
        else:
            report_lines.append("  当日无评估记录")

        report_lines.extend(["", "【告警统计】"])
        if alerts:
            for lvl in ["red", "orange", "yellow", "blue"]:
                count = sum(1 for a in alerts if a["level"] == lvl)
                if count > 0:
                    report_lines.append(f"  {lvl.upper()}级告警: {count}条")
            report_lines.append(f"  告警总数: {len(alerts)}")
        else:
            report_lines.append("  当日无告警")

        report_lines.extend(["", "【烟火检测异常】"])
        if detections:
            for d in detections:
                report_lines.append(
                    f"  [{d['timestamp']}] {d['event_type']} "
                    f"置信度:{d['confidence']:.2f} 摄像头:{d['camera_id']}"
                )
        else:
            report_lines.append("  当日无异常检测")

        report_lines.extend(["", "=" * 60, "  报告生成时间: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S")])

        content = "\n".join(report_lines)
        filename = f"daily_report_{date_str}.txt"
        filepath = os.path.join(self.output_dir, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        logger.info(f"日报已生成: {filepath}")
        return filepath

    def generate_weekly(self) -> str:
        """生成周报"""
        end_date = datetime.now()
        start_date = end_date - timedelta(days=7)
        start_str = start_date.strftime("%Y-%m-%d")
        end_str = end_date.strftime("%Y-%m-%d")

        # 本周火险趋势
        assessments = self.db.fetchall(
            "SELECT * FROM fire_risk_assessments "
            "WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp",
            (start_str, end_str),
        )

        alerts = self.db.fetchall(
            "SELECT * FROM alerts WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp",
            (start_str, end_str),
        )

        report_lines = [
            "=" * 60,
            f"  森林防火监测周报",
            f"  统计周期: {start_str} ~ {end_str}",
            "=" * 60,
            "",
            "【火险趋势分析】",
        ]

        if assessments:
            levels = [a["risk_level"] for a in assessments]
            avg_fri = sum(a["fri_index"] for a in assessments) / len(assessments)
            high_risk_count = sum(1 for l in levels if l >= 3)
            extreme_count = sum(1 for l in levels if l >= 4)

            report_lines.append(f"  评估总次数: {len(assessments)}")
            report_lines.append(f"  平均FRI指数: {avg_fri:.2f}")
            report_lines.append(f"  高风险(≥3级)次数: {high_risk_count}")
            report_lines.append(f"  极高风险(≥4级)次数: {extreme_count}")
            report_lines.append(f"  最高火险等级: {max(levels)}级")
            report_lines.append(f"  最低火险等级: {min(levels)}级")

        report_lines.extend(["", "【告警汇总】"])
        if alerts:
            for lvl in ["red", "orange", "yellow", "blue"]:
                count = sum(1 for a in alerts if a["level"] == lvl)
                if count > 0:
                    report_lines.append(f"  {lvl.upper()}级告警: {count}条")
            report_lines.append(f"  总告警数: {len(alerts)}")
        else:
            report_lines.append("  本周无告警")

        report_lines.extend(["", "【建议措施】"])
        if assessments:
            avg_level = sum(levels) / len(levels)
            if avg_level >= 3:
                report_lines.append("  - 建议加强巡护频次")
                report_lines.append("  - 检查消防设备状态")
                report_lines.append("  - 严格管控野外火源")
            elif avg_level >= 2:
                report_lines.append("  - 保持常规巡护")
                report_lines.append("  - 关注天气变化")

        report_lines.extend(["", "=" * 60, "  报告生成时间: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S")])

        content = "\n".join(report_lines)
        filename = f"weekly_report_{end_str}.txt"
        filepath = os.path.join(self.output_dir, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        logger.info(f"周报已生成: {filepath}")
        return filepath

    def generate_incident(self, detection_id: int) -> str:
        """生成火情事件报告"""
        detection = self.db.fetchone(
            "SELECT * FROM detection_events WHERE id=?", (detection_id,)
        )
        if not detection:
            return ""

        # 关联的评估和响应
        nearby_assessments = self.db.fetchall(
            "SELECT * FROM fire_risk_assessments "
            "WHERE timestamp BETWEEN datetime(?, '-10 minutes') "
            "AND datetime(?, '+10 minutes') ORDER BY timestamp",
            (detection["timestamp"], detection["timestamp"]),
        )

        report_lines = [
            "=" * 60,
            f"  火情事件报告",
            f"  事件编号: INC-{detection_id:04d}",
            "=" * 60,
            "",
            f"  检测时间: {detection['timestamp']}",
            f"  事件类型: {detection['event_type']}",
            f"  置信度: {detection['confidence']:.2%}",
            f"  摄像头: {detection['camera_id']}",
            f"  位置: {detection['location']}",
            "",
            "【关联火险评估】",
        ]

        if nearby_assessments:
            for a in nearby_assessments:
                report_lines.append(
                    f"  [{a['timestamp']}] FRI:{a['fri_index']:.2f} "
                    f"等级:{a['risk_level']}级 {a['risk_label']}"
                )
        else:
            report_lines.append("  无关联评估记录")

        report_lines.extend(["", "=" * 60])

        content = "\n".join(report_lines)
        filename = f"incident_report_{detection_id:04d}.txt"
        filepath = os.path.join(self.output_dir, filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        logger.info(f"火情报告已生成: {filepath}")
        return filepath
