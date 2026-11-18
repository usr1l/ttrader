from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
import io
import json
import zipfile

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app import database
from app.config import get_settings
from app.market_structure.parsers import FINRA_INTEREST, FINRA_VOLUME, SEC_INDEX
from app.models.db import OptionsHistory, UnusualOption
from app.models.journal import JournalBar
from app.research import collection_sources as sources
from app.research.collection_types import Artifact, Batch, SourceFailure
from app.research.public_sources.requests import artifact_key, request_for
from app.research.source_evidence import EvidenceRow, persist_rows, source_versions

DAY = date(2026, 11, 5)
SEEN = datetime(2026, 11, 6, 0, 5, tzinfo=UTC)
FTD = "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "archive"))
    get_settings.cache_clear()
    with database.SessionLocal() as session:
        yield session


def packed(payload, url="https://public.example/fixture", when=SEEN):
    value = json.dumps(payload).encode() if not isinstance(payload, bytes) else payload
    return Artifact(value, url, retrieved_at=when)


def apply(db, batch, value, ticker="TEST", when=SEEN):
    return sources.apply_batch(db, batch, packed(value, request_for(batch)[0], when), ticker)


def test_finra_ftd_bulk_scope_retry_and_nested_transaction(db):
    b = Batch("short_volume", None, DAY, DAY)
    raw = b"Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n20261105|TEST|8|0|20|Q\n"
    with db.begin_nested() as block:
        assert apply(db, b, raw).count == 1
        assert source_versions(db, ticker="TEST")[0]["values"]["short_ratio"] == 0.4
        block.rollback()
    assert source_versions(db, ticker="TEST") == []
    interest = Batch("short_interest", "TEST", DAY, DAY)
    rows = [{"symbolCode":"TEST", "settlementDate":"2026-10-15", "currentShortPositionQuantity":100}]
    assert apply(db, interest, rows).count == 1
    assert request_for(interest)[1]["dateRangeFilters"][0]["endDate"] == str(DAY)
    b = Batch("fails", None, date(2026, 10, 1), date(2026, 10, 14))
    url = "https://www.sec.gov/files/data/fails-deliver-data/cnsfails202610a.zip"
    child = apply(db, b, f'<a href="{url}">October</a>'.encode()).children[0]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("cnsfails202610a.txt", FTD + "20261001|123456789|TEST|123|TEST|.\n")
    assert apply(db, child, out.getvalue()).count == 1
    assert source_versions(db, ticker="TEST", dataset="fails")[0]["values"]["quantity"] == 123
    assert apply(db, child, out.getvalue(), ticker="OTHER").count == 0


@pytest.mark.asyncio
async def test_source_transport_failure_limits_and_credentials(db, monkeypatch):
    b = Batch("short_volume", None, DAY, DAY)
    url = f"{FINRA_VOLUME}CNMSshvol20261105.txt"
    with respx.mock:
        route = respx.get(url).mock(return_value=httpx.Response(429, headers={"Retry-After":"17"}))
        with pytest.raises(SourceFailure) as error:
            await sources.fetch_batch(b)
        assert error.value.status == "retry" and error.value.retry_after == 17
        route.mock(return_value=httpx.Response(200, content=b"real bytes"))
        assert (await sources.fetch_batch(b)).data == b"real bytes"
    macro = Batch("macro", None, DAY, DAY)
    settings = get_settings()
    monkeypatch.setattr(settings, "fred_api_key", None)
    with pytest.raises(SourceFailure, match="FRED_API_KEY") as error:
        await sources.fetch_batch(macro)
    assert error.value.status == "setup"
    monkeypatch.setattr(settings, "fred_api_key", "synthetic-private-fixture")
    assert "synthetic-private-fixture" not in artifact_key(macro)
    f = Batch("filings", "TEST", DAY, DAY)
    assert artifact_key(f) == artifact_key(replace(f, symbol="SECOND", start=date(2020,1,1)))


