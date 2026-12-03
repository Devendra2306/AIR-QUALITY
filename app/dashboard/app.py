"""Dash entry point for the air-quality workspace."""

import dash

from app.dashboard.callbacks.mini_project_callbacks import register_mini_project_callbacks
from app.dashboard.dataset import get_mini_project_df
from app.dashboard.components.mini_project_layout import create_mini_project_layout
from app.dashboard.live_views import live_layout, register_live_callbacks


class DashboardApp:
    def __init__(self):
        self.app = dash.Dash(
            __name__,
            title="Air Quality | Analytics",
            meta_tags=[{"name": "viewport", "content": "width=device-width, initial-scale=1"}],
        )
        self.server = self.app.server
        self.server.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
        df = get_mini_project_df()
        cities = sorted(df["city"].dropna().unique()) if "city" in df else []
        self.app.layout = create_mini_project_layout(
            cities,
            self.app.get_asset_url("sample_air_quality_dataset.csv"),
            self.app.get_asset_url("Air_Quality_Mini_Project.ipynb"),
            live_layout(),
        )
        register_mini_project_callbacks(self.app)
        register_live_callbacks(self.app)


dash_app = DashboardApp()
app = dash_app.app
server = dash_app.server
