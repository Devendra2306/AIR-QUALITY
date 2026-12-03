"""Charts and model evaluation for the air-quality workspace."""

from html import escape

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import html
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.dashboard.components.charts import create_empty_figure


TEAL = "#087f73"
AQI_COLORS = {
    "Good": "#087f73",
    "Satisfactory": "#517b22",
    "Moderate": "#a47012",
    "Poor": "#bf5619",
    "Very Poor": "#b83547",
    "Severe": "#7e244f",
}
POLLUTANT_LABELS = {
    "pm25": "PM2.5", "pm10": "PM10", "no2": "NO₂", "so2": "SO₂", "co": "CO", "o3": "O₃",
}
FEATURES = [*POLLUTANT_LABELS, "temperature", "humidity", "wind_speed"]


def chart_style(figure, height=300):
    figure.update_layout(
        template="plotly_white",
        height=height,
        margin={"l": 52, "r": 18, "t": 30, "b": 52},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#ffffff",
        font={"family": "Segoe UI, Arial, sans-serif", "size": 12, "color": "#485a68"},
        legend={"orientation": "h", "x": 0, "y": 1.03, "yanchor": "bottom"},
        hoverlabel={"bgcolor": "#15383a", "font_color": "#ffffff"},
    )
    figure.update_xaxes(automargin=True, gridcolor="#edf2f3", zeroline=False)
    figure.update_yaxes(automargin=True, gridcolor="#edf2f3", zeroline=False)
    return figure


def get_aqi_category_info(value):
    """Return the category label and chart color for the AQI value."""
    for ceiling, category in zip((50, 100, 200, 300, 400, 500), AQI_COLORS):
        if value <= ceiling:
            return category, AQI_COLORS[category]
    return "Severe", AQI_COLORS["Severe"]


def create_temporal_trends_chart(df, city=None):
    plot_df = df.loc[df["city"] == city] if city and "city" in df else df
    if "timestamp" not in plot_df or not plot_df["timestamp"].notna().any():
        return create_empty_figure("No dated observations to chart", height=300)
    daily = plot_df.groupby(pd.Grouper(key="timestamp", freq="D"))["aqi"].mean().dropna()
    moving = daily.rolling("7D").mean()
    figure = go.Figure([
        go.Scatter(
            x=daily.index, y=daily, mode="lines+markers", name="Daily average",
            line={"color": "#93b9b3", "width": 1.5}, marker={"size": 4},
            hovertemplate="%{x|%d %b %Y}<br>Daily average: %{y:.1f}<extra></extra>",
        ),
        go.Scatter(
            x=moving.index, y=moving, mode="lines+markers", name="7-day average",
            line={"color": TEAL, "width": 2.8}, marker={"size": 4},
            fill="tozeroy", fillcolor="rgba(8,127,115,.08)",
            hovertemplate="%{x|%d %b %Y}<br>7-day average: %{y:.1f}<extra></extra>",
        ),
    ])
    figure.update_layout(hovermode="x unified", yaxis_title="AQI")
    figure.update_yaxes(rangemode="tozero")
    return chart_style(figure)


def create_aqi_distribution_chart(df):
    return chart_style(px.histogram(
        df, x="aqi", nbins=24, color="aqi_category",
        color_discrete_map=AQI_COLORS, labels={"aqi": "AQI", "aqi_category": "Category"},
        category_orders={"aqi_category": list(AQI_COLORS)},
    ).update_yaxes(title_text="Observations"))


def create_category_pie_chart(df):
    counts = df["aqi_category"].value_counts().rename_axis("Category").reset_index(name="Observations")
    return chart_style(px.pie(
        counts, values="Observations", names="Category", hole=0.62,
        color="Category", color_discrete_map=AQI_COLORS,
    ).update_traces(textinfo="percent"))