def test_completed_bars_source_actions_and_early_close(db):
    day = date(2025, 11, 28)
    stamps = [datetime(2025,11,28,17,55,tzinfo=UTC), datetime(2025,11,28,18,tzinfo=UTC)]
    json_chart = {"chart":{"result":[{"meta":{"symbol":"TEST","dataGranularity":"5m","currency":"USD"},
        "timestamp":[int(t.timestamp()) for t in stamps],
        "indicators":{"quote":[{"open":[10,11],"low":[9,10],"high":[12,12],"close":[11,11],"volume":[0,None]}]}}]}}
    b = Batch("minute_prices", "TEST", day, day, "5m", lane="backfill")
    outcome = apply(db, b, json_chart)
    assert outcome.count == 1 and outcome.status == "gap"
    bar = db.scalars(select(JournalBar)).one()
    assert bar.observation["volume"] == 0 and bar.observation["volume_status"] == "reported"
    assert datetime.fromisoformat(bar.timestamp) == stamps[0]
    daily = replace(b, dataset="daily_prices", interval="1d")
    result = json_chart["chart"]["result"][0]
    result["timestamp"] = [int(stamps[0].timestamp())]
    result["meta"]["dataGranularity"] = "1d"
    result["indicators"]["quote"][0] = {k:[v[0]] for k,v in result["indicators"]["quote"][0].items()}
    result["events"] = {"splits":{"one":{"date":int(stamps[0].timestamp()),"numerator":4,"denominator":1}},
                        "dividends":{"one":{"date":int(stamps[0].timestamp()),"amount":1.5}}}
    assert apply(db, daily, json_chart).status == "complete"
    actions = source_versions(db, dataset="corporate_actions", ticker="TEST")
    assert {a["values"]["kind"] for a in actions} == {"splits","dividends"}
    assert all(a["sha256"] and a["published_at"] is None for a in actions)


def test_options_per_expiration_terms_and_failed_expiration(db):
    exp1, exp2 = date(2026,11,20),date(2026,12,18)
    epoch = lambda d: int(datetime.combine(d, datetime.min.time(), UTC).timestamp())
    b = Batch("options","TEST",DAY,DAY)
    contract = {"contractSymbol":"TEST261120C00010000","strike":10,"volume":None,"openInterest":0,
                "lastTradeDate":int((SEEN-timedelta(hours=8)).timestamp()),"contractSize":"REGULAR"}
    book = {"underlyingSymbol":"TEST","expirationDates":[epoch(exp1),epoch(exp2)],"options":[
        {"expirationDate":epoch(exp1),"calls":[contract],"puts":[]}],"quote":{"regularMarketPrice":10}}
    payload = {"optionChain":{"result":[book]}}
    exp = apply(db,b,payload).children
    assert [c.detail for c in exp] == [str(exp1),str(exp2)]
    assert apply(db,exp[0],payload).count == 1
    assert apply(db,exp[1],payload).status == "gap"
    assert apply(db,exp[0],payload).count == 1
    obs = source_versions(db,dataset="options")[0]
    assert obs["values"]["volume"] is None and obs["values"]["open_interest"] == 0
    assert obs["values"]["deliverable"] is None and obs["values"]["open_interest_reference_date"] is None
    assert obs["values"]["last_trade_at"] != obs["values"]["snapshot_at"]
    assert db.scalar(select(func.count()).select_from(OptionsHistory)) == 1
    assert db.scalar(select(func.count()).select_from(UnusualOption)) == 0
    with pytest.raises(SourceFailure):
        apply(db, replace(b,start=DAY-timedelta(days=1)), payload)


