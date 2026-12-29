"""Fetch yesterday's weather summary from Open-Meteo, log it and update README.md."""

import csv
import io
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

# Change these three values to track a different place.
CITY = os.getenv("CITY", "Ratchaburi, Thailand")
LATITUDE = float(os.getenv("LATITUDE", "13.52"))
LONGITUDE = float(os.getenv("LONGITUDE", "99.81"))

API_URL = "https://api.open-meteo.com/v1/forecast"
ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "data" / "history.csv"
README_PATH = ROOT / "README.md"
START, END = "<!-- START_DATA -->", "<!-- END_DATA -->"
ROWS_IN_README = 7

# CSV column -> (API field, lowest plausible value, highest plausible value)
METRICS = {
    "temp_max_c": ("temperature_2m_max", -90, 60),
    "temp_min_c": ("temperature_2m_min", -90, 60),
    "precipitation_mm": ("precipitation_sum", 0, 2000),
}
FIELDS = ["date", "city", *METRICS, "fetched_at_utc"]


def fetch_weather(attempts=3):
    """Return yesterday's validated row. Raises if the API stays unavailable."""
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "daily": ",".join(field for field, _, _ in METRICS.values()),
        "past_days": 1,
        "forecast_days": 1,
        "timezone": "auto",
    }
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(API_URL, params=params, timeout=20)
            response.raise_for_status()
            return parse(response.json())
        except (requests.RequestException, ValueError) as error:
            print(f"Attempt {attempt}/{attempts} failed: {error}", file=sys.stderr)
            if attempt == attempts:
                raise
            time.sleep(5 * attempt)


def parse(payload):
    """Pick yesterday (local time) and check its values before trusting them."""
    try:
        now = datetime.now(timezone.utc)
        offset = timedelta(seconds=payload["utc_offset_seconds"])
        yesterday = (now + offset - timedelta(days=1)).date().isoformat()
        daily = payload["daily"]
        index = daily["time"].index(yesterday)
        row = {"date": yesterday, "city": CITY}
        for column, (field, low, high) in METRICS.items():
            value = daily[field][index]
            if not isinstance(value, (int, float)) or not low <= value <= high:
                raise ValueError(f"bad value for {field}: {value!r}")
            row[column] = value
        row["fetched_at_utc"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError(f"unexpected API response: {error!r}") from error
    return row


def upsert(rows, new):
    """Keep one row per date and city, replacing any earlier one."""
    key = (new["date"], new["city"])
    kept = [row for row in rows if (row["date"], row["city"]) != key]
    return sorted(kept + [new], key=lambda row: (row["date"], row["city"]))


def read_history():
    if not CSV_PATH.exists() or CSV_PATH.stat().st_size == 0:
        return []
    with CSV_PATH.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            raise ValueError(f"{CSV_PATH} has an unexpected header; not overwriting it")
        return list(reader)


def build_csv(rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def build_readme(text, rows):
    """Replace only what sits between the two markers."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("README.md needs exactly one START_DATA and END_DATA pair, in order")

    recent = [row for row in rows if row["city"] == CITY][-ROWS_IN_README:]
    lines = [
        f"**{CITY}**, last updated {recent[-1]['fetched_at_utc']}",
        "",
        "| Date | High (°C) | Low (°C) | Rain (mm) |",
        "|---|---|---|---|",
    ]
    for row in reversed(recent):
        cells = [row["date"], *(row[column] for column in METRICS)]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")

    before = text.split(START)[0]
    after = text.split(END)[1]
    return f"{before}{START}\n" + "\n".join(lines) + f"\n{END}{after}"


def atomic_write(path, content):
    """Write to a temp file first so a crash can't leave a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(temp, path)


def main():
    try:
        row = fetch_weather()
        rows = upsert(read_history(), row)
        # Build both files in memory first: if either fails, neither changes.
        new_csv = build_csv(rows)
        new_readme = build_readme(README_PATH.read_text(encoding="utf-8"), rows)
        atomic_write(CSV_PATH, new_csv)
        atomic_write(README_PATH, new_readme)
    except (requests.RequestException, ValueError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"Saved: {row}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
