"""Draw daily high and low temperatures for the current city into data/chart.png."""

from datetime import date

import matplotlib

matplotlib.use("Agg")  # draw to a file; no screen needed

import matplotlib.dates as mdates
import matplotlib.pyplot as plt

from fetch_data import CITY, ROOT, read_history

CHART_PATH = ROOT / "data" / "chart.png"
DAYS = 30


def main():
    rows = [row for row in read_history() if row["city"] == CITY][-DAYS:]
    if not rows:
        raise SystemExit(f"No history for {CITY} yet. Run fetch_data.py first.")

    dates = [date.fromisoformat(row["date"]) for row in rows]
    figure, axes = plt.subplots(figsize=(9, 4))
    for column, label, color in (("temp_max_c", "High", "tab:red"), ("temp_min_c", "Low", "tab:blue")):
        axes.plot(dates, [float(row[column]) for row in rows], marker="o", label=label, color=color)

    axes.set_title(f"Daily temperature, {CITY}")
    axes.set_ylabel("°C")
    axes.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=1, maxticks=8))
    axes.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    axes.grid(alpha=0.3)
    axes.legend()
    figure.tight_layout()
    figure.savefig(CHART_PATH, dpi=120)
    plt.close(figure)
    print(f"Saved {CHART_PATH}")


if __name__ == "__main__":
    main()
