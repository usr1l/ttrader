from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import pytest

from app.data.market_sessions import session_at, session_history

ET = ZoneInfo("America/New_York")


@pytest.mark.parametrize("hour,minute,expected", [
    (3, 59, "overnight"), (4, 0, "premarket"), (9, 29, "premarket"),
    (9, 30, "regular"), (15, 59, "regular"), (16, 0, "after_hours"),
    (19, 59, "after_hours"), (20, 0, "overnight"),
])
def test_session_boundaries_in_eastern_time(hour, minute, expected):
    stamp = datetime(2026, 11, 5, hour, minute, tzinfo=ET)
    assert session_at(stamp) == expected
    assert session_at(stamp.astimezone(ZoneInfo("UTC"))) == expected


def test_daylight_saving_and_early_close():
    assert session_at(datetime.fromisoformat("2026-07-01T13:30:00+00:00")) == "regular"
    assert session_at(datetime.fromisoformat("2026-11-05T13:30:00+00:00")) == "premarket"
    window = (datetime(2026, 11, 27, 9, 30, tzinfo=ET), datetime(2026, 11, 27, 13, tzinfo=ET))
    assert session_at(datetime(2026, 11, 27, 13, 5, tzinfo=ET), window) == "after_hours"


def test_observed_bars_only_unknown_volume_and_no_overnight_fill():
    frame = pd.DataFrame({
        "Datetime": pd.to_datetime(["2026-11-05T15:55:00-05:00", "2026-11-05T19:55:00-05:00"]),
        "Open": [25, 24], "High": [25, 24], "Low": [25, 24], "Close": [25, 24], "Volume": [100, None],
    })
    result = session_history("GME", frame)
    assert len(result.candles) == 2
    assert result.overnight_status == "not_supplied"
    assert result.last_extended.close == 24
    assert result.last_extended.volume is None
    assert result.last_regular.close == 25
    assert result.latest_observation_at.hour == 19


def test_overnight_bars_retained_and_bad_ohlc_skipped():
    frame = pd.DataFrame({
        "Datetime": pd.to_datetime(["2026-11-05T21:00:00-05:00", "2026-11-05T21:05:00-05:00"]),
        "Open": [24, 24], "High": [24.1, 23], "Low": [23.9, 25], "Close": [24, 24], "Volume": [0, 10],
    })
    result = session_history("GME", frame)
    assert len(result.candles) == 1 and result.overnight_status == "observed"
    assert result.session_counts["overnight"] == 1
    assert "Skipped 1" in result.notes[-1]


def test_provider_window_classifies_early_close():
    stamp = datetime(2026, 11, 27, 14, 0, tzinfo=ET)
    frame = pd.DataFrame({"Datetime": [stamp], "Open": [24], "High": [24], "Low": [24], "Close": [24], "Volume": [1]})
    metadata = {"currentTradingPeriod": {"regular": {
        "start": int(datetime(2026, 11, 27, 9, 30, tzinfo=ET).timestamp()),
        "end": int(datetime(2026, 11, 27, 13, tzinfo=ET).timestamp()),
    }}}
    assert session_history("GME", frame, metadata).last_extended.session == "after_hours"


def test_naive_timestamps_rejected_instead_of_guessing_timezone():
    frame = pd.DataFrame({"Datetime": [datetime(2026, 11, 5, 16)], "Open": [24], "High": [24], "Low": [24], "Close": [24]})
    with pytest.raises(ValueError, match="timezone"):
        session_history("GME", frame)


@pytest.mark.asyncio
async def test_sessions_route_uses_extended_provider_and_validates_intervals(monkeypatch):
    from app.api.routes import stocks
    from app.main import app

    class Provider:
        async def get_session_history(self, ticker, period, interval):
            assert (ticker, period, interval) == ("GME", "5d", "5m")
            return session_history(ticker, pd.DataFrame())

    monkeypatch.setattr(stocks, "get_data_provider", lambda: Provider())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/stocks/gme/sessions")
        assert response.status_code == 200
        assert response.json()["overnight_status"] == "not_supplied"
        assert (await client.get("/api/stocks/GME/sessions?period=1mo&interval=1m")).status_code == 422
