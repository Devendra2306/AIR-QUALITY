"""Dash callbacks for a browser-local dataset and on-demand analytics."""

import io
import json
import logging
from functools import lru_cache
from pathlib import PurePosixPath
from uuid import uuid4

import numpy as np
import pandas as pd
from dash import Input, Output, State, ctx, html, no_update
from dash.exceptions import PreventUpdate


from app.dashboard.components.charts import create_empty_figure
from app.dashboard.components.layout import create_metric_card, create_metric_grid
from app.dashboard.components.mini_project_charts import (
    create_actual_vs_predicted_chart,
    create_aqi_distribution_chart,
    create_category_pie_chart,
    create_city_pollutant_chart,
    create_correlation_heatmap,
    create_geospatial_map,
    create_location_kpis,
    create_location_ranking_table,
    create_mini_gauge,
    create_pca_variance_chart,
    create_pollutant_levels_chart,
    create_temporal_trends_chart,
    extract_location_dataframe,
    get_aqi_category_info,
    train_mini_project_models,
)
from app.dashboard.components.mini_project_layout import PAGES, POLLUTANTS, SIM_INPUTS, SIM_LABELS
from app.dashboard.dataset import get_mini_project_df, parse_uploaded_contents


logger = logging.getLogger(__name__)
MODEL_NAMES = {"pca": "PCA + Linear Regression", "lr": "Linear Regression", "rf": "Random Forest"}


def workspace_data(workspace):
    if not workspace or not workspace.get("dataset"):
        return get_mini_project_df()
    return pd.read_json(io.StringIO(workspace["dataset"]), orient="split", convert_dates=["timestamp"], dtype={
        "city": "string", "location": "string",
    })


@lru_cache(maxsize=8)
def workspace_models(dataset, revision):
    # A revision invalidates the deterministic model cache when retraining is requested.
    return train_mini_project_models(workspace_data({"dataset": dataset}))


def model_results(workspace):
    workspace = workspace or {}
    return workspace_models(workspace.get("dataset"), workspace.get("revision"))


def city_options(cities):
    return [{"label": "All cities", "value": "ALL"}] + [
        {"label": str(city), "value": str(city)} for city in sorted(cities)
    ]


def model_table(models):
    rows = []
    for key, name in MODEL_NAMES.items():
        metrics = models[f"{key}_metrics"]
        rows.append(html.Tr([
            html.Th(name, scope="row"),
            html.Td(f"{metrics['mae']:.2f}"),
            html.Td(f"{metrics['mse']:.2f}"),
            html.Td(f"{metrics['rmse']:.2f}"),
            html.Td(f"{metrics['r2']:.3f}"),
        ]))
    return html.Div(
        html.Table([
            html.Thead(html.Tr([html.Th(label, scope="col") for label in ("Model", "MAE", "MSE", "RMSE", "R²")])),
            html.Tbody(rows),
        ], className="quality-table"),
        className="quality-table-wrap",
        tabIndex=0,
        **{"aria-label": "Model performance table"},
    )


