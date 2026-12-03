"""
WSGI Application Entrypoint for Production Web Deployment (Render / Cloud / PaaS)
Exposes the underlying Flask WSGI server instance for Gunicorn / Uvicorn.
"""

import os
import sys
from pathlib import Path

from dotenv import dotenv_values

# Add project root to path
ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR))

from app.dashboard.app import app

# Underlying WSGI Flask instance used by Gunicorn
server = app.server
application = server

def run_dashboard(debug=False):
    """Run the development server with dashboard-specific settings."""
    settings = {**dotenv_values(ROOT_DIR / ".env"), **os.environ}
    host = settings.get("HOST") or "127.0.0.1"
    port = int(settings.get("PORT") or 8050)
    app.run(host=host, port=port, debug=debug)


if __name__ == "__main__":
    run_dashboard()
