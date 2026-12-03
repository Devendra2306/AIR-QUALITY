"""Live air-quality page, forecast comparison, and CSV export."""

import csv
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
from dash import Input, Output, State, dcc, html
from dash.exceptions import PreventUpdate

from app.dashboard.components.charts import create_empty_figure
from app.dashboard.components.layout import create_metric_card, create_metric_grid, create_panel
from app.dashboard.components.mini_project_charts import chart_style
from app.dashboard.components.mini_project_layout import graph, page_intro
from app.dashboard.live_data import CITIES, METRICS, REFRESH_SECONDS, forecast_feed, station_feed


INDIA_TIMEZONE = ZoneInfo("Asia/Kolkata")
DEFAULT_CITY = "New Delhi"
DEFAULT_METRIC = "us_aqi"
CHART_COLORS = ("#087f73", "#7c51ad")


def filter_field(label, component_id, options, value):
    return html.Div([
        html.Label(label, htmlFor=component_id),
        dcc.Dropdown(
            id=component_id, options=options, value=value, clearable=False,
            className="quality-select",
        ),
    ], className="filter-field")


def live_layout():
    """Keep live readings separate from uploaded or simulated datasets."""
    city_options = [{"label": city, "value": city} for city in CITIES]
    return [
        page_intro("Live air quality", "Explore current model estimates and hourly forecasts for Indian cities."),
        dcc.Interval(id="live-air-interval", interval=REFRESH_SECONDS * 1000, disabled=True),
        dcc.Download(id="live-air-download"),
        html.Div(className="panel quality-filters live-filters", children=[
            filter_field("City", "live-air-city", city_options, DEFAULT_CITY),
            filter_field("Compare with", "live-air-compare", [
                {"label": "No comparison", "value": "NONE"}, *city_options,
            ], "NONE"),
            filter_field("Chart metric", "live-air-metric", [
                {"label": f"{label} ({unit})" if unit else label, "value": key}
                for key, (label, unit) in METRICS.items()
            ], DEFAULT_METRIC),
        ]),
        html.Div(id="live-air-status", className="live-feed-status", role="status"),
        dcc.Loading(html.Div(id="live-air-metrics"), color="#087f73", delay_show=200),
        create_panel("Hourly air quality", [
            html.Div(className="live-chart-heading", children=[
                html.P("Times are in IST. Dashed lines show forecast hours. This feed uses the US AQI scale.", className="panel-copy"),
                html.Button(
                    "Download hourly CSV", id="live-air-export", n_clicks=0, disabled=True,
                    className="quality-button secondary-button",
                ),
            ]),
            graph("live-air-chart"),
            html.Div(id="live-air-export-status", role="status", className="upload-status"),
        ]),
        create_panel("Latest station measurements", [
            dcc.Loading(html.Div(id="live-station-readings"), color="#087f73", delay_show=200),
        ]),
        html.P([
            "Forecast source and attribution: ",
            html.A("Open-Meteo", href="https://open-meteo.com/en/docs/air-quality-api"),
            " and ",
            html.A("Copernicus Atmosphere Monitoring Service (CAMS)", href="https://atmosphere.copernicus.eu/"),
            ". Values are modeled for the selected city coordinates.",
        ], className="live-attribution"),
    ]


def current_time_text(iso_time):
    return datetime.fromisoformat(iso_time).strftime("%d %b %Y, %H:%M IST")


def value_text(value):
    return "—" if value is None else f"{value:,.1f}".removesuffix(".0")


def snapshot_cards(payload, metric):
    now = datetime.fromisoformat(payload["current"]["time"])
    next_day = (now + timedelta(hours=24)).isoformat(timespec="minutes")
    previous_day = (now - timedelta(hours=24)).isoformat(timespec="minutes")
    previous_hour = (now - timedelta(hours=25)).isoformat(timespec="minutes")
    series = payload["hourly"]
    past = [
        value for time, value in zip(series["time"], series[metric])
        if previous_hour < time <= previous_day and value is not None
    ]
    upcoming = [
        (time, value) for time, value in zip(series["time"], series[metric])
        if payload["current"]["time"] < time <= next_day and value is not None
    ]
    label, unit = METRICS[metric]
    current = payload["current"][metric]
    peak_time, peak = max(upcoming, key=lambda point: point[1]) if upcoming else (None, None)
    change = f"{current - past[-1]:+,.1f}" if current is not None and past else "—"
    return create_metric_grid([
        create_metric_card(f"Current {label}", value_text(current), "green", trend=unit or "US AQI scale"),
        create_metric_card("Change since yesterday", change, "blue", trend=unit or "AQI points"),
        create_metric_card("Next 24-hour peak", value_text(peak), "amber",
                           trend=current_time_text(peak_time) if peak_time else "Forecast unavailable"),
        create_metric_card("Current PM2.5" if metric != "pm2_5" else "Current US AQI",
                           value_text(payload["current"]["pm2_5" if metric != "pm2_5" else "us_aqi"]),
                           "purple", trend="µg/m³" if metric != "pm2_5" else "US AQI scale"),
    ])