def create_pollutant_levels_chart(df):
    concentrations = [key for key in POLLUTANT_LABELS if key != "co" and key in df]
    figure = go.Figure()
    for columns, units in ((concentrations, "µg/m³"), (["co"] if "co" in df else [], "mg/m³")):
        figure.add_trace(go.Bar(
            x=[f"{POLLUTANT_LABELS[key]} ({units})" for key in columns],
            y=[df[key].mean() for key in columns],
            marker_color=TEAL, name=units, showlegend=bool(columns),
            yaxis="y2" if units == "mg/m³" else "y",
            hovertemplate=f"%{{x}}: %{{y:.2f}} {units}<extra></extra>",
        ))
    if not concentrations and "co" not in df:
        return create_empty_figure("No pollutant measurements available", height=300)
    figure.update_layout(
        yaxis={"title": "µg/m³", "visible": bool(concentrations)},
        yaxis2={"title": "mg/m³", "side": "right", "overlaying": "y", "visible": "co" in df},
    )
    return chart_style(figure)


def create_city_pollutant_chart(df):
    columns = [key for key in ("pm25", "pm10") if key in df]
    if "city" not in df or not columns or df["city"].dropna().empty:
        return create_empty_figure("City and particulate measurements are needed", height=300)
    summary = df.groupby("city", observed=True)[columns].mean().dropna(how="all").head(20)
    figure = go.Figure([
        go.Bar(x=summary.index, y=summary[key], name=POLLUTANT_LABELS[key], marker_color=color)
        for key, color in zip(columns, (TEAL, "#84b7aa"))
    ])
    return chart_style(figure.update_layout(barmode="group", yaxis_title="µg/m³"))


def create_correlation_heatmap(df):
    corr = df[[key for key in [*FEATURES, "aqi"] if key in df]].corr().round(2)
    labels = [POLLUTANT_LABELS.get(key, key.replace("_", " ").title()) for key in corr.columns]
    return chart_style(go.Figure(go.Heatmap(
        z=corr.to_numpy(), x=labels, y=labels, zmin=-1, zmax=1,
        colorscale="BrBG", colorbar={"title": "r"},
        hovertemplate="%{x} and %{y}: %{z:.2f}<extra></extra>",
    )), height=350)


def train_mini_project_models(df):
    """Train all three estimators on the same reproducible train/test split."""
    features = [key for key in FEATURES if key in df]
    training = df.dropna(subset=["aqi"])
    if len(training) > 8000:
        training = training.sample(n=8000, random_state=42)
    x_train, x_test, y_train, y_test = train_test_split(
        training[features], training["aqi"], test_size=0.20, random_state=42
    )
    features = [key for key in features if x_train[key].nunique() >= 2]
    if not features:
        raise ValueError("The training split needs at least one field with varying numeric values.")
    x_train, x_test = x_train[features].to_numpy(), x_test[features].to_numpy()
    pipelines = {
        "lr": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", LinearRegression()),
        ]),
        "pca": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("pca", PCA(n_components=0.95, svd_solver="full")),
            ("model", LinearRegression()),
        ]),
        "rf": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestRegressor(n_estimators=50, max_depth=10, random_state=42, n_jobs=1)),
        ]),
    }
    results = {"features": features, "y_test": y_test.to_numpy()}
    for name, pipeline in pipelines.items():
        pipeline.fit(x_train, y_train)
        predictions = pipeline.predict(x_test)
        mse = mean_squared_error(y_test, predictions)
        results[f"{name}_pred"] = predictions
        results[f"{name}_metrics"] = {
            "mae": mean_absolute_error(y_test, predictions), "mse": mse,
            "rmse": np.sqrt(mse), "r2": r2_score(y_test, predictions),
        }
    results["pca_pipeline"] = pipelines["pca"]
    results["pca_variance_ratio"] = pipelines["pca"].named_steps["pca"].explained_variance_ratio_ * 100
    return results


def create_actual_vs_predicted_chart(actual, predicted, model_name):
    low, high = min(actual.min(), predicted.min()), max(actual.max(), predicted.max())
    return chart_style(go.Figure([
        go.Scatter(x=actual, y=predicted, mode="markers", name=model_name, marker={"color": TEAL, "opacity": 0.55}),
        go.Scatter(x=[low, high], y=[low, high], mode="lines", name="Ideal fit", line={"color": "#986738", "dash": "dash"}),
    ]).update_layout(xaxis_title="Actual AQI", yaxis_title="Predicted AQI"))