def test_occ_flex_and_multi_component_delivery(db):
    b = Batch("flex",None,DAY,DAY)
    oi = b"EQUITY FLEX OPEN INTEREST REPORT   ACTIVITY DATE 11/05/26\n  2TEST C 11 13 2026 00024 125 0.7456 1234\n"
    out = apply(db,b,oi)
    assert [child.detail for child in out.children] == ["PR","ESS"]
    pr = b"PC OPTION PRICE REPORT - EQUITY OPTION PRICES ACTIVITY DATE: 11/05/2026\n 2TEST C 11 13 2026 24.125 0.7456\n"
    assert apply(db,out.children[0],pr).count == 1
    records = source_versions(db,ticker="TEST",dataset="flex")
    assert len(records) == 2 and {r["values"]["open_interest"] for r in records} == {None,1234}
    ess = b"NON-STANDARD SETTLEMENTS MRD REPORT  ACTIVITY DATE 11/05/26\n0706 TEST1 OSTK USD EU 02 01 TEST 6 CNS 100 0.00 20261105 00000000\n0706 TEST1 OSTK USD EU 02 02 USD 100 MON 0 0.035100 20261105 20261105\n"
    assert apply(db,out.children[1],ess).count == 1
    components = source_versions(db,dataset="option_deliverables")[0]["values"]["components"]
    assert len(components)==2 and components[0]["settlement_date"] is None and components[1]["fixed_amount"]=="0.035100"


def test_issuer_scope_amendments_and_historical_submission_pages(db):
    b = Batch("filings","TEST",date(2019,1,1),date(2019,12,31),lane="backfill")
    sub, facts = apply(db,b,{"0":{"ticker":"TEST","cik_str":42}}).children
    accession = "0000000042-19-000001"
    data = {"cik":"42","filings":{"recent":{"accessionNumber":[],"filingDate":[],"form":[],"primaryDocument":[]},
        "files":[{"name":"CIK0000000042-submissions-001.json","filingFrom":"2018-01-01","filingTo":"2019-11-01"}]}}
    child = apply(db,sub,data).children[0]
    assert apply(db,child,{"accessionNumber":[accession],"filingDate":["2019-03-01"],
                          "primaryDocument":["report.htm"],"form":["10-K/A"]}).count==1
    fact = {"end":"2018-12-31","filed":"2019-03-01","accn":accession,"form":"10-K","val":40}
    amended = dict(fact,filed="2019-04-15",accn="0000000042-19-000002",form="10-K/A",val=44)
    assert apply(db,facts,{"cik":42,"facts":{"us-gaap":{"Assets":{"units":{"USD":[fact,amended]}}}}}).count == 2
    historical = source_versions(db,scope="issuer:0000000042",dataset="company_facts",as_of=datetime(2019,4,15,18,tzinfo=UTC))
    assert historical[0]["values"]["val"] == 40
    assert source_versions(db,scope="issuer:0000000042",dataset="company_facts")[0]["values"]["amended"]
    assert source_versions(db,ticker="OTHER",dataset="filings") == []


def test_fed_decision_and_alfred_release_boundaries_and_pagination(db):
    b = Batch("fed",None,date(2019,1,1),date(2019,12,31),lane="backfill")
    href = "/newsevents/pressreleases/monetary20190320a.htm"
    child = apply(db,b,f'<a href="{href}">Statement</a>'.encode()).children[0]
    page = b'<p class="article__time">March 20, 2019</p><p class="releaseTime">For release at 2:00 p.m. EDT</p><p>The Committee decided to maintain the target range for the federal funds rate.</p>'
    note_path = href.replace(".htm", "1.htm")
    page += f'<a href="{note_path}">Implementation Note issued March 20, 2019</a>'.encode()
    note = apply(db,child,page).children[0]
    assert apply(db,note,b'<p class="article__time">March 20, 2019</p><p>Effective March 21, 2019, maintain the federal funds rate in a target range of 2-1/4 to 2-1/2 percent.</p>').count == 1
    policy = source_versions(db,dataset="fed",start=date(2019,3,21))[0]
    assert policy["values"]["target_range_percent"] == [2.25, 2.5] and policy["day"] == "2019-03-21"
    assert not source_versions(db,dataset="fed",as_of=datetime(2019,3,20,17,59,tzinfo=UTC))
    assert source_versions(db,dataset="fed",as_of=datetime(2019,3,20,18,tzinfo=UTC))[0]["scope"]=="market"
    macro = replace(b,dataset="macro",detail="UNRATE:0")
    page = {"offset":0,"count":3,"output_type":1,"observations":[
        {"date":"2019-01-01","value":"4.0","realtime_start":"2019-02-01","realtime_end":"2019-03-01"},
        {"date":"2019-01-01","value":"3.9","realtime_start":"2019-03-02","realtime_end":"9999-12-31"}]}
    out = apply(db,macro,page)
    assert out.children[0].detail == "UNRATE:2"
    assert source_versions(db,dataset="macro",as_of=datetime(2019,3,2,16,tzinfo=UTC))[0]["values"]["value"]=="4.0"
    assert source_versions(db,dataset="macro")[0]["values"]["value"]=="3.9"