def forecast_chart(city_payloads, metric):
    label, unit = METRICS[metric]
    figure = go.Figure()
    for (city, payload), color in zip(city_payloads.items(), CHART_COLORS):
        hour = payload["current"]["time"]
        points = list(zip(payload["hourly"]["time"], payload["hourly"][metric]))
        history = [(time, value) for time, value in points if time <= hour]
        forecast = [(time, value) for time, value in points if time > hour]
        for section, line, name in (
            (history, "solid", city),
            (history[-1:] + forecast if forecast else [], "dash", f"{city} forecast"),
        ):
            if not any(value is not None for _, value in section):
                continue
            figure.add_trace(go.Scatter(
                x=[time for time, _ in section], y=[value for _, value in section], name=name,
                mode="lines", line={"color": color, "width": 2.5, "dash": line},
                hovertemplate=f"%{{x|%d %b %H:%M}}<br>%{{y:.1f}} {unit}<extra>{name}</extra>",
            ))
    if not figure.data:
        return create_empty_figure("No values for this metric in the selected cities", height=330)
    figure.update_layout(hovermode="x unified", yaxis_title=f"{label} ({unit})" if unit else label)
    figure.update_yaxes(rangemode="tozero")
    return chart_style(figure, height=350)


def get_city_payloads(city, comparison):
    results = {city: forecast_feed.get(city)}
    if comparison in CITIES and comparison != city:
        results[comparison] = forecast_feed.get(comparison)
    return results


def forecast_csv(payloads):
    target = io.StringIO()
    writer = csv.writer(target)
    writer.writerow([
        "city", "timestamp_ist", "period", "source", "us_aqi",
        *[f"{key}_ug_m3" for key in METRICS if key != "us_aqi"],
    ])
    for city, data in payloads.items():
        hourly = data["hourly"]
        for index, timestamp in enumerate(hourly["time"]):
            writer.writerow([
                city, timestamp, "forecast" if timestamp > data["current"]["time"] else "historical estimate",
                "Open-Meteo / CAMS", *[hourly[key][index] for key in METRICS],
            ])
    return target.getvalue()


def station_panel(result):
    if result.data is None:
        return html.P("The OpenAQ feed is temporarily unavailable. Please check again later.", className="inline-empty")
    station = result.data
    if not station["configured"]:
        return html.P("Station measurements are available when the dashboard operator connects OpenAQ.", className="panel-copy")
    if not station["readings"]:
        return html.P("OpenAQ returned no supported readings from nearby stations.", className="inline-empty")

    source_names = list(dict.fromkeys(name for name in (station["provider"], station["owner"]) if name))
    updated = result.fetched_at.astimezone(INDIA_TIMEZONE).strftime("%d %b %Y, %H:%M IST")
    notice = f"Showing cached station data fetched {updated}." if result.stale else "Timestamps reflect each sensor's latest reported measurement."
    table = html.Table([
        html.Thead(html.Tr([html.Th(label, scope="col") for label in ("Pollutant", "Concentration", "Measured at (IST)")])),
        html.Tbody([
            html.Tr([
                html.Th(reading["name"], scope="row"),
                html.Td(f"{value_text(reading['value'])} {reading['unit']}"),
                html.Td(reading["timestamp"].astimezone(INDIA_TIMEZONE).strftime("%d %b %Y, %H:%M")),
            ]) for reading in station["readings"]
        ]),
    ], className="quality-table")
    return html.Div([
        html.P([
            html.A(station["name"], href=f"https://explore.openaq.org/locations/{station['id']}"),
            f" · {' / '.join(source_names)} via OpenAQ" if source_names else " · OpenAQ",
        ], className="panel-copy"),
        html.P(notice, className="panel-copy"),
        html.Div(table, className="quality-table-wrap", tabIndex=0, **{"aria-label": "Latest station measurements"}),
    ])


def register_live_callbacks(app):
    @app.callback(
        Output("live-air-status", "children"),
        Output("live-air-metrics", "children"),
        Output("live-air-chart", "figure"),
        Output("live-air-export", "disabled"),
        Input("mini-project-tabs", "value"),
        Input("live-air-city", "value"),
        Input("live-air-compare", "value"),
        Input("live-air-metric", "value"),
        Input("live-air-interval", "n_intervals"),
    )
    def update_live_page(page, city, comparison, metric, _interval):
        if page != "tab-live":
            raise PreventUpdate
        city = city if city in CITIES else DEFAULT_CITY
        metric = metric if metric in METRICS else DEFAULT_METRIC
        results = get_city_payloads(city, comparison)
        available = {name: result.data for name, result in results.items() if result.data}
        notices = []
        for name, result in results.items():
            if result.data is None:
                notices.append(html.Span(f"{name}: forecast currently unavailable.", className="status-error"))
            else:
                time = current_time_text(result.data["current"]["time"])
                label = "Cached estimate" if result.stale else "Model estimate"
                notices.append(html.Span(f"{name} · {label} for {time}"))
        cards = snapshot_cards(available[city], metric) if city in available else None
        chart = forecast_chart(available, metric) if available else create_empty_figure(
            "Forecast unavailable. The dashboard will check again automatically.", height=330
        )
        return notices, cards, chart, not available

    @app.callback(
        Output("live-station-readings", "children"),
        Input("mini-project-tabs", "value"),
        Input("live-air-city", "value"),
        Input("live-air-interval", "n_intervals"),
    )
    def update_station_panel(page, city, _interval):
        if page != "tab-live":
            raise PreventUpdate
        return station_panel(station_feed.get(city if city in CITIES else DEFAULT_CITY))

    @app.callback(
        Output("live-air-download", "data"),
        Output("live-air-export-status", "children"),
        Input("live-air-export", "n_clicks"),
        State("live-air-city", "value"),
        State("live-air-compare", "value"),
        prevent_initial_call=True,
    )
    def export_forecast(_clicks, city, comparison):
        city = city if city in CITIES else DEFAULT_CITY
        available = {name: result.data for name, result in get_city_payloads(city, comparison).items() if result.data}
        if not available:
            return None, "Hourly values are unavailable for export. Please check again later."
        return {"content": forecast_csv(available), "filename": "air-quality-hourly-estimates.csv", "type": "text/csv"}, ""
