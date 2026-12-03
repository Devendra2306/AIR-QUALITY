# Air Quality Analytics

A Dash workspace for exploring air-quality observations, mapping locations, comparing machine learning models, and experimenting with AQI estimates. The repository also includes the OpenAQ ingestion pipeline and DuckDB schema.

## Run the dashboard

Install dependencies and start the dashboard from the repository root.

```shell
python -m pip install -r requirements.txt
python wsgi.py
```

Open http://localhost:8050. On Windows, `run.bat` can launch the dashboard using the project's virtual environment. The dashboard opens with the bundled synthetic dataset and needs no API key or database. The launcher's notebook option requires Jupyter.

## Explore the workspace

- **Overview** shows average AQI, the observation period, daily trends, and a city comparison.
- **Live air quality** shows current CAMS model estimates, an hourly history and forecast, comparisons between cities, and CSV export.
- **Station map** shows locations in the active dataset, with city and metric filters.
- **Model lab** compares Linear Regression, PCA + Linear Regression, and Random Forest on a held-out test split. Upload a CSV or ZIP to use your own data, or choose **Use sample dataset** to reset the workspace.
- **AQI simulator** estimates AQI for the values you enter using the active PCA model.
- **Resources** provides the sample dataset and analysis notebook.

## Upload format

CSV and ZIP uploads support up to 2 MB, 10,000 rows, and 64 columns. The CSV inside a ZIP also needs to be 2 MB or smaller. Start from the sample CSV to see the expected column names and units.

- Required fields include `aqi` with at least 10 usable values from 0 to 500 and at least one varying numeric field from `pm25`, `pm10`, `no2`, `so2`, `co`, `o3`, `temperature`, `humidity`, or `wind_speed`.
- Optional fields include `timestamp` or `date` for trends, `city` for comparisons, and `location`, `latitude`, and `longitude` for mapping. The map can use approximate centers for recognized Indian cities.
- The active dataset is scoped to the browser tab and resets when that page reloads.

## Live data sources

- **[Open-Meteo Air Quality API](https://open-meteo.com/en/docs/air-quality-api)** serves CAMS model estimates for seven Indian cities. The dashboard uses the US AQI scale for this feed, shows all times in IST, and separates historical estimates from forecast hours. The public endpoint is available for [non-commercial use](https://open-meteo.com/en/terms).
- **[OpenAQ](https://docs.openaq.org/resources/latest)** supplies observed pollutant concentrations when `OPENAQ_API_KEY` is set in the server environment or local `.env`. The dashboard selects the most recently reporting eligible station returned within 25 km and displays measurement timestamps and source attribution.
- The dashboard checks both feeds every 10 minutes while the live page is open, shares a short-lived server cache across sessions, and labels cached results during temporary feed outages.

## Deployment

The existing [Render blueprint](render.yaml) and [Procfile](Procfile) run the dashboard with Gunicorn using `wsgi:server`.

See the [project structure guide](docs/PROJECT_STRUCTURE_GUIDE.md) for the ingestion and database components.
