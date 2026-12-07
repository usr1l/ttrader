"""Save a separate technical-chart snapshot without changing frozen studies."""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "backend"))
from app.research.gme.data import parse_yahoo

DEST = Path(__file__).resolve().parent


async def main() -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw = DEST / "raw" / stamp
    raw.mkdir(parents=True, exist_ok=False)
    period1 = int(pd.Timestamp("2019-01-01", tz="America/New_York").timestamp())
    period2 = int(pd.Timestamp("2026-11-06", tz="America/New_York").timestamp())
    urls = {
        f"{ticker}_daily": f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?" + urlencode({"period1": period1, "period2": period2, "interval": "1d", "events": "div,splits,capitalGains"})
        for ticker in ("GME", "SPY")
    }
    urls.update({
        "GME_intraday": "https://query1.finance.yahoo.com/v8/finance/chart/GME?range=5d&interval=5m&includePrePost=true",
        "GME_cboe": "https://cdn.cboe.com/api/global/delayed_quotes/options/GME.json",
        "GME_quote_page": "https://finance.yahoo.com/quote/GME/",
    })
    async with httpx.AsyncClient(timeout=35, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 TTrader personal research"}) as client:
        async def fetch(name: str, url: str) -> dict:
            try:
                response = await client.get(url)
                path = raw / (name + (".html" if name.endswith("page") else ".json"))
                path.write_bytes(response.content)
                return {"name": name, "url": url, "resolved_url": str(response.url), "retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "status": response.status_code, "bytes": len(response.content), "sha256": hashlib.sha256(response.content).hexdigest(), "path": str(path.relative_to(DEST))}
            except Exception as error:
                return {"name": name, "url": url, "error": str(error)}
        sources = await asyncio.gather(*(fetch(name, url) for name, url in urls.items()))
    manifest = {"sources": sources, "as_of_completed_session": "2026-11-05"}
    (DEST / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for source in sources:
        name = source["name"]
        print(name, source.get("status", source.get("error")), source.get("bytes"))
        if source.get("status") != 200 or not name.endswith("daily"):
            continue
        ticker = name.split("_")[0]
        payload = json.loads((DEST / source["path"]).read_text())
        frame, audit = parse_yahoo(payload, ticker=ticker, start="2019-01-01", end="2026-11-05")
        frame.to_csv(DEST / f"{ticker}.csv", float_format="%.12g")
        (DEST / f"{ticker}_audit.json").write_text(json.dumps(audit, indent=2) + "\n")
        old = pd.read_csv(ROOT / f"research/gme/data/processed/{ticker}.csv", index_col="date", parse_dates=["date"])
        common = old.index.intersection(frame.index)
        print(ticker, "rows", len(frame), "max original OHLC difference", (frame.loc[common, ["open", "high", "low", "close"]] - old.loc[common, ["open", "high", "low", "close"]]).abs().max().to_dict())
        print(frame.tail(2).to_string())


if __name__ == "__main__":
    asyncio.run(main())
