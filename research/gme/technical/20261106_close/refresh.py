"""Archive November 6 close data separately from the earlier chart study."""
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
DEST = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
from app.research.gme.data import parse_yahoo


async def main():
    now = pd.Timestamp.now(tz="America/New_York")
    if now < pd.Timestamp("2026-11-06 16:00", tz="America/New_York"):
        raise ValueError("November 6 regular session is not complete")
    raw = DEST / "raw" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw.mkdir(parents=True, exist_ok=False)
    params = {"period1": int(pd.Timestamp("2019-01-01", tz="America/New_York").timestamp()),
              "period2": int(pd.Timestamp("2026-11-07", tz="America/New_York").timestamp()),
              "interval": "1d", "events": "div,splits,capitalGains"}
    urls = {f"{t}_daily": f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?{urlencode(params)}" for t in ("GME", "SPY")}
    urls.update({
        "GME_quote": "https://finance.yahoo.com/quote/GME/",
        "SPY_quote": "https://finance.yahoo.com/quote/SPY/",
        "GME_cboe": "https://cdn.cboe.com/api/global/delayed_quotes/options/GME.json",
        "GME_intraday": "https://query1.finance.yahoo.com/v8/finance/chart/GME?range=5d&interval=5m&includePrePost=true",
        "BLS_release": "https://www.bls.gov/news.release/archives/empsit_11062026.htm",
    })
    async with httpx.AsyncClient(timeout=35, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 TTrader personal research"}) as client:
        async def fetch(name, url):
            try:
                response = await client.get(url)
                suffix = ".html" if name.endswith("quote") or name == "BLS_release" else ".json"
                path = raw / (name + suffix)
                path.write_bytes(response.content)
                return {"name": name, "url": url, "resolved_url": str(response.url), "status": response.status_code,
                        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(), "bytes": len(response.content),
                        "sha256": hashlib.sha256(response.content).hexdigest(), "path": str(path.relative_to(DEST))}
            except Exception as error:
                return {"name": name, "url": url, "error": str(error)}
        sources = await asyncio.gather(*(fetch(name, url) for name, url in urls.items()))
    (DEST / "manifest.json").write_text(json.dumps({"as_of_completed_session": "2026-11-06", "sources": sources}, indent=2) + "\n")
    for source in sources:
        print(source["name"], source.get("status", source.get("error")))
        if source["name"].endswith("_daily"):
            if source.get("status") != 200:
                raise ValueError("Required daily download failed")
            ticker = source["name"].split("_")[0]
            frame, audit = parse_yahoo(json.loads((DEST / source["path"]).read_text()), ticker=ticker, start="2019-01-01", end="2026-11-06")
            if frame.index[-1] != pd.Timestamp("2026-11-06"):
                raise ValueError(f"{ticker}: latest completed daily bar is missing")
            frame.to_csv(DEST / f"{ticker}.csv", float_format="%.12g")
            (DEST / f"{ticker}_audit.json").write_text(json.dumps(audit, indent=2) + "\n")
            print(frame.tail(2).to_string())


if __name__ == "__main__":
    asyncio.run(main())
