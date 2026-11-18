"""Reconcile public report projections using the receipt order of archived versions."""
import hashlib
import json
from datetime import UTC, datetime

from alembic import op
import sqlalchemy as sa

revision = "0119a0010003"
down_revision = "0119a0010002"
branch_labels = None
depends_on = None

PROJECTIONS = {
    "fails": ("fail_balances", "settlement_date", ("description", "quantity", "reference_price")),
    "short_interest": ("short_interest", "settlement_date", ("shares_short", "previous_shares_short",
                                                            "average_daily_volume", "days_to_cover", "revision")),
    "short_volume": ("short_sale_volume", "trade_date", ("short_volume", "short_exempt_volume", "total_volume", "markets")),
}


def _mirror_withdrawal(conn, release, day, cusip):
    key = f"{release.source_url.rsplit('/', 1)[-1]}:{cusip}:{day}"
    prior = conn.execute(sa.text("""SELECT e.scope, e.unit, e.source_version
        FROM source_evidence_versions e JOIN source_scope_links s ON e.scope=s.scope
        WHERE e.dataset='fails' AND s.ticker=:ticker AND e.key=:key AND e.source_url=:url
        AND e.retrieved_at <= :at ORDER BY e.retrieved_at DESC, e.id DESC LIMIT 1"""),
        dict(ticker=release.ticker, key=key, url=release.source_url, at=release.observed_at)).first()
    if prior is None:
        return
    encoded = json.dumps([day, None, prior.unit, None, "None", None], separators=(",", ":")).encode()
    conn.execute(sa.text("""INSERT INTO source_evidence_versions
        (dataset,scope,key,revision,day,"values",unit,source_version,source_url,sha256,payload_digest,
         available_at,first_seen_at,retrieved_at)
        SELECT 'fails',:scope,:key,COALESCE(MAX(revision),0)+1,:day,NULL,:unit,:version,:url,:sha,:digest,:at,:seen,:at
        FROM source_evidence_versions WHERE dataset='fails' AND scope=:scope AND key=:key"""),
        dict(scope=prior.scope, key=key, day=day, unit=prior.unit, version=prior.source_version,
             url=release.source_url, sha=release.checksum, digest=hashlib.sha256(encoded).hexdigest(),
             at=release.observed_at, seen=datetime.now(UTC).replace(tzinfo=None).isoformat(sep=" ")))


def _rebuild(conn, ticker, dataset):
    table, date_field, fields = PROJECTIONS[dataset]
    active = {}
    releases = conn.execute(sa.text("""SELECT r.*, i.source_url, i.ticker, i.checksum FROM research_releases r
        JOIN research_imports i ON i.id=r.import_id WHERE i.ticker=:ticker AND i.dataset=:dataset
        ORDER BY r.observed_at,r.id"""), dict(ticker=ticker, dataset=dataset)).all()
    for release in releases:
        per_source = active.setdefault(release.source_url, {})
        records = conn.execute(sa.text('SELECT measurement_date,cusip,"values" FROM research_row_versions WHERE release_id=:id'),
                               {"id": release.id}).all()
        if release.full_replacement:
            for day, cusip in per_source.keys() - {(r.measurement_date, r.cusip) for r in records}:
                conn.execute(sa.text("""INSERT INTO research_row_versions (release_id,measurement_date,cusip,"values")
                    VALUES (:id,:day,:cusip,NULL)"""), dict(id=release.id, day=day, cusip=cusip))
                _mirror_withdrawal(conn, release, day, cusip)
                del per_source[day, cusip]
        for day, cusip, payload in records:
            if payload is None:
                per_source.pop((day, cusip), None)
            else:
                per_source[day, cusip] = (release.observed_at, release.id, release.import_id, json.loads(payload))
    survivors = {}
    for assertions in active.values():
        for key, record in assertions.items():
            if key not in survivors or record[:2] > survivors[key][:2]:
                survivors[key] = record
    keys = ["ticker", date_field] + (["cusip"] if dataset == "fails" else [])
    where = " AND ".join(f"{col}=:{col}" for col in keys)
    columns = [*keys, "import_id", *fields]
    insert_values = ", ".join(f":{col}" for col in columns)
    update_values = ", ".join(f"{col}=excluded.{col}" for col in ("import_id", *fields))
    existing = conn.execute(sa.text(f"SELECT {date_field}, " + ("cusip" if dataset == "fails" else "''")
                                    + f" FROM {table} WHERE ticker=:ticker"), {"ticker": ticker}).all()
    for day, cusip in set(existing) - survivors.keys():
        conn.execute(sa.text(f"DELETE FROM {table} WHERE {where}"), {"ticker": ticker, date_field: day, "cusip": cusip})
    for (day, cusip), (_, _, import_id, values) in survivors.items():
        conn.execute(sa.text(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({insert_values})"
                             f" ON CONFLICT DO UPDATE SET {update_values}"),
                     {"ticker": ticker, date_field: day, "cusip": cusip, "import_id": import_id,
                      **{field: values.get(field) for field in fields}})


def upgrade():
    op.add_column("research_releases", sa.Column("full_replacement", sa.Boolean(), nullable=False, server_default="0"))
    op.execute("""UPDATE research_releases SET full_replacement=1 WHERE (json_array_length(verified_days)>0
        OR status='imported') AND import_id IN (SELECT id FROM research_imports WHERE dataset='fails')""")
    conn = op.get_bind()
    affected = conn.execute(sa.text("""SELECT DISTINCT ticker,dataset FROM (
        SELECT i.ticker,i.dataset,r.observed_at,
        MAX(r.observed_at) OVER (PARTITION BY i.ticker,i.dataset ORDER BY r.id ROWS BETWEEN UNBOUNDED PRECEDING
        AND 1 PRECEDING) AS prior FROM research_releases r JOIN research_imports i ON i.id=r.import_id)
        WHERE observed_at<prior""")).all()
    for ticker, dataset in affected:
        if dataset in PROJECTIONS:
            _rebuild(conn, ticker, dataset)


def downgrade():
    op.drop_column("research_releases", "full_replacement")
