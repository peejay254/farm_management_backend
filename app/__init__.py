"""Application factory."""
import logging
import os

from flask import Flask, request
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import build_config, validate_config
from app.database import connection
from app.extensions import limiter
from app.utils.responses import FMSJSONProvider, register_error_handlers


def register_blueprints(app):
    from app.routes import (health_routes, auth_routes, user_routes, farm_routes, block_routes,            # Batch 1
                            crop_routes, production_routes, upload_routes,                                  # Batch 2
                            inventory_routes, harvest_routes, finance_routes,                              # Batch 3
                            weather_routes, pest_disease_routes, task_routes,                               # Batch 4
                            dashboard_routes, report_routes)                                                # Batch 5
    for module in (health_routes, auth_routes, user_routes, farm_routes, block_routes,
                   crop_routes, production_routes, upload_routes,
                   inventory_routes, harvest_routes, finance_routes,
                   weather_routes, pest_disease_routes, task_routes,
                   dashboard_routes, report_routes):
        app.register_blueprint(module.bp)


def create_app(config_overrides=None):
    app = Flask(__name__)
    cfg = build_config(config_overrides)
    validate_config(cfg)
    app.config.update(cfg)
    app.json = FMSJSONProvider(app)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if cfg["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    CORS(app, resources={r"/api/*": {"origins": cfg["CORS_ORIGINS"]}}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
         allow_headers=["Authorization", "Content-Type"], max_age=600)
    limiter.init_app(app)
    connection.init_app(app)
    register_error_handlers(app)
    register_blueprints(app)
    os.makedirs(cfg["UPLOAD_FOLDER"], exist_ok=True)

    from app.cli import register_cli, register_alert_cli
    register_cli(app)
    register_alert_cli(app)

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        if request.is_secure:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp

    return app