def create_pca_variance_chart(variances):
    labels = [f"PC {index}" for index in range(1, len(variances) + 1)]
    return chart_style(go.Figure([
        go.Bar(x=labels, y=variances, name="Per component", marker_color=TEAL),
        go.Scatter(x=labels, y=np.cumsum(variances), mode="lines+markers", name="Cumulative", line={"color": "#986738"}),
    ]).update_layout(yaxis_title="Explained variance (%)"))


def create_mini_gauge(aqi, category, color):
    return chart_style(go.Figure(go.Indicator(
        mode="gauge+number",
        value=aqi,
        number={"valueformat": ".1f"},
        gauge={
            "axis": {"range": [0, 500]},
            "bar": {"color": color, "thickness": 0.35},
            "steps": [
                {"range": [low, high], "color": tint}
                for low, high, tint in zip(
                    (0, 50, 100, 200, 300, 400), (50, 100, 200, 300, 400, 500),
                    ("#d4f1e5", "#e4edcb", "#fbefc8", "#fbe0c8", "#f6d9dd", "#efd9e7"),
                )
            ],
        },
        title={"text": category},
    )), height=280)


# Approximate city centers used when exact coordinates are unavailable.
CITY_COORDINATES = {
    "new delhi": (28.6139, 77.2090),
    "delhi": (28.6139, 77.2090),
    "mumbai": (19.0760, 72.8777),
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "kolkata": (22.5726, 88.3639),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
    "ahmedabad": (23.0225, 72.5714),
    "jaipur": (26.9124, 75.7873),
    "lucknow": (26.8467, 80.9462),
    "kanpur": (26.4499, 80.3319),
    "nagpur": (21.1458, 79.0882),
    "indore": (22.7196, 75.8577),
    "thane": (19.2183, 72.9781),
    "bhopal": (23.2599, 77.4126),
    "visakhapatnam": (17.6868, 83.2185),
    "patna": (25.5941, 85.1376),
    "vadodara": (22.3072, 73.1812),
    "ghaziabad": (28.6692, 77.4538),
    "ludhiana": (30.9010, 75.8573),
    "agra": (27.1767, 78.0081),
    "nashik": (19.9975, 73.7898),
    "faridabad": (28.4089, 77.3178),
    "meerut": (28.9845, 77.7064),
    "rajkot": (22.3039, 70.8022),
    "varanasi": (25.3176, 82.9739),
    "srinagar": (34.0837, 74.7973),
    "amritsar": (31.6340, 74.8723),
    "chandigarh": (30.7333, 76.7794),
    "coimbatore": (11.0168, 76.9558),
    "kochi": (9.9312, 76.2673),
    "guwahati": (26.1445, 91.7362),
    "bhubaneswar": (20.2961, 85.8245),
    "ranchi": (23.3441, 85.3096),
    "howrah": (22.5958, 88.2636),
    "noida": (28.5355, 77.3910),
    "gurugram": (28.4595, 77.0266),
    "gurgaon": (28.4595, 77.0266)
}


def extract_location_dataframe(df):
    """Aggregate AQI and pollutants using valid station points or city centers."""
    locations = df.get("location", pd.Series(pd.NA, index=df.index, dtype="string"))
    cities = df.get("city", locations)
    lat = df.get("latitude", pd.Series(np.nan, index=df.index))
    lon = df.get("longitude", pd.Series(np.nan, index=df.index))
    exact = lat.between(-90, 90) & lon.between(-180, 180)
    centers = cities.fillna(locations).astype("string").str.lower().map(CITY_COORDINATES)
    fallback_lat = centers.map(lambda point: point[0] if isinstance(point, tuple) else np.nan)
    fallback_lon = centers.map(lambda point: point[1] if isinstance(point, tuple) else np.nan)
    coordinates = lat.round(3).astype(str) + ", " + lon.round(3).astype(str)
    work = df.assign(
        latitude=lat.where(exact, fallback_lat).round(4),
        longitude=lon.where(exact, fallback_lon).round(4),
        location=locations.fillna(cities).fillna(coordinates),
        city=cities.fillna("Unknown city"),
        position=np.where(exact, "Station coordinates", "Approximate city center"),
    ).dropna(subset=["latitude", "longitude"])
    if work.empty:
        return None, "No valid station coordinates."
    summary = work.groupby(["location", "city", "latitude", "longitude", "position"], as_index=False).agg(
        aqi=("aqi", "mean"), record_count=("aqi", "size"),
        **{key: (key, "mean") for key in POLLUTANT_LABELS if key in work},
    )
    summary["aqi_category"] = summary["aqi"].map(lambda value: get_aqi_category_info(value)[0])
    return summary, None


