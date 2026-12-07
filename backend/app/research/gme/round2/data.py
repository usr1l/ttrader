"""Additional market inputs without changing the frozen first study."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from io import StringIO
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import numpy as np
import pandas as pd

from app.research.gme.data import (
    DEFAULT_END, DEFAULT_START, load_bars, parse_yahoo, research_root, sha256_file,
    validate_bars,
)

EXTERNAL_COLUMNS = {
    "XRT": "xrt_close", "IWM": "iwm_close",
    "VIX9D": "vix9d_close", "VIX3M": "vix3m_close",
}


def verify_frozen_study(root: Path) -> dict[str, Any]:
    """Check exact archived inputs and code; never rewrite their fingerprints."""
    base = research_root(root)
    lock_path = base / "freeze.json"
    if not lock_path.exists():
        raise FileNotFoundError(f"Frozen first-study record required: {lock_path}")
    lock = json.loads(lock_path.read_text())
    code_dir = Path(__file__).resolve().parents[1]
    checked: dict[str, str] = {}
    for key, expected in lock["fingerprints"].items():
        path = code_dir / key.removeprefix("code/") if key.startswith("code/") else base / key
        actual = sha256_file(path)
        if actual != expected:
            raise ValueError(f"Frozen first-study fingerprint changed: {key}")
        checked[key] = actual
    model_hash = sha256_file(base / "frozen_models.pkl")
    if model_hash != lock["model_sha256"]:
        raise ValueError("Frozen first-study model fingerprint changed")
    return {"checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "freeze_sha256": sha256_file(lock_path), "fingerprints": checked,
            "model_sha256": model_hash, "passed": True}


def parse_index_history(content: str, *, ticker: str, start: str, end: str) -> pd.DataFrame:
    """Parse Cboe's dated index observations without interpolating missing dates."""
    frame = pd.read_csv(StringIO(content))
    frame.columns = frame.columns.str.strip().str.lower()
    if "date" not in frame:
        raise ValueError(f"{ticker}: DATE column required")
    if "close" not in frame and ticker.lower() in frame:
        frame = frame.rename(columns={ticker.lower(): "close"})
    if "close" not in frame:
        raise ValueError(f"{ticker}: CLOSE or {ticker} column required")
    frame["date"] = pd.to_datetime(frame["date"], format="mixed", errors="raise")
    frame = frame.set_index("date").sort_index().loc[start:end]
    if frame.empty or frame.index.has_duplicates or frame.index.hasnans:
        raise ValueError(f"{ticker}: empty, missing or duplicate date series")
    if frame.index.tz is not None or not frame.index.equals(frame.index.normalize()):
        raise ValueError(f"{ticker}: dates must be normalized timezone-naive sessions")
    frame["close"] = pd.to_numeric(frame["close"], errors="raise")
    if not np.isfinite(frame["close"]).all() or (frame["close"] <= 0).any():
        raise ValueError(f"{ticker}: nonfinite or nonpositive close")
    # Index files do not necessarily share a stable set of non-close columns.
    return frame[["close"]]


def _source_url(ticker: str, start: str, end: str) -> str:
    if ticker.startswith("VIX"):
        return f"https://cdn-api.cboe.com/api/global/us_indices/daily_prices/{ticker}_History.csv"
    first = int(pd.Timestamp(start, tz="America/New_York").timestamp())
    last = int((pd.Timestamp(end, tz="America/New_York") + pd.Timedelta(days=1)).timestamp())
    query = urlencode({"period1": first, "period2": last, "interval": "1d", "events": "div,splits,capitalGains"})
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?{query}"


