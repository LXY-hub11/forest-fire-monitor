from flask import Flask

from api.routes import api_bp
from web.dashboard import web_bp
from utils.helpers import load_config


def create_app(config_path: str = "config/settings.yaml") -> Flask:
    """创建 Flask 应用"""
    config = load_config(config_path)
    web_cfg = config.get("web", {})

    app = Flask(__name__, template_folder="../web/templates")
    app.config["SECRET_KEY"] = "forest-fire-monitor-2024"

    app.register_blueprint(api_bp)
    app.register_blueprint(web_bp)

    return app


def run_server(config_path: str = "config/settings.yaml"):
    """启动 API + Web 服务"""
    config = load_config(config_path)
    web_cfg = config.get("web", {})
    app = create_app(config_path)
    app.run(
        host=web_cfg.get("host", "0.0.0.0"),
        port=web_cfg.get("port", 5000),
        debug=web_cfg.get("debug", False),
    )
