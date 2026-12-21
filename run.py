"""Application entrypoint for running the EstateML web server locally or in configured environments."""

from __future__ import annotations

import os

from app import create_app
from config import DevelopmentConfig, ProductionConfig

_active_env = os.environ.get("FLASK_ENV", "development").strip().lower()
_config_cls = ProductionConfig if _active_env == "production" else DevelopmentConfig

app = create_app(_config_cls)

if __name__ == "__main__":
    app.run(host=app.config["HOST"], port=app.config["PORT"], debug=app.config["DEBUG"])