def refresh_extra_data(root: Path, *, start: str = DEFAULT_START, end: str = DEFAULT_END) -> dict[str, Any]:
    base = research_root(root)
    if pd.Timestamp(start) > pd.Timestamp(end):
        raise ValueError("start must not follow end")
    now = datetime.now(timezone.utc)
    eastern = pd.Timestamp(now).tz_convert("America/New_York")
    last_complete = eastern.normalize().tz_localize(None)
    if eastern.hour < 16:
        last_complete -= pd.Timedelta(days=1)
    if pd.Timestamp(end) > last_complete:
        raise ValueError("Requested end may include an unfinished regular session")
    before = verify_frozen_study(root)
    destination = base / "round2" / "data"
    processed = destination / "processed"
    if processed.exists():
        raise FileExistsError("Round-two processed snapshot exists; preserve it and use a separately versioned experiment")
    snapshot_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    raw = destination / "raw" / snapshot_id
    raw.mkdir(parents=True, exist_ok=False)
    processed.mkdir()
    manifest: dict[str, Any] = {"snapshot_id": snapshot_id, "created_at_utc": now.isoformat(),
                                "start": start, "end_inclusive": end, "sources": []}
    audit: dict[str, Any] = {"snapshot_id": snapshot_id, "datasets": {}, "frozen_before": before,
                             "limits": ["Current historical vendor data is not an original-vintage archive.",
                                        "Quote OHLC is used unchanged; ETF distributions are excluded.",
                                        "VIX term-index closes are evening inputs for next-session decisions.",
                                        "XRT is a sector proxy that can itself hold GME; it is not an independent causal variable."]}
    original_dates = load_bars(root).index
    with httpx.Client(timeout=45, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 TTrader personal financial research"}) as client:
        for ticker in EXTERNAL_COLUMNS:
            url = _source_url(ticker, start, end)
            item: dict[str, Any] = {"ticker": ticker, "url": url, "retrieved_at_utc": datetime.now(timezone.utc).isoformat()}
            try:
                response = client.get(url)
                source_path = raw / (f"{ticker}.csv" if ticker.startswith("VIX") else f"{ticker}.json")
                source_path.write_bytes(response.content)
                item.update({"resolved_url": str(response.url), "http_status": response.status_code,
                             "bytes": len(response.content), "sha256": hashlib.sha256(response.content).hexdigest(),
                             "path": str(source_path.relative_to(base))})
                response.raise_for_status()
                if ticker.startswith("VIX"):
                    frame = parse_index_history(response.text, ticker=ticker, start=start, end=end)
                    details: dict[str, Any] = {"source": "Cboe daily volatility term-index history"}
                else:
                    frame, details = parse_yahoo(response.json(), ticker=ticker, start=start, end=end)
                path = processed / f"{ticker}.csv"
                frame.to_csv(path, index_label="date", float_format="%.12g")
                audit["datasets"][ticker] = details | {
                    "status": "available", "rows": len(frame), "first_date": str(frame.index.min().date()),
                    "last_date": str(frame.index.max().date()), "source_sha256": item["sha256"],
                    "processed_sha256": sha256_file(path),
                    "missing_on_gme_dates": original_dates.difference(frame.index).strftime("%Y-%m-%d").tolist(),
                }
            except (httpx.HTTPError, ValueError, KeyError) as error:
                item["error"] = f"{type(error).__name__}: {error}"
                audit["datasets"][ticker] = {"status": "unavailable", "error": item["error"],
                                              "missing_on_gme_dates": original_dates.strftime("%Y-%m-%d").tolist()}
            manifest["sources"].append(item)
            (raw / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    audit["frozen_after"] = verify_frozen_study(root)
    (raw / "audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    (destination / "audit.json").write_text(json.dumps(audit, indent=2) + "\n")
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return audit


def load_extended_frame(root: Path) -> pd.DataFrame:
    verify_frozen_study(root)
    frame = load_bars(root)
    processed = research_root(root) / "round2" / "data" / "processed"
    audit_path = processed.parent / "audit.json"
    audit = json.loads(audit_path.read_text()).get("datasets", {}) if audit_path.exists() else {}
    for ticker, column in EXTERNAL_COLUMNS.items():
        path = processed / f"{ticker}.csv"
        if not path.exists():
            if audit.get(ticker, {}).get("status") == "available":
                raise FileNotFoundError(f"Recorded round-two source is missing: {ticker}")
            frame[column] = np.nan
            continue
        expected = audit.get(ticker, {}).get("processed_sha256")
        if expected and sha256_file(path) != expected:
            raise ValueError(f"Round-two processed fingerprint changed: {ticker}")
        extra = pd.read_csv(path, index_col="date", parse_dates=["date"])
        if ticker in ("XRT", "IWM"):
            validate_bars(extra, name=ticker)
        elif extra.index.has_duplicates or extra.index.hasnans or not extra.index.is_monotonic_increasing:
            raise ValueError(f"{ticker}: malformed processed date index")
        if not np.isfinite(extra["close"]).all() or (extra["close"] <= 0).any():
            raise ValueError(f"{ticker}: malformed processed close")
        frame = frame.join(extra[["close"]].rename(columns={"close": column}), how="left")
    return frame


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[5])
    parser.add_argument("--start", default=DEFAULT_START)
    parser.add_argument("--end", default=DEFAULT_END)
    args = parser.parse_args(argv)
    audit = refresh_extra_data(args.root, start=args.start, end=args.end)
    print(json.dumps({"snapshot_id": audit["snapshot_id"], "datasets": {
        name: {key: item.get(key) for key in ("status", "rows", "first_date", "last_date", "error")}
        for name, item in audit["datasets"].items()}, "frozen_study_unchanged": audit["frozen_after"]["passed"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