def create_geospatial_map(summary, metric="aqi"):
    metric = metric if metric in summary else "aqi"
    points = summary.dropna(subset=[metric])
    if points.empty:
        return create_empty_figure("No values for this metric in the selected city", height=420)

    label = POLLUTANT_LABELS.get(metric, "AQI")
    unit = " mg/m³" if metric == "co" else (" µg/m³" if metric != "aqi" else "")
    low, high = points[metric].min(), points[metric].max()
    sizes = 12 + 15 * ((points[metric] - low) / (high - low)) if high > low else 18
    figure = go.Figure(go.Scattergeo(
        lat=points["latitude"], lon=points["longitude"], mode="markers",
        text=[
            f"{escape(str(row.location))} · {escape(str(row.city))}<br>{row.position}"
            for row in points.itertuples()
        ],
        customdata=points[[metric, "aqi_category", "record_count"]].to_numpy(),
        hovertemplate=f"%{{text}}<br>Average {label}: %{{customdata[0]:.2f}}{unit}<br>AQI category: %{{customdata[1]}}<br>Observations: %{{customdata[2]}}<extra></extra>",
        marker={"size": sizes, "color": points["aqi_category"].map(AQI_COLORS), "line": {"width": 1.5, "color": "white"}},
    ))
    figure.update_geos(
        fitbounds="locations", showland=True, landcolor="#edf1e8", showcountries=True,
        countrycolor="#adbcb5", showocean=True, oceancolor="#edf7f8", bgcolor="#edf7f8",
        projection_type="natural earth",
    )
    return chart_style(figure, height=480).update_layout(margin={"l": 0, "r": 0, "t": 8, "b": 0})


def create_location_kpis(summary):
    from app.dashboard.components.layout import create_metric_card, create_metric_grid

    highest = summary.loc[summary["aqi"].idxmax()]
    lowest = summary.loc[summary["aqi"].idxmin()]
    return create_metric_grid([
        create_metric_card("Mapped locations", f"{len(summary):,}", "green"),
        create_metric_card("Highest average AQI", f"{highest['aqi']:.1f}", "amber", trend=highest["location"]),
        create_metric_card("Lowest average AQI", f"{lowest['aqi']:.1f}", "blue", trend=lowest["location"]),
        create_metric_card("Mapped observations", f"{summary['record_count'].sum():,}", "purple"),
    ])


def create_location_ranking_table(summary):
    locations = summary.sort_values("aqi", ascending=False)
    rows = [
        html.Tr([
            html.Th(row.location, scope="row"), html.Td(row.city),
            html.Td(f"{row.aqi:.1f}"), html.Td(row.aqi_category),
            html.Td(f"{row.record_count:,}"), html.Td(row.position),
        ])
        for row in locations.head(100).itertuples()
    ]
    table = html.Table([
        html.Thead(html.Tr([
            html.Th(label, scope="col") for label in ("Location", "City", "Average AQI", "Category", "Observations", "Position")
        ])),
        html.Tbody(rows),
    ], className="quality-table")
    return html.Div([
        html.P(f"Showing the 100 highest averages of {len(locations):,} locations.", className="panel-copy") if len(locations) > 100 else None,
        html.Div(table, className="quality-table-wrap", tabIndex=0, **{"aria-label": "Location rankings table"}),
    ])
