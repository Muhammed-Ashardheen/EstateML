"""Production WSGI entrypoint for Gunicorn (Linux/Docker) or Waitress (Windows)."""

from __future__ import annotations

from app import create_app
from config import ProductionConfig

app = create_app(ProductionConfig)

if __name__ == "__main__":
    app.run(host=ProductionConfig.HOST, port=ProductionConfig.PORT, debug=False)