def test_source_event_date_move_tombstone_and_verified_download(db):
    from fastapi import HTTPException
    from app.api.routes.source_evidence import artifact as download
    from pathlib import Path
    row = EvidenceRow("trade:42",DAY,{"size":"100"},"shares")
    first = persist_rows(db,dataset="manual_event",scope="provider-symbol:TEST",ticker="TEST",
                         artifact=packed(b"old"),rows=[row])[0]
    assert download(first.id,None,db).body==b"old"
    changed = replace(row, day=DAY+timedelta(days=1))
    second = persist_rows(db,dataset="manual_event",scope="provider-symbol:TEST",ticker="TEST",
                          artifact=packed(b"new",when=SEEN+timedelta(hours=1)),rows=[changed])[0]
    assert second.revision == 2
    assert not source_versions(db,dataset="manual_event",start=DAY,end=DAY)
    assert source_versions(db,version_id=first.id)[0]["day"]==str(DAY)
    third = persist_rows(db,dataset="manual_event",scope="provider-symbol:TEST",ticker="TEST",
                         artifact=packed(b"withdrawn",when=SEEN+timedelta(hours=2)),rows=[replace(changed,values=None)])[0]
    assert source_versions(db,version_id=third.id)[0]["status"]=="withdrawn"
    (Path(get_settings().history_data_path)/"research_sources"/first.sha256).write_bytes(b"corrupt")
    with pytest.raises(HTTPException) as error:
        download(first.id,None,db)
    assert error.value.status_code==409


def test_corporate_action_revisions_require_explicit_category_and_observed_price(db):
    stamp = int(datetime(2026,11,5,14,30,tzinfo=UTC).timestamp())
    source = {"meta":{"symbol":"TEST","dataGranularity":"1d","currency":"USD"},
              "timestamp":[stamp],"indicators":{"quote":[{"open":[10],"high":[11],"low":[9],"close":[10],"volume":[10]}]},
              "events":{"dividends":{str(stamp):{"date":stamp,"amount":1}}}}
    batch = Batch("daily_prices","TEST",DAY,DAY,"1d",lane="backfill")
    chart = {"chart":{"result":[source]}}
    apply(db,batch,chart)
    apply(db,batch,chart)
    source["events"]["dividends"][str(stamp)]["amount"] = 1.2
    apply(db,batch,chart,when=SEEN+timedelta(hours=1))
    assert len(source_versions(db,dataset="corporate_actions",history=True)) == 2
    del source["events"]
    apply(db,batch,chart,when=SEEN+timedelta(hours=2))
    assert source_versions(db,dataset="corporate_actions")[0]["values"]["amount"]==1.2
    source["events"]={"dividends":{}}
    apply(db,batch,chart,when=SEEN+timedelta(hours=3))
    assert source_versions(db,dataset="corporate_actions")[0]["status"]=="withdrawn"


