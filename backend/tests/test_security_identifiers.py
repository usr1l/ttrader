from app.data.security_identifiers import _find_sec_cik, _select_figi


def test_find_sec_cik_returns_zero_padded_exact_ticker_match() -> None:
    payload = {
        "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft Corp"},
    }

    assert _find_sec_cik(payload, "aapl") == "0000320193"


def test_select_figi_prefers_exact_common_stock() -> None:
    payload = [
        {
            "data": [
                {"ticker": "AAPL", "figi": "OPTION", "securityType2": "Option"},
                {
                    "ticker": "AAPL",
                    "figi": "VENUE",
                    "compositeFIGI": "BBG000B9XRY4",
                    "securityType2": "Common Stock",
                },
            ]
        }
    ]

    assert _select_figi(payload, "AAPL")["compositeFIGI"] == "BBG000B9XRY4"


def test_identifier_parsers_return_empty_results_for_unknown_shapes() -> None:
    assert _find_sec_cik([], "AAPL") is None
    assert _select_figi({"error": "bad request"}, "AAPL") == {}
