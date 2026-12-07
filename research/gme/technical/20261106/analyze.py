"""Descriptive GME trend-line geometry, not a fitted forecasting strategy.

Run from the repository root with backend/.venv/bin/python and this path.
Uses the separate snapshot produced by refresh.py. Never changes older studies.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

DEST = Path(__file__).resolve().parent
ROOT = DEST.parents[3]
sys.path.insert(0, str(ROOT / "backend"))
from app.research.gme.data import validate_bars
from app.research.gme.features import wilder_rsi

ORIGIN = pd.Timestamp("2020-01-01")
ASOF = pd.Timestamp("2026-11-05")
NEXT = pd.Timestamp("2026-11-06")
RED, GREEN, BLUE = "#bb443e", "#237b63", "#315eab"


def xdate(dates):
    return (pd.to_datetime(dates) - ORIGIN) / pd.Timedelta(days=1)


@dataclass(frozen=True)
class Line:
    dates: tuple[str, str]
    prices: tuple[float, float]
    log: bool = False

    @property
    def slope(self) -> float:
        y = np.log(self.prices) if self.log else self.prices
        return float((y[1] - y[0]) / (xdate(self.dates[1]) - xdate(self.dates[0])))

    @property
    def intercept(self) -> float:
        y = np.log(self.prices[0]) if self.log else self.prices[0]
        return float(y - self.slope * xdate(self.dates[0]))

    def value(self, dates):
        y = self.slope * xdate(dates) + self.intercept
        return np.exp(y) if self.log else y

    def record(self) -> dict:
        return {"dates": self.dates, "prices": self.prices, "log_price": self.log,
                "slope_per_calendar_day": self.slope, "intercept_at_2020_01_01": self.intercept,
                "level_nov5": float(self.value(ASOF)), "level_nov6": float(self.value(NEXT))}


def intersect(upper: Line, lower: Line) -> tuple[pd.Timestamp, float]:
    if upper.log != lower.log or np.isclose(upper.slope, lower.slope):
        raise ValueError("Lines must share scale and have distinct slopes")
    x = (lower.intercept - upper.intercept) / (upper.slope - lower.slope)
    date = ORIGIN + pd.Timedelta(days=x)
    value = float(upper.value(date))
    assert np.isclose(value, lower.value(date), rtol=1e-10, atol=1e-8)
    return date, value


def make_line(bars, dates, column, log=False):
    line = Line(tuple(dates), tuple(float(bars.loc[d, column]) for d in dates), log)
    assert np.allclose(line.value(pd.to_datetime(dates)), line.prices)
    return line


def violations(bars, line, side, after_second=False):
    start = line.dates[1] if after_second else line.dates[0]
    z = bars.loc[start:]
    levels = line.value(z.index)
    breach = z.high.to_numpy() > levels + 0.05 if side == "upper" else z.low.to_numpy() < levels - 0.05
    return z.index[breach].strftime("%Y-%m-%d").tolist()


def quote_snapshot(manifest):
    source = next(s for s in manifest["sources"] if s["name"] == "GME_quote_page")
    page = (DEST / source["path"]).read_text()
    selected = None
    for script in re.findall(r"<script[^>]*>(.*?)</script>", page, flags=re.S):
        if "overnightMarketPrice" not in script:
            continue
        try:
            obj = json.loads(script)
            body = json.loads(obj.get("body", "{}"))
        except (ValueError, TypeError, AttributeError):
            continue
        for quote in body.get("quoteResponse", {}).get("result", []):
            if quote.get("symbol") == "GME":
                selected = quote
    if selected is None:
        raise ValueError("No symbol-verified GME quote in saved Yahoo response")
    def raw(key):
        value = selected[key]
        return value["raw"] if isinstance(value, dict) else value
    result = {"symbol": "GME", "source": source["url"], "retrieved_at_utc": source["retrieved_at_utc"],
              "quote_source_name": selected.get("quoteSourceName"), "market_state": selected.get("marketState")}
    for label, prefix in [("regular", "regular"), ("after_hours", "post"), ("overnight", "overnight")]:
        result[label] = {"price": raw(prefix + "MarketPrice"),
                         "time_eastern": pd.Timestamp(raw(prefix + "MarketTime"), unit="s", tz="UTC").tz_convert("America/New_York").isoformat()}
    return result


def candles(ax, bars, width=.65):
    for date, row in bars.iterrows():
        t = mdates.date2num(date)
        color = GREEN if row.close >= row.open else RED
        ax.vlines(t, row.low, row.high, color=color, linewidth=.9, alpha=.85)
        ax.add_patch(Rectangle((t - width/2, min(row.open, row.close)), width,
                               max(abs(row.close - row.open), .015), facecolor=color, edgecolor=color, linewidth=.6))
    ax.xaxis_date()


def draw_line(ax, line, end, color, label, linestyle="-", start=None):
    dates = pd.date_range(start or line.dates[0], end).union(pd.DatetimeIndex([end]))
    values = line.value(dates)
    good = values > 0
    ax.plot(dates[good], values[good], color=color, linewidth=1.7, linestyle=linestyle, label=label)
    ax.scatter(pd.to_datetime(line.dates), line.prices, s=42, color=color, zorder=6)


def style(ax, title):
    ax.set_title(title, loc="left", fontsize=12, pad=12)
    ax.set_ylabel("GME price ($)")
    ax.grid(alpha=.17)
    ax.spines[["top", "right"]].set_visible(False)


def main():
    b = pd.read_csv(DEST / "GME.csv", index_col="date", parse_dates=True)
    spy = pd.read_csv(DEST / "SPY.csv", index_col="date", parse_dates=True)
    validate_bars(b, name="refreshed GME")
    validate_bars(spy, name="refreshed SPY")
    assert b.index[-1] == spy.index[-1] == ASOF
    manifest = json.loads((DEST / "manifest.json").read_text())
    for source in manifest["sources"]:
        if "path" in source:
            assert hashlib.sha256((DEST / source["path"]).read_bytes()).hexdigest() == source["sha256"]
    quote = quote_snapshot(manifest)
    (DEST / "quote.json").write_text(json.dumps(quote, indent=2) + "\n")

    macro_u = ("2021-01-28", "2024-05-14")
    macro_l = ("2024-04-16", "2026-08-20")
    recent_l = ("2026-09-25", "2026-10-30")
    specifications = {
        "six_year_linear": (macro_u, macro_l, False),
        "six_year_log": (macro_u, macro_l, True),
        "recent_linear": (("2026-10-15", "2026-11-05"), recent_l, False),
        "recent_log": (("2026-10-15", "2026-11-05"), recent_l, True),
        "recent_prior_day_anchor_linear": (("2026-10-15", "2026-11-04"), recent_l, False),
        "recent_prior_day_anchor_log": (("2026-10-15", "2026-11-04"), recent_l, True),
        "rejected_rising_support": (("2026-10-15", "2026-11-05"), ("2026-08-20", "2026-10-30"), False),
        "alternative_2025_2026_peaks": (("2025-05-28", "2026-10-15"), macro_l, False),
    }
    geometry, lines = {}, {}
    for name, (up_dates, low_dates, log) in specifications.items():
        upper, lower = make_line(b, up_dates, "high", log), make_line(b, low_dates, "low", log)
        apex, price = intersect(upper, lower)
        lines[name] = (upper, lower)
        geometry[name] = {"upper": upper.record(), "lower": lower.record(),
                          "apex_calendar": apex.isoformat(), "apex_price": price,
                          "upper_high_breach_dates_after_second_anchor_gt_005": violations(b, upper, "upper", True),
                          "lower_low_breach_dates_after_first_anchor_gt_005": violations(b, lower, "lower")}
    macro = lines["six_year_linear"][0]
    z = b.loc[macro.dates[1]:]
    crossings = z.index[z.close.to_numpy() > macro.value(z.index)]
    geometry["six_year_linear"]["first_close_above_after_second_anchor"] = crossings[0].date().isoformat()
    # A session-count sensitivity can be mapped exactly through November 25;
    # this short forward interval has no NYSE full-day holiday. No long-horizon
    # future exchange calendar is fabricated.
    future = pd.bdate_range("2026-11-06", "2026-11-25")
    dates = b.index.append(future)
    session_sensitivity = []
    for name in ["recent_linear", "recent_log", "recent_prior_day_anchor_linear", "recent_prior_day_anchor_log"]:
        upper, lower = lines[name]
        def session_coeff(line):
            xs = np.array([dates.get_loc(pd.Timestamp(d)) for d in line.dates])
            ys = np.log(line.prices) if line.log else np.array(line.prices)
            m = (ys[1]-ys[0])/(xs[1]-xs[0])
            return m, ys[0]-m*xs[0]
        mu, bu = session_coeff(upper)
        ml, bl = session_coeff(lower)
        xi = (bl-bu)/(mu-ml)
        left = int(np.floor(xi))
        assert 0 <= left < len(dates)-1
        date = dates[left] + (dates[left+1]-dates[left])*(xi-left)
        value = mu*xi+bu
        session_sensitivity.append({"specification": name, "apex_session_index": xi,
                                    "apex_interpolated_calendar": date.isoformat(),
                                    "apex_price": float(np.exp(value) if upper.log else value)})

    stats = {}
    for name, frame in [("GME", b), ("SPY", spy)]:
        stats[name] = {"close": float(frame.close.iloc[-1]), "change_pct": float(frame.close.pct_change(fill_method=None).iloc[-1]*100),
                       "rsi_wilder_14": float(wilder_rsi(frame.close).iloc[-1]),
                       "volume": int(frame.volume.iloc[-1]), "volume_over_previous_20_mean": float(frame.volume.iloc[-1]/frame.volume.iloc[-21:-1].mean())}
    findings = {"as_of_completed_session": str(ASOF.date()), "quote": quote, "geometry": geometry,
                "recent_session_axis_sensitivity": session_sensitivity, "indicators": stats,
                "method": "Chosen daily wick anchors; exact two-point lines; calendar-day x axis unless explicitly labeled session axis; linear price primary, log price sensitivity. Descriptive retrospective selection, no forecast probability or validated target.",
                "confirmation": "November 4/5 equal highs are provisional right-edge anchors with no subsequent bars to confirm a swing high.",
                "price_basis": "Split-adjusted, distribution-unadjusted OHLC. Long-term lines span the 2025 warrant distribution, so they describe stock-price geometry, not total shareholder return.",
                "checks": {"source_hashes": True, "bar_validation": True, "anchor_reconstruction": True, "intersection_equality": True}}
    (DEST / "analysis.json").write_text(json.dumps(findings, indent=2) + "\n")
    pd.DataFrame([{"name": n, "resistance_nov5": g["upper"]["level_nov5"], "resistance_nov6": g["upper"]["level_nov6"],
                   "support_nov5": g["lower"]["level_nov5"], "apex": g["apex_calendar"], "apex_price": g["apex_price"]}
                  for n, g in geometry.items()]).to_csv(DEST / "geometry.csv", index=False)

    plt.rcParams.update({"font.size": 10, "axes.titlesize": 12, "figure.facecolor": "white", "text.parse_math": False})
    figures = []
    fig, axes = plt.subplots(2, 1, figsize=(14, 11), gridspec_kw={"height_ratios": [1, 1.1]})
    ax = axes[0]
    weekly = b.loc["2020-11-05":].resample("W-FRI").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    # Label the partial current week at the actual final observation.
    weekly.index = pd.DatetimeIndex([min(d, ASOF) for d in weekly.index])
    candles(ax, weekly, width=4)
    upper, lower = lines["six_year_linear"]
    apex, price = intersect(upper, lower)
    draw_line(ax, upper, apex, RED, "Highs: Jan 28, 2021 $120.75; May 14, 2024 $64.83")
    draw_line(ax, lower, apex, GREEN, "Lows: Apr 16, 2024 $9.95; Aug 20, 2026 $17.79")
    ax.scatter([apex], [price], color=BLUE, marker="x", s=80, zorder=8)
    ax.annotate(f"Geometric apex\nJan 20, 2027, ${price:.2f}", (apex, price), xytext=(-145, 55), textcoords="offset points", arrowprops={"arrowstyle": "->", "color": BLUE}, color=BLUE)
    ax.scatter([ASOF], [b.close.iloc[-1]], color="black", s=30, zorder=9)
    ax.annotate("Nov 5 close $24.17\nAbove old line at $22.73", (ASOF, b.close.iloc[-1]), xytext=(-150, 95), textcoords="offset points", arrowprops={"arrowstyle": "->"})
    ax.set_xlim(pd.Timestamp("2020-11-01"), pd.Timestamp("2027-06-01"))
    ax.set_ylim(0, 130)
    ax.legend(loc="upper right", fontsize=9)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    style(ax, "Six-year linear-price construction: upper boundary already crossed in September")

    ax = axes[1]
    candles(ax, b.loc["2026-09-14":])
    upper, lower = lines["recent_linear"]
    apex, price = intersect(upper, lower)
    draw_line(ax, upper, apex, RED, "Upper: Oct 15 $28.30 to Nov 5 $25.40")
    draw_line(ax, lower, apex, GREEN, "Lower: Sep 25 $23.06 to Oct 30 $23.07")
    ax.axhspan(25.25, 25.40, color=RED, alpha=.10, label="Near-term resistance zone")
    ax.axhline(25.40, color=RED, alpha=.5, linewidth=.8, linestyle=":")
    ax.scatter([ASOF], [24.17], color="black", s=32, zorder=8)
    ax.annotate("Regular close $24.17", (ASOF, 24.17), xytext=(8, 9), textcoords="offset points")
    ax.scatter([NEXT], [quote["overnight"]["price"]], marker="D", color=BLUE, s=33, zorder=8)
    ax.annotate("Overnight $24.04\nNov 6, 00:35 EST", (NEXT, 24.04), xytext=(10, -30), textcoords="offset points", color=BLUE)
    ax.scatter([apex], [price], marker="x", s=80, color=BLUE, zorder=8)
    ax.annotate("Tentative apex\nNov 21/22, ~$23.08", (apex, price), xytext=(-95, -45), textcoords="offset points", arrowprops={"arrowstyle": "->", "color": BLUE}, color=BLUE)
    ax.text(.02, .04, "Latest high is provisional. Corner date does not predict a breakout.", transform=ax.transAxes, fontsize=9, color="#555555")
    ax.set_xlim(pd.Timestamp("2026-09-13"), pd.Timestamp("2026-11-30"))
    ax.set_ylim(21.3, 29.3)
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.legend(loc="upper left", fontsize=9)
    style(ax, "Recent descending-triangle candidate: price remains below $25.25 to $25.40 resistance")
    fig.suptitle("GME trend-line geometry | refreshed November 6, 2026", fontsize=16, y=.993)
    fig.text(.02, .012, "Source: archived Yahoo daily OHLC and BOATS overnight quote. Calendar-day horizontal axis; split-adjusted prices, distributions excluded.\nWeekly candles above, daily candles below. Lines use exact daily wick prices. Two-anchor drawings are descriptive, not validated forecasts.", fontsize=9, color="#555555")
    fig.tight_layout(rect=(0, .05, 1, .975), h_pad=3)
    fig.savefig(DEST / "gme_triangles.png", dpi=160)
    figures.append(fig)

    fig, ax = plt.subplots(figsize=(14, 7))
    candles(ax, weekly, width=4)
    upper, lower = lines["six_year_log"]
    apex, price = intersect(upper, lower)
    draw_line(ax, upper, apex, RED, "Same 2021 / 2024 highs, straight line in log price")
    draw_line(ax, lower, apex, GREEN, "Same 2024 / 2026 lows, straight line in log price")
    ax.set_yscale("log")
    ax.set_yticks([5, 10, 20, 30, 40, 60, 80, 120], labels=["5", "10", "20", "30", "40", "60", "80", "120"])
    ax.scatter([ASOF], [24.17], color="black", zorder=8)
    ax.annotate("Nov 5 close $24.17\nLog upper line $40.59", (ASOF, 24.17), xytext=(-150, -50), textcoords="offset points", arrowprops={"arrowstyle": "->"})
    ax.scatter([apex], [price], marker="x", s=80, color=BLUE)
    ax.annotate(f"Same-anchor log apex\nAug 11, 2028, ${price:.2f}", (apex, price), xytext=(-165, 55), textcoords="offset points", arrowprops={"arrowstyle": "->", "color": BLUE}, color=BLUE)
    ax.set_xlim(pd.Timestamp("2020-11-01"), pd.Timestamp("2029-01-01"))
    ax.set_ylim(4, 140)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper right")
    style(ax, "Scale sensitivity: same anchors, different resistance and intersection")
    fig.text(.02, .015, "A straight log-price line represents a constant percentage rate; a straight arithmetic-price line represents a constant dollar rate.\nNeither geometry supplies a breakout date. The six-year line has only two selected high anchors and spans a warrant distribution.", fontsize=9)
    fig.tight_layout(rect=(0, .075, 1, 1))
    fig.savefig(DEST / "gme_log_sensitivity.png", dpi=160)
    figures.append(fig)

    fig, axes = plt.subplots(2, 1, figsize=(14, 8), sharex=True)
    recent = b.loc["2026-08-01":]
    colors = np.where(recent.close >= recent.open, GREEN, RED)
    axes[0].bar(recent.index, recent.volume/1e6, color=colors, width=.8, alpha=.75)
    axes[0].plot(recent.index, b.volume.shift(1).rolling(20).mean().loc[recent.index]/1e6, color=BLUE, label="Prior 20-session mean, current day excluded")
    axes[0].set_ylabel("GME volume (millions)")
    axes[0].set_title(f"Nov 5 GME relative volume {stats['GME']['volume_over_previous_20_mean']:.2f}x; SPY {stats['SPY']['volume_over_previous_20_mean']:.2f}x", loc="left")
    axes[0].legend()
    axes[1].plot(recent.index, wilder_rsi(b.close).loc[recent.index], color=BLUE, label="GME RSI(14)")
    axes[1].plot(recent.index, wilder_rsi(spy.close).loc[recent.index], color="#9c6c34", label="SPY RSI(14)")
    axes[1].axhline(50, color="grey", linestyle=":")
    axes[1].set_ylim(0, 100)
    axes[1].set_ylabel("Wilder RSI(14)")
    axes[1].set_title(f"GME RSI {stats['GME']['rsi_wilder_14']:.1f}; SPY RSI {stats['SPY']['rsi_wilder_14']:.1f}", loc="left")
    axes[1].legend()
    for ax in axes:
        ax.grid(alpha=.17)
        ax.spines[["top", "right"]].set_visible(False)
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    fig.text(.02, .01, "Observed indicators describe the completed session. They do not validate the drawn triangle or establish directional probabilities.", fontsize=9)
    fig.tight_layout(rect=(0, .045, 1, 1))
    fig.savefig(DEST / "gme_context.png", dpi=160)
    figures.append(fig)
    with PdfPages(DEST / "gme_trendlines.pdf") as pdf:
        for fig in figures:
            pdf.savefig(fig)
            plt.close(fig)
    print(json.dumps({"quote": quote, "indicators": stats, "geometry": {k: {"apex": v["apex_calendar"], "price": v["apex_price"], "resistance_nov5": v["upper"]["level_nov5"]} for k,v in geometry.items()}, "session_sensitivity": session_sensitivity}, indent=2))


if __name__ == "__main__":
    main()
