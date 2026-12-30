"""Log yesterday's PM2.5 (average and peak) and show it in README.md."""

import csv
import io
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from fetch_data import CITY, LATITUDE, LONGITUDE, ROOT, atomic_write, upsert

API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
CSV_PATH = ROOT / "data" / "air_quality.csv"
README_PATH = ROOT / "README.md"
START, END = "<!-- START_AIR -->", "<!-- END_AIR -->"
FIELDS = ["date", "city", "pm25_avg", "pm25_max", "fetched_at_utc"]


def fetch_air(attempts=3):
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "hourly": "pm2_5",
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
    try:
        now = datetime.now(timezone.utc)
        local = now + timedelta(seconds=payload["utc_offset_seconds"])
        yesterday = (local - timedelta(days=1)).date().isoformat()
        hourly = payload["hourly"]
        values = [
            value
            for stamp, value in zip(hourly["time"], hourly["pm2_5"])
            if stamp.startswith(yesterday) and value is not None
        ]
        if len(values) < 18 or not all(0 <= value <= 2000 for value in values):
            raise ValueError(f"incomplete or implausible PM2.5 data for {yesterday}")
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError(f"unexpected API response: {error!r}") from error
    return {
        "date": yesterday,
        "city": CITY,
        "pm25_avg": round(sum(values) / len(values), 1),
        "pm25_max": round(max(values), 1),
        "fetched_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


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
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("README.md needs exactly one START_AIR and END_AIR pair, in order")
    lines = [
        f"**PM2.5 in {CITY}** (µg/m³)",
        "",
        "| Date | Average | Peak hour |",
        "|---|---|---|",
    ]
    recent = [row for row in rows if row["city"] == CITY][-7:]
    lines += [f"| {r['date']} | {r['pm25_avg']} | {r['pm25_max']} |" for r in reversed(recent)]
    return f"{text.split(START)[0]}{START}\n" + "\n".join(lines) + f"\n{END}{text.split(END)[1]}"


def main():
    try:
        rows = upsert(read_history(), fetch_air())
        new_csv = build_csv(rows)
        new_readme = build_readme(README_PATH.read_text(encoding="utf-8"), rows)
        atomic_write(CSV_PATH, new_csv)
        atomic_write(README_PATH, new_readme)
    except (requests.RequestException, ValueError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Air quality saved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