def test_sec_coverage_is_not_a_matching_measurement_and_totals_are_validated(db):
    batch=Batch("fails",None,date(2026,10,1),date(2026,10,14),
                detail="https://www.sec.gov/files/data/fails-deliver-data/cnsfails202610a.zip")
    def file(count):
        data=io.BytesIO()
        with zipfile.ZipFile(data,"w") as z:
            z.writestr("cnsfails202610a.txt",FTD + "20261001|123456789|OTHER|12|OTHER|.\n"
                       + f"Trailer record count {count}\nTrailer total quantity of shares 12\n")
        return data.getvalue()
    out=apply(db,batch,file(1))
    assert out.count==0 and out.first is None and out.last is None and "1 distinct" in out.detail
    with pytest.raises(ValueError, match="trailer totals"):
        apply(db,batch,file(2))


def test_delayed_finra_receipt_preserves_latest_projection_and_both_cutoffs(db):
    from app.market_structure.store import short_activity
    from app.models.market_structure import ShortInterest
    b = Batch("short_interest", "TEST", DAY, DAY)
    def receive(amount, when):
        apply(db, b, [{"symbolCode": "TEST", "settlementDate": "2026-10-15",
                       "currentShortPositionQuantity": amount}], when=when)
    receive(60, SEEN + timedelta(days=2))
    receive(30, SEEN)
    assert db.scalar(select(ShortInterest)).shares_short == 60
    assert short_activity(db, "TEST").short_interest[0].shares_short == 60
    assert short_activity(db, "TEST", SEEN).short_interest[0].shares_short == 30
    assert source_versions(db, dataset="short_interest")[0]["values"]["shares_short"] == "60"
    assert source_versions(db, dataset="short_interest", as_of=SEEN)[0]["values"]["shares_short"] == "30"


def test_delayed_sec_file_cannot_restore_a_withdrawn_balance(db):
    from hashlib import sha256
    from app.market_structure.store import fails, row_versions
    from app.models.market_structure import FailBalance

    name = "cnsfails202610a"
    url = f"https://www.sec.gov/files/data/fails-deliver-data/{name}.zip"
    batch = Batch("fails", None, date(2026, 10, 1), date(2026, 10, 14), detail=url)
    def archive(extra):
        data = FTD + "20261002|123456789|TEST|2|TEST|.\n"
        if extra:
            data += "20261001|123456789|TEST|5|TEST|.\n"
        data += f"Trailer record count {2 if extra else 1}\nTrailer total quantity of shares {7 if extra else 2}\n"
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr(name + ".txt", data)
        return out.getvalue()
    later, earlier = archive(False), archive(True)
    apply(db, batch, later, when=SEEN + timedelta(days=2))
    apply(db, batch, earlier, when=SEEN)
    assert [v.quantity for v in fails(db, "TEST").records] == [2]
    assert [v.quantity for v in fails(db, "TEST", cutoff=SEEN).records] == [5, 2]
    assert [v.quantity for v in db.scalars(select(FailBalance))] == [2]
    day = date(2026, 10, 1)
    versions = row_versions(db, "TEST", "fails", day, "123456789", None)
    assert [v.status for v in versions] == ["reported", "withdrawn"]
    ledger, = source_versions(db, dataset="fails", start=day, end=day)
    assert ledger["status"] == "withdrawn" and ledger["sha256"] == sha256(later).hexdigest()
    before, = source_versions(db, dataset="fails", start=day, end=day, as_of=SEEN)
    assert before["values"]["quantity"] == 5 and before["sha256"] == sha256(earlier).hexdigest()


def test_late_correction_between_matching_finra_reports(db):
    from app.market_structure.store import short_activity
    batch = Batch("short_interest", "TEST", DAY, DAY)
    for offset, amount in [(0, 50), (4, 50), (2, 40)]:
        payload = [{"symbolCode": "TEST", "settlementDate": "2026-10-15", "currentShortPositionQuantity": amount}]
        apply(db, batch, payload, when=SEEN + timedelta(days=offset))
    for offset, amount in [(0, 50), (2, 40), (4, 50)]:
        at = SEEN + timedelta(days=offset)
        assert short_activity(db, "TEST", at).short_interest[0].shares_short == amount
        assert source_versions(db, dataset="short_interest", as_of=at)[0]["values"]["shares_short"] == str(amount)
