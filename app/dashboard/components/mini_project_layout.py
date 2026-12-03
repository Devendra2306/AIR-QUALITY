"""Layouts for the public air-quality dashboard."""

from dash import dcc, html

from app.dashboard.components.layout import create_panel


PAGES = {
    "tab-eda": ("Overview", "▦"),
    "tab-live": ("Live air quality", "◉"),
    "tab-map": ("Station map", "⌖"),
    "tab-ml": ("Model lab", "◇"),
    "tab-sim": ("AQI simulator", "≋"),
    "tab-guide": ("Resources", "▤"),
}

POLLUTANTS = {
    "pm25": "PM2.5 (µg/m³)",
    "pm10": "PM10 (µg/m³)",
    "no2": "NO₂ (µg/m³)",
    "so2": "SO₂ (µg/m³)",
    "co": "CO (mg/m³)",
    "o3": "O₃ (µg/m³)",
}

SIM_INPUTS = {
    "pm25": (0, 300, 45),
    "pm10": (0, 500, 85),
    "no2": (0, 150, 28),
    "so2": (0, 100, 14),
    "co": (0, 10, 0.9),
    "o3": (0, 150, 32),
    "temperature": (-30, 60, 26),
    "humidity": (0, 100, 65),
    "wind_speed": (0, 100, 8),
}

SIM_LABELS = {
    **POLLUTANTS,
    "temperature": "Temperature (°C)",
    "humidity": "Humidity (%)",
    "wind_speed": "Wind speed (m/s)",
}


def graph(graph_id):
    frame_class = {
        "chart-geospatial-map": "quality-chart-frame map-chart-frame",
        "sim-gauge": "quality-chart-frame gauge-chart-frame",
    }.get(graph_id, "quality-chart-frame")
    return html.Div(
        dcc.Loading(
            dcc.Graph(
                id=graph_id,
                responsive=True,
                config={"displaylogo": False, "scrollZoom": False},
                style={"height": "100%"},
            ),
            parent_style={"height": "100%"},
            style={"height": "100%"},
            color="#087f73",
            delay_show=200,
        ),
        className=frame_class,
    )


def city_filter(component_id, cities):
    return dcc.Dropdown(
        id=component_id,
        options=[{"label": "All cities", "value": "ALL"}] + [
            {"label": city, "value": city} for city in cities
        ],
        value="ALL",
        clearable=False,
        className="quality-select",
    )


def page_intro(title, description):
    return html.Div([html.H1(title), html.P(description)], className="page-intro")


def overview(cities, dataset_url):
    return [
        html.Section(
            className="quality-hero",
            children=[
                html.Div("AIR QUALITY INDEX", className="hero-kicker"),
                html.H1("Air quality overview"),
                html.P("Explore air quality across cities, compare pollution levels, and see how AQI changes over time."),
                html.Div(className="quality-actions hero-actions", children=[
                    html.Button("View live air quality", id="quality-open-live", n_clicks=0, className="quality-button hero-button"),
                    html.A("Download sample CSV", href=dataset_url, download="sample_air_quality_dataset.csv", className="quality-button hero-secondary"),
                ]),
            ],
        ),
        html.Div(id="mini-kpi-cards", className="summary-section"),
        html.Div(className="overview-grid", children=[
            html.Section(className="panel chart-panel", children=[
                html.Div(className="section-heading", children=[
                    html.Div([html.H2("AQI over time"), html.P("Daily average and 7-day moving average")]),
                    html.Div([
                        html.Label("City", htmlFor="mini-trend-city"),
                        city_filter("mini-trend-city", cities),
                    ], className="filter-field"),
                ]),
                graph("chart-temporal-trend"),
            ]),
            html.Section(className="panel city-panel", children=[
                html.H2("City snapshot"),
                html.P("Ranked by average AQI"),
                html.Div(id="mini-city-snapshot"),
            ]),
        ]),
        html.Details(className="quality-details", children=[
            html.Summary("Explore more charts"),
            html.Div(className="quality-grid", children=[
                create_panel("AQI distribution", [graph("chart-aqi-dist")]),
                create_panel("AQI categories", [graph("chart-category-pie")]),
                create_panel("Average pollutant levels", [graph("chart-pollutant-means")]),
                create_panel("Particulate matter by city", [graph("chart-city-pollutants")]),
                create_panel("Pollutant correlations", [graph("chart-correlation-heatmap")]),
            ]),
        ]),
    ]


def station_map(cities):
    return [
        page_intro("Station map", "Explore locations in the active dataset and compare their average AQI or pollutant levels."),
        html.Div(className="panel quality-filters", children=[
            html.Div([
                html.Label("City", htmlFor="map-city-filter"),
                city_filter("map-city-filter", cities),
            ], className="filter-field"),
            html.Div([
                html.Label("Map metric", htmlFor="map-metric-select"),
                dcc.Dropdown(
                    id="map-metric-select",
                    options=[{"label": "Average AQI", "value": "aqi"}],
                    value="aqi",
                    clearable=False,
                    className="quality-select",
                ),
            ], className="filter-field"),
        ]),
        html.Div(id="map-kpi-grid"),
        create_panel("Mapped locations", [
            html.P("Locations without coordinates may use a known city center. Marker color shows the average AQI category. Marker size reflects the selected metric.", className="panel-copy"),
            graph("chart-geospatial-map"),
        ]),
        create_panel("Location rankings", [html.Div(id="table-location-rankings")]),
    ]


