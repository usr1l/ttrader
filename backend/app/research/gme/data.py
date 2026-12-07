"""Auditable free daily data for the GME research study.

The downloader stores untouched source responses before parsing. Yahoo's quote
OHLC values are used directly: they already reflect splits, whereas adjclose
also reflects distributions. No close is inferred from quote metadata.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import numpy as np
import pandas as pd


VIX_URL = "https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
DEFAULT_START = "2019-01-01"
DEFAULT_END = "2026-11-05"
CORPORATE_BOUNDARY = pd.Timestamp("2025-10-03")
OHLCV = ["open", "high", "low", "close", "volume"]


def research_root(root: Path) -> Path:
    """Accept either the repository root or its research/gme directory."""
    root = Path(root).resolve()
    return root if root.name == "gme" and root.parent.name == "research" else root / "research" / "gme"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_bars(frame: pd.DataFrame, *, name: str = "bars") -> None:
    """Reject malformed observations instead of synthesizing market data."""
    missing = set(OHLCV).difference(frame.columns)
    if missing:
        raise ValueError(f"{name}: missing columns {sorted(missing)}")
    if not isinstance(frame.index, pd.DatetimeIndex):
        raise ValueError(f"{name}: date index must be a DatetimeIndex")
    if frame.index.hasnans or frame.index.has_duplicates:
        raise ValueError(f"{name}: missing or duplicate session dates")
    if frame.index.tz is not None or not frame.index.equals(frame.index.normalize()):
        raise ValueError(f"{name}: dates must be timezone-naive normalized sessions")
    if not frame.index.is_monotonic_increasing:
        raise ValueError(f"{name}: dates must be increasing")
    values = frame[OHLCV].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError(f"{name}: nonfinite OHLCV")
    if (frame[["open", "high", "low", "close"]] <= 0).any().any():
        raise ValueError(f"{name}: nonpositive price")
    if (frame["volume"] < 0).any():
        raise ValueError(f"{name}: negative volume")
    tolerance = 1e-6
    bad = (
        (frame["low"] > frame[["open", "close"]].min(axis=1) + tolerance)
        | (frame["high"] < frame[["open", "close"]].max(axis=1) - tolerance)
        | (frame["low"] > frame["high"] + tolerance)
    )
    if bad.any():
        dates = frame.index[bad].strftime("%Y-%m-%d").tolist()
        raise ValueError(f"{name}: invalid OHLC envelope at {dates[:10]}")


def parse_yahoo(
    payload: dict[str, Any], *, ticker: str, start: str, end: str
) -> tuple[pd.DataFrame, dict[str, Any]]:
    chart = payload.get("chart", {})
    if chart.get("error") or not chart.get("result"):
        raise ValueError(f"{ticker}: Yahoo returned no chart: {chart.get('error')}")
    result = chart["result"][0]
    timestamps = result.get("timestamp", [])
    quote = result["indicators"]["quote"][0]
    if not timestamps:
        raise ValueError(f"{ticker}: empty chart")
    columns: dict[str, Any] = {}
    for column in OHLCV:
        values = quote.get(column, [])
        if len(values) != len(timestamps):
            raise ValueError(f"{ticker}: timestamp/{column} length mismatch")
        columns[column] = values
    adjusted = result["indicators"].get("adjclose", [{}])[0].get("adjclose")
    if adjusted is not None:
        if len(adjusted) != len(timestamps):
            raise ValueError(f"{ticker}: adjclose length mismatch")
        columns["adjclose"] = adjusted
    index = pd.to_datetime(timestamps, unit="s", utc=True).tz_convert("America/New_York").tz_localize(None).normalize()
    frame = pd.DataFrame(columns, index=pd.DatetimeIndex(index, name="date"))
    if frame.index.has_duplicates:
        raise ValueError(f"{ticker}: duplicate source session dates")
    frame = frame.sort_index().loc[start:end].copy()
    for column in frame:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    missing = ~np.isfinite(frame[OHLCV].to_numpy(dtype=float)).all(axis=1)
    excluded: list[dict[str, Any]] = []
    if missing.any():
        # A still-forming trailing quote can have null fields. Historical holes
        # require investigation and must not silently alter trading-session counts.
        first_missing = int(np.flatnonzero(missing)[0])
        if not missing[first_missing:].all():
            raise ValueError(f"{ticker}: missing OHLCV inside history")
        for date, row in frame.iloc[first_missing:].iterrows():
            excluded.append({"date": date.date().isoformat(), "reason": "incomplete_trailing_source_bar", "missing": [c for c in OHLCV if pd.isna(row[c])]})
        frame = frame.iloc[:first_missing].copy()
    if frame.empty:
        raise ValueError(f"{ticker}: no complete bars")
    validate_bars(frame, name=ticker)
    actions = []
    for kind, events in result.get("events", {}).items():
        for event in events.values():
            item = dict(event)
            item["kind"] = kind
            if "date" in item:
                item["session_date"] = pd.Timestamp(item["date"], unit="s", tz="UTC").tz_convert("America/New_York").date().isoformat()
            actions.append(item)
    audit = {
        "rows": len(frame), "first_date": str(frame.index.min().date()),
        "last_date": str(frame.index.max().date()), "excluded_rows": excluded,
        "zero_volume_dates": frame.index[frame.volume == 0].strftime("%Y-%m-%d").tolist(),
        "corporate_actions_from_source": actions,
        "price_basis": "Yahoo quote OHLC, split-adjusted, distribution-unadjusted; adjclose retained separately",
        "metadata_regular_market_time": result.get("meta", {}).get("regularMarketTime"),
        "metadata_regular_market_price": result.get("meta", {}).get("regularMarketPrice"),
        "metadata_not_used_to_fill_bars": True,
    }
    return frame, audit


def parse_vix(content: str, *, start: str, end: str) -> pd.DataFrame:
    frame = pd.read_csv(StringIO(content))
    frame.columns = frame.columns.str.strip().str.lower()
    if not {"date", "close"}.issubset(frame.columns):
        raise ValueError("VIX: DATE and CLOSE columns required")
    frame["date"] = pd.to_datetime(frame["date"], format="%m/%d/%Y", errors="raise")
    frame = frame.set_index("date").sort_index().loc[start:end]
    if frame.empty or frame.index.has_duplicates:
        raise ValueError("VIX: empty or duplicate date series")
    for column in frame:
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    if not np.isfinite(frame.close).all() or (frame.close <= 0).any():
        raise ValueError("VIX: invalid close")
    return frame


def refresh_data(root: Path, *, start: str = DEFAULT_START, end: str = DEFAULT_END) -> dict[str, Any]:
    destination = research_root(root) / "data"
    retrieved = datetime.now(timezone.utc)
    current_eastern = pd.Timestamp(retrieved).tz_convert("America/New_York")
    conservative_last_complete = current_eastern.normalize().tz_localize(None)
    if current_eastern.hour < 16:
        conservative_last_complete -= pd.Timedelta(days=1)
    if pd.Timestamp(end) > conservative_last_complete:
        raise ValueError("Requested end may include an unfinished regular session; choose a completed date")
    if pd.Timestamp(start) > pd.Timestamp(end):
        raise ValueError("start must not follow end")
    snapshot_id = retrieved.strftime("%Y%m%dT%H%M%S%fZ")
    raw_dir = destination / "raw" / snapshot_id
    raw_dir.mkdir(parents=True, exist_ok=False)
    manifest: dict[str, Any] = {"snapshot_id": snapshot_id, "created_at_utc": retrieved.isoformat(), "start": start, "end_inclusive": end, "sources": []}
    frames: dict[str, pd.DataFrame] = {}
    audit: dict[str, Any] = {"snapshot_id": snapshot_id, "requested_start": start, "requested_end_inclusive": end, "datasets": {}}
    start_epoch = int(pd.Timestamp(start, tz="America/New_York").timestamp())
    end_epoch = int((pd.Timestamp(end, tz="America/New_York") + pd.Timedelta(days=1)).timestamp())
    with httpx.Client(timeout=45, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 TTrader personal financial research"}) as client:
        for ticker in ("GME", "SPY", "VIX"):
            url = VIX_URL if ticker == "VIX" else f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?" + urlencode({"period1": start_epoch, "period2": end_epoch, "interval": "1d", "events": "div,splits,capitalGains"})
            response = client.get(url)
            content = response.content
            path = raw_dir / (f"{ticker}.csv" if ticker == "VIX" else f"{ticker}.json")
            path.write_bytes(content)
            source = {"ticker": ticker, "url": url, "resolved_url": str(response.url), "retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "http_status": response.status_code, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), "path": str(path.relative_to(research_root(root)))}
            manifest["sources"].append(source)
            (raw_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            response.raise_for_status()
            if ticker == "VIX":
                frame = parse_vix(response.text, start=start, end=end)
                item_audit = {"rows": len(frame), "first_date": str(frame.index.min().date()), "last_date": str(frame.index.max().date()), "source": "Cboe daily VIX history", "excluded_rows": []}
            else:
                frame, item_audit = parse_yahoo(response.json(), ticker=ticker, start=start, end=end)
            frames[ticker] = frame
            audit["datasets"][ticker] = item_audit | {"source_sha256": source["sha256"]}
    gme_dates, spy_dates = frames["GME"].index, frames["SPY"].index
    audit["gme_dates_missing_in_spy"] = gme_dates.difference(spy_dates).strftime("%Y-%m-%d").tolist()
    audit["spy_dates_missing_in_gme"] = spy_dates.difference(gme_dates).strftime("%Y-%m-%d").tolist()
    common = gme_dates.intersection(spy_dates)
    audit["vix_missing_on_common_equity_dates"] = common.difference(frames["VIX"].index).strftime("%Y-%m-%d").tolist()
    audit["corporate_boundary"] = {"date": "2025-10-03", "reason": "warrant ex-distribution / OCC option adjustment; price-only windows crossing this boundary excluded", "source": "https://infomemo.theocc.com/infomemos?number=57391"}
    audit["split_window_observations"] = split_window_audit(frames["GME"])
    audit["limits"] = ["Historical source data can include later revisions; this download is not a point-in-time vendor archive.", "Free source OHLC is used directly without filling missing values or dividend-adjusting prices.", "Date consistency is checked across GME and SPY; no exchange calendar is inferred from business weekdays.", "Yahoo volume is retained as supplied. An independent primary source confirming historical volume adjustment was not available; the split-window samples are observations, not proof of adjustment conventions."]
    processed = destination / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    for ticker, frame in frames.items():
        path = processed / f"{ticker}.csv"
        frame.to_csv(path, index_label="date", float_format="%.12g")
        audit["datasets"][ticker]["processed_sha256"] = sha256_file(path)
    (processed / "actions.json").write_text(json.dumps({ticker: audit["datasets"][ticker].get("corporate_actions_from_source", []) for ticker in ("GME", "SPY")}, indent=2) + "\n")
    (raw_dir / "audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    (destination / "audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return audit


def split_window_audit(gme: pd.DataFrame) -> dict[str, Any]:
    sample = gme.loc["2022-07-18":"2022-07-27", OHLCV].reset_index()
    sample["date"] = sample["date"].dt.strftime("%Y-%m-%d")
    return {
        "effective_date": "2022-07-22", "ratio": "4:1", "observations": sample.to_dict("records"),
        "processing": "Keep source quote prices and volume unchanged; no second split factor applied.",
        "volume_adjustment_verified_independently": False,
        "interpretation": "The quoted price series is continuous across the split. Volume continuity alone does not verify a provider adjustment convention.",
        "issuer_source": "https://investor.gamestop.com/news-releases/news-details/2022/GameStop-Announces-Four-for-One-Stock-Split-07-06-2022/default.aspx",
        "yahoo_adjusted_close_definition": "https://help.yahoo.com/kb/SLN28256.html",
    }


def load_bars(root: Path) -> pd.DataFrame:
    processed = research_root(root) / "data" / "processed"
    frames = {ticker: pd.read_csv(processed / f"{ticker}.csv", index_col="date", parse_dates=["date"]) for ticker in ("GME", "SPY", "VIX")}
    for ticker in ("GME", "SPY"):
        validate_bars(frames[ticker], name=ticker)
    frame = frames["GME"].join(frames["SPY"].add_prefix("spy_"), how="inner")
    frame = frame.join(frames["VIX"][["close"]].rename(columns={"close": "vix_close"}), how="left")
    frame["corporate_boundary"] = frame.index == CORPORATE_BOUNDARY
    frame.index.name = "date"
    return frame


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=DEFAULT_END)
    args = parser.parse_args(argv)
    audit = refresh_data(args.root, start=args.start, end=args.end)
    from app.research.gme.features import add_targets, build_features
    frame = add_targets(build_features(load_bars(args.root)))
    target = research_root(args.root) / "data" / "processed" / "features_targets.csv"
    frame.to_csv(target, index_label="date")
    print(json.dumps({"snapshot_id": audit["snapshot_id"], "datasets": {key: {field: item[field] for field in ("rows", "first_date", "last_date", "excluded_rows")} for key, item in audit["datasets"].items()}, "features_targets": str(target)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