def register_mini_project_callbacks(app):
    """Connect dashboard navigation, dataset selection, and analytics."""
    page_labels = json.dumps({page: label for page, (label, _) in PAGES.items()})
    app.clientside_callback(
        f"""function(page) {{
            const labels = {page_labels};
            if (dash_clientside.callback_context.triggered_id === "mini-project-tabs") {{
                window.scrollTo(0, 0);
            }}
            const live = page === "tab-live";
            return [...Object.keys(labels).map(key => key !== page), labels[page], live, !live, !live];
        }}""",
        [Output(f"quality-{page}", "hidden") for page in PAGES] + [
            Output("quality-page-label", "children"),
            Output("quality-source", "hidden"),
            Output("quality-live-source", "hidden"),
            Output("live-air-interval", "disabled"),
        ],
        Input("mini-project-tabs", "value"),
    )
    app.clientside_callback(
        "function() { return 'tab-live'; }",
        Output("mini-project-tabs", "value"),
        Input("quality-open-live", "n_clicks"),
        prevent_initial_call=True,
    )

    @app.callback(
        Output("mini-workspace", "data"),
        Output("mini-upload-status", "children"),
        Output("mini-csv-upload", "contents"),
        Input("mini-csv-upload", "contents"),
        Input("mini-reset-btn", "n_clicks"),
        Input("mini-retrain-btn", "n_clicks"),
        State("mini-csv-upload", "filename"),
        State("mini-workspace", "data"),
        running=[
            (Output("mini-csv-upload", "disabled"), True, False),
            (Output("mini-reset-btn", "disabled"), True, False),
            (Output("mini-retrain-btn", "disabled"), True, False),
        ],
        prevent_initial_call=True,
    )
    def change_workspace(contents, _reset, _retrain, filename, workspace):
        trigger = ctx.triggered_id
        if trigger == "mini-reset-btn":
            return None, html.Span("Sample dataset restored.", className="status-success"), None

        try:
            if trigger == "mini-csv-upload":
                if not contents or not filename:
                    raise PreventUpdate
                df = parse_uploaded_contents(contents, filename)
                name = PurePosixPath(filename.replace(chr(92), "/")).name[:120]
                update = {"filename": name, "dataset": df.to_json(orient="split", date_format="iso")}
                message = f"Loaded {name}. Models trained on {len(df):,} usable rows."
            else:
                update = {**(workspace or {}), "revision": uuid4().hex}
                message = "Models retrained on the active dataset."
            model_results(update)
        except PreventUpdate:
            raise
        except ValueError as exc:
            return no_update, html.Span(str(exc), className="status-error"), None
        except Exception:
            logger.exception("Could not update model workspace")
            return no_update, html.Span("The models could not be trained on this dataset.", className="status-error"), None
        return update, html.Span(message, className="status-success"), None

    @app.callback(
        Output("quality-source", "children"),
        Output("mini-dataset-banner", "children"),
        Output("mini-kpi-cards", "children"),
        Output("mini-city-snapshot", "children"),
        Output("mini-trend-city", "options"),
        Output("mini-trend-city", "value"),
        Input("mini-workspace", "data"),
        State("mini-trend-city", "value"),
    )
    def describe_workspace(workspace, selected_city):
        df = workspace_data(workspace)
        name = (workspace or {}).get("filename")
        source = "Uploaded dataset" if name else "Sample dataset"
        details = f"{name} · {len(df):,} usable rows" if name else f"Synthetic sample data · {len(df):,} observations"
        cities = df.groupby("city", observed=True)["aqi"].mean().sort_values(ascending=False) if "city" in df else pd.Series(dtype=float)
        avg_aqi = float(df["aqi"].mean())
        category, _ = get_aqi_category_info(avg_aqi)
        dates = df["timestamp"].dropna() if "timestamp" in df else None
        period = f"{dates.min():%d %b} – {dates.max():%d %b %Y}" if dates is not None and not dates.empty else "No timestamps"
        cards = create_metric_grid([
            create_metric_card("Average AQI", f"{avg_aqi:.1f}", "amber", trend=category, icon="≋"),
            create_metric_card("Observations", f"{len(df):,}", "green", trend=source, icon="▤"),
            create_metric_card("Cities covered", str(len(cities)), "blue", trend="Named in the dataset", icon="⌖"),
            create_metric_card("Date range", period, "purple", trend="Observation period", icon="▦"),
        ])
        snapshot = html.P("Add city names to compare locations.", className="inline-empty")
        if not cities.empty:
            snapshot = html.Ol([
                html.Li([
                    html.Span(city, className="snapshot-city"),
                    html.Span(f"{aqi:.1f}", className="snapshot-aqi"),
                    html.Progress(value=float(aqi), max=500, **{"aria-label": f"{city} average AQI"}),
                ])
                for city, aqi in cities.head(6).items()
            ], className="city-snapshot")
        return source, details, cards, snapshot, city_options(cities.index), selected_city if selected_city in cities.index else "ALL"

    @app.callback(
        Output("chart-temporal-trend", "figure"),
        Input("mini-project-tabs", "value"),
        Input("mini-workspace", "data"),
        Input("mini-trend-city", "value"),
    )
    def update_trend(page, workspace, city):
        if page != "tab-eda":
            raise PreventUpdate
        return create_temporal_trends_chart(workspace_data(workspace), city=None if city == "ALL" else city)

    @app.callback(
        [Output(graph, "figure") for graph in (
            "chart-aqi-dist", "chart-category-pie", "chart-pollutant-means",
            "chart-city-pollutants", "chart-correlation-heatmap",
        )],
        Input("mini-project-tabs", "value"),
        Input("mini-workspace", "data"),
    )
    def update_exploratory_charts(page, workspace):
        if page != "tab-eda":
            raise PreventUpdate
        df = workspace_data(workspace)
        return [create_aqi_distribution_chart(df), create_category_pie_chart(df),
                create_pollutant_levels_chart(df), create_city_pollutant_chart(df),
                create_correlation_heatmap(df)]

    @app.callback(
        Output("map-city-filter", "options"),
        Output("map-city-filter", "value"),
        Output("map-metric-select", "options"),
        Output("map-metric-select", "value"),
        Input("mini-workspace", "data"),
        State("map-city-filter", "value"),
        State("map-metric-select", "value"),
    )
    def update_map_filters(workspace, city, metric):
        summary, _ = extract_location_dataframe(workspace_data(workspace))
        cities = summary["city"].unique() if summary is not None else []
        metrics = [{"label": "Average AQI", "value": "aqi"}]
        if summary is not None:
            metrics.extend({"label": label, "value": key} for key, label in POLLUTANTS.items() if key in summary)
        return (city_options(cities), city if city in cities else "ALL",
                metrics, metric if metric in {option["value"] for option in metrics} else "aqi")

    @app.callback(
        Output("chart-geospatial-map", "figure"),
        Output("map-kpi-grid", "children"),
        Output("table-location-rankings", "children"),
        Input("mini-project-tabs", "value"),
        Input("mini-workspace", "data"),
        Input("map-city-filter", "value"),
        Input("map-metric-select", "value"),
    )
    def update_map(page, workspace, city, metric):
        if page != "tab-map":
            raise PreventUpdate
        summary, _ = extract_location_dataframe(workspace_data(workspace))
        if summary is None or summary.empty:
            return create_empty_figure("No locations to map", height=420), None, html.P(
                "Add valid latitude and longitude columns or use names of supported Indian cities.",
                className="inline-empty",
            )
        if city not in (None, "ALL"):
            filtered = summary.loc[summary["city"] == city]
            if not filtered.empty:
                summary = filtered
        return (create_geospatial_map(summary, metric=metric),
                create_location_kpis(summary), create_location_ranking_table(summary))

    @app.callback(
        Output("mini-model-comparison-table", "children"),
        Output("chart-actual-vs-pred", "figure"),
        Output("chart-pca-scree", "figure"),
        Input("mini-project-tabs", "value"),
        Input("mini-workspace", "data"),
        Input("mini-model-select", "value"),
    )
    def update_model_lab(page, workspace, selected_model):
        if page != "tab-ml":
            raise PreventUpdate
        models = model_results(workspace)
        selection = selected_model if selected_model in MODEL_NAMES else "pca"
        return (
            model_table(models),
            create_actual_vs_predicted_chart(models["y_test"], models[f"{selection}_pred"], MODEL_NAMES[selection]),
            create_pca_variance_chart(models["pca_variance_ratio"]),
        )

    @app.callback(
        Output("sim-gauge", "figure"),
        Output("sim-advisory-card", "children"),
        Input("mini-project-tabs", "value"),
        Input("mini-workspace", "data"),
        [Input(f"sim-{feature}", "value") for feature in SIM_INPUTS],
    )
    def simulate(page, workspace, *values):
        if page != "tab-sim":
            raise PreventUpdate
        models = model_results(workspace)
        inputs = dict(zip(SIM_INPUTS, values))
        features = models["features"]
        for feature in features:
            low, high, _ = SIM_INPUTS[feature]
            value = inputs[feature]
            if value is None or not low <= value <= high:
                return create_empty_figure("Enter valid values to estimate AQI", height=280), html.P(
                    f"Enter a value from {low} to {high} for {SIM_LABELS[feature]}.", className="status-error"
                )
        vector = np.array([[inputs[feature] for feature in features]])
        prediction = float(models["pca_pipeline"].predict(vector)[0])
        aqi = round(float(np.clip(prediction, 0, 500)), 1)
        category, color = get_aqi_category_info(aqi)
        return create_mini_gauge(aqi, category, color), html.Div([
            html.Strong(f"{aqi:.1f} AQI · {category}"),
            html.P("Model estimate for the entered conditions."),
            html.P("Inputs used: " + ", ".join(SIM_LABELS[feature].split(" (")[0] for feature in features) + "."),
        ])