def model_lab():
    return [
        page_intro("Model lab", "Compare three AQI models using the sample dataset or a dataset of your own."),
        create_panel("Training dataset", [
            html.Div(className="quality-grid", children=[
                html.Div([
                    dcc.Upload(
                        id="mini-csv-upload",
                        children=html.Div([html.Strong("Choose a file"), html.Span(" or drag it here")]),
                        accept=".csv,.zip",
                        className="quality-upload",
                    ),
                    html.P("CSV or ZIP containing CSV. Up to 2 MB and 10,000 rows. Include an AQI column and at least one supported pollutant or weather field.", className="upload-help"),
                ]),
                html.Div([
                    html.Div(id="mini-dataset-banner", className="dataset-banner"),
                    html.Div([
                        html.Button("Use sample dataset", id="mini-reset-btn", n_clicks=0, className="quality-button secondary-button"),
                        html.Button("Retrain models", id="mini-retrain-btn", n_clicks=0, className="quality-button primary-button"),
                    ], className="quality-actions"),
                    html.Div(id="mini-upload-status", role="status", className="upload-status"),
                ]),
            ]),
        ]),
        create_panel("Model performance", [
            html.P("Scores use a held-out 20% test split. Lower error and higher R² indicate a closer fit on that split.", className="panel-copy"),
            dcc.Loading(html.Div(id="mini-model-comparison-table"), color="#087f73", delay_show=200),
        ]),
        html.Div(className="quality-grid", children=[
            create_panel("Actual vs. predicted AQI", [
                html.Label("Model", htmlFor="mini-model-select", className="field-label"),
                dcc.Dropdown(
                    id="mini-model-select",
                    options=[
                        {"label": "PCA + Linear Regression", "value": "pca"},
                        {"label": "Linear Regression", "value": "lr"},
                        {"label": "Random Forest", "value": "rf"},
                    ],
                    value="pca",
                    clearable=False,
                    className="quality-select",
                ),
                graph("chart-actual-vs-pred"),
            ]),
            create_panel("PCA explained variance", [graph("chart-pca-scree")]),
        ]),
    ]


def simulator():
    return [
        page_intro("AQI simulator", "Change pollutant or weather values to see how the PCA model estimates AQI. Use the estimate to explore model behavior."),
        html.Div(className="quality-grid simulator-panels", children=[
            create_panel("Input conditions", [
                html.Div(className="sim-inputs", children=[
                    html.Div([
                        html.Label(SIM_LABELS[feature], htmlFor=f"sim-{feature}"),
                        dcc.Input(
                            id=f"sim-{feature}", type="number", min=low, max=high,
                            value=default, step="any", debounce=True,
                        ),
                    ], className="sim-input")
                    for feature, (low, high, default) in SIM_INPUTS.items()
                ]),
            ]),
            create_panel("Estimated air quality", [
                html.Div(id="sim-advisory-card", role="status", className="sim-result"),
                graph("sim-gauge"),
            ]),
        ]),
    ]


def resources(dataset_url, notebook_url):
    return [
        page_intro("Project resources", "Download the sample data and reproduce the analysis in the companion notebook."),
        html.Div(className="quality-grid", children=[
            create_panel("Sample dataset", [
                html.P("Synthetic air-quality observations for Indian cities. Includes pollutant concentrations, weather fields, coordinates, and AQI.", className="panel-copy"),
                html.A("Download CSV", href=dataset_url, download="sample_air_quality_dataset.csv", className="quality-button primary-button"),
            ]),
            create_panel("Analysis notebook", [
                html.P("Walk through data exploration, PCA and model evaluation in Jupyter or upload the downloaded notebook to Google Colab.", className="panel-copy"),
                html.Div([
                    html.A("Download notebook", href=notebook_url, download="Air_Quality_Mini_Project.ipynb", className="quality-button primary-button"),
                    html.A("Open Google Colab", href="https://colab.research.google.com", target="_blank", rel="noopener noreferrer", className="quality-button secondary-button"),
                ], className="quality-actions"),
            ]),
        ]),
    ]


def create_mini_project_layout(cities, dataset_url, notebook_url, live_page):
    """Keep panels mounted so controls and data survive navigation."""
    panels = {
        "tab-eda": overview(cities, dataset_url),
        "tab-live": live_page,
        "tab-map": station_map(cities),
        "tab-ml": model_lab(),
        "tab-sim": simulator(),
        "tab-guide": resources(dataset_url, notebook_url),
    }
    return html.Div(className="quality-app", children=[
        dcc.Store(id="mini-workspace", storage_type="memory"),
        html.A("Skip to content", href="#quality-main", className="skip-link"),
        html.Aside(className="quality-sidebar", children=[
            html.Div(className="quality-brand", children=[
                html.Span("≋", className="brand-mark", **{"aria-hidden": "true"}),
                html.Div([html.Strong("Air Quality"), html.Span("Analytics workspace")]),
            ]),
            html.Nav(
                dcc.RadioItems(
                    id="mini-project-tabs",
                    options=[
                        {"label": html.Span([html.Span(icon, className="nav-icon", **{"aria-hidden": "true"}), label], className="nav-label"), "value": page}
                        for page, (label, icon) in PAGES.items()
                    ],
                    value="tab-eda",
                    className="quality-navigation",
                ),
                **{"aria-label": "Dashboard sections"},
            ),
            html.Div("AQI analysis project", className="sidebar-footer"),
        ]),
        html.Div(className="quality-body", children=[
            html.Header(className="quality-topbar", children=[
                html.Span("Overview", id="quality-page-label"),
                html.Span("Sample dataset", id="quality-source", className="source-pill"),
                html.Span("External feeds", id="quality-live-source", className="source-pill", hidden=True),
            ]),
            html.Main(
                id="quality-main",
                className="quality-main",
                tabIndex=-1,
                children=[
                    html.Section(children, id=f"quality-{page}", hidden=page != "tab-eda", className="quality-page")
                    for page, children in panels.items()
                ],
            ),
        ]),
    ])
