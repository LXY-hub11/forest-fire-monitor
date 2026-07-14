from flask import Blueprint, render_template

from models.database import Database
from utils.helpers import load_config

config = load_config()
db = Database(config.get("system", {}).get("db_path", "./data/forest_fire.db"))

web_bp = Blueprint("web", __name__, template_folder="templates")


@web_bp.route("/")
def index():
    """监控仪表盘主页"""
    return render_template("index.html")


@web_bp.route("/api/full-status")
def full_status():
    """获取仪表盘需要的全部数据"""
    from flask import jsonify

    latest_assess = db.get_latest_assessment()
    weather = db.get_latest_readings("weather")
    soil = db.get_latest_readings("soil")
    active_alerts = db.get_active_alerts()
    recent_detections = db.get_recent_detections(10)
    assessment_history = db.get_assessment_history(50)

    weather_dict = {}
    for r in weather:
        weather_dict[r["metric"]] = {
            "value": r["value"], "unit": r["unit"], "timestamp": r["timestamp"]
        }

    soil_dict = {}
    for r in soil:
        soil_dict[r["metric"]] = {
            "value": r["value"], "unit": r["unit"], "timestamp": r["timestamp"]
        }

    return jsonify({
        "assessment": dict(latest_assess) if latest_assess else None,
        "weather": weather_dict,
        "soil": soil_dict,
        "active_alerts": [dict(a) for a in active_alerts],
        "recent_detections": [dict(d) for d in recent_detections],
        "assessment_history": [dict(a) for a in assessment_history],
    })
