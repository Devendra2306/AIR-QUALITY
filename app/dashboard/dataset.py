"""Load the sample dataset and validate browser uploads."""

import base64
import binascii
import io
import re
import zipfile
from pathlib import Path
from functools import lru_cache

import numpy as np
import pandas as pd

from app.dashboard.components.mini_project_charts import get_aqi_category_info
from app.dashboard.components.mini_project_layout import SIM_INPUTS


MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 64

ALIASES = {
    "date": "timestamp", "datetime": "timestamp", "measurement_time": "timestamp",
    "city_name": "city", "district": "city", "state": "city",
    "station": "location", "station_name": "location", "stationid": "location",
    "monitoring_station": "location", "site": "location", "area": "location",
    "lat": "latitude", "lng": "longitude", "lon": "longitude", "long": "longitude",
    "lat_deg": "latitude", "lon_deg": "longitude", "latitudes": "latitude", "longitudes": "longitude",
    "temp": "temperature", "windspeed": "wind_speed",
}


def normalize_dataset(df):
    """Keep supported fields and require data suitable for model evaluation."""
    columns = [re.sub(r"[\s-]+", "_", str(column).strip().lower().replace(".", "")) for column in df]
    columns = [ALIASES.get(column, column) for column in columns]
    if len(set(columns)) != len(columns):
        raise ValueError("Some columns have the same name. Give each column a unique name.")
    df = df.set_axis(columns, axis=1)
    text_fields = ["city", "location"]
    numeric_fields = ["aqi", *SIM_INPUTS, "latitude", "longitude"]
    fields = ["timestamp", *text_fields, *numeric_fields]
    df = df[[field for field in fields if field in df]].copy()

    if "aqi" not in df:
        raise ValueError("Add an AQI column with numeric values between 0 and 500.")
    for field in numeric_fields:
        if field in df:
            df[field] = pd.to_numeric(df[field], errors="coerce").replace([np.inf, -np.inf], np.nan)
    df = df.loc[df["aqi"].between(0, 500)].copy()
    if len(df) < 10:
        raise ValueError("Include at least 10 rows with AQI values between 0 and 500.")

    for field, (low, _, _) in SIM_INPUTS.items():
        if field not in df:
            continue
        if low >= 0:
            df[field] = df[field].where(df[field].ge(0))
        if field == "humidity":
            df[field] = df[field].where(df[field].le(100))
        if df[field].nunique() < 2:
            df = df.drop(columns=field)
    if not any(field in df for field in SIM_INPUTS):
        raise ValueError("Include a varying numeric field such as PM2.5, PM10, CO, or temperature.")

    for field in text_fields:
        if field in df:
            df[field] = df[field].astype("string").str.strip().str.slice(0, 100).replace("", pd.NA)
    if "timestamp" in df:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce", format="mixed", utc=True)
    df["aqi_category"] = df["aqi"].map(lambda value: get_aqi_category_info(value)[0])
    return df


@lru_cache(maxsize=1)
def get_mini_project_df():
    """Use the same sample file the dashboard offers for download."""
    return normalize_dataset(pd.read_csv(Path(__file__).parent / "assets" / "sample_air_quality_dataset.csv"))


def parse_uploaded_contents(contents, filename):
    """Accept only bounded CSV inputs, including a CSV member of a ZIP."""
    extension = filename.lower().rsplit(".", 1)[-1]
    if extension not in {"csv", "zip"}:
        raise ValueError("Choose a CSV or ZIP file.")
    _, separator, encoded = contents.partition(",")
    if not separator or len(encoded) > 4 * ((MAX_FILE_BYTES + 2) // 3):
        raise ValueError("Choose a file no larger than 2 MB.")
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except binascii.Error as exc:
        raise ValueError("The file could not be read. Choose it again.") from exc
    if len(decoded) > MAX_FILE_BYTES:
        raise ValueError("Choose a file no larger than 2 MB.")

    if extension == "zip":
        try:
            with zipfile.ZipFile(io.BytesIO(decoded)) as archive:
                members = [
                    member for member in archive.infolist()
                    if member.filename.lower().endswith(".csv") and not member.filename.startswith("__MACOSX/")
                ]
                if not members:
                    raise ValueError("The ZIP needs to contain a CSV file.")
                member = next((item for item in members if any(
                    name in item.filename.lower() for name in ("city_day", "station_day", "air_quality")
                )), members[0])
                if member.file_size > MAX_FILE_BYTES:
                    raise ValueError("The CSV inside the ZIP must be 2 MB or smaller.")
                with archive.open(member) as source:
                    decoded = source.read(MAX_FILE_BYTES + 1)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise ValueError("Use a readable ZIP without password protection.") from exc

    try:
        try:
            source = decoded.decode("utf-8-sig")
        except UnicodeDecodeError:
            source = decoded.decode("latin-1")
        df = pd.read_csv(io.StringIO(source), nrows=MAX_ROWS + 1)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise ValueError("Use a comma-separated CSV with a header row.") from exc

    if len(df) > MAX_ROWS or len(df.columns) > MAX_COLUMNS:
        raise ValueError("Use at most 10,000 rows and 64 columns.")
    return normalize_dataset(df)
