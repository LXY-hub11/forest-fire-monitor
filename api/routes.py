from flask import Blueprint, jsonify, request

from models.database import Database
from utils.helpers import load_config

config = load_config()
db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.route("/status", methods=["GET"])
def system_status():
    """系统运行状态"""
    latest_assessment = db.get_latest_assessment()
    active_alerts = db.get_active_alerts()
    recent_detections = db.get_recent_detections(5)

    return jsonify({
        "status": "running",
        "latest_assessment": dict(latest_assessment) if latest_assessment else None,
        "active_alerts_count": len(active_alerts),
        "recent_detections": [dict(d) for d in recent_detections],
    })


@api_bp.route("/weather/current", methods=["GET"])
def weather_current():
    """当前气象数据"""
    readings = db.get_latest_readings("weather")
    result = {}
    for r in readings:
        result[r["metric"]] = {
            "value": r["value"],
            "unit": r["unit"],
            "timestamp": r["timestamp"],
        }
    return jsonify(result)


@api_bp.route("/weather/history", methods=["GET"])
def weather_history():
    """历史气象数据"""
    metric = request.args.get("metric", "temperature")
    limit = min(int(request.args.get("limit", 50)), 500)
    rows = db.get_readings_history("weather", metric, limit)
    return jsonify([dict(r) for r in rows])


@api_bp.route("/soil/current", methods=["GET"])
def soil_current():
    """当前土壤数据"""
    readings = db.get_latest_readings("soil")
    result = {}
    for r in readings:
        result[r["metric"]] = {
            "value": r["value"],
            "unit": r["unit"],
            "timestamp": r["timestamp"],
        }
    return jsonify(result)


@api_bp.route("/risk/current", methods=["GET"])
def risk_current():
    """当前火险等级"""
    latest = db.get_latest_assessment()
    if latest:
        return jsonify(dict(latest))
    return jsonify({"error": "暂无评估数据"}), 404


@api_bp.route("/risk/history", methods=["GET"])
def risk_history():
    """历史火险评估"""
    limit = min(int(request.args.get("limit", 50)), 500)
    rows = db.get_assessment_history(limit)
    return jsonify([dict(r) for r in rows])


@api_bp.route("/alerts", methods=["GET"])
def alerts_list():
    """告警列表"""
    include_resolved = request.args.get("all", "0") == "1"
    limit = min(int(request.args.get("limit", 50)), 500)
    if include_resolved:
        rows = db.get_alerts_history(limit)
    else:
        rows = db.get_active_alerts()
    return jsonify([dict(r) for r in rows])


@api_bp.route("/alerts/active", methods=["GET"])
def alerts_active():
    """活跃告警"""
    rows = db.get_active_alerts()
    return jsonify([dict(r) for r in rows])


@api_bp.route("/alerts/<int:alert_id>/acknowledge", methods=["POST"])
def alert_acknowledge(alert_id: int):
    """确认告警"""
    db.acknowledge_alert(alert_id)
    return jsonify({"status": "ok", "message": f"告警 {alert_id} 已确认"})


@api_bp.route("/alerts/<int:alert_id>/resolve", methods=["POST"])
def alert_resolve(alert_id: int):
    """解除告警"""
    db.resolve_alert(alert_id)
    return jsonify({"status": "ok", "message": f"告警 {alert_id} 已解除"})


@api_bp.route("/detections/recent", methods=["GET"])
def detections_recent():
    """最近检测事件"""
    limit = min(int(request.args.get("limit", 20)), 100)
    rows = db.get_recent_detections(limit)
    return jsonify([dict(r) for r in rows])


@api_bp.route("/collect", methods=["POST"])
def trigger_collect():
    """手动触发数据采集（需要外部注入 SensorHub）"""
    return jsonify({"status": "ok", "message": "采集指令已发送"})
