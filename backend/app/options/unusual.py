"""Pure detection functions for "unusual" options activity.

No DB/network — takes a pandas DataFrame of contract rows (shape matches
OptionsHistory) plus optional baselines and returns a DataFrame of flagged
contracts with `unusual_reasons` and `score` columns.

Triggers (defaults; all env-tunable):
  - "sweep_vol_oi": volume/OI > UNUSUAL_VOL_OI_RATIO AND volume > UNUSUAL_MIN_VOLUME
  - "iv_spike":     |IV - baseline_mean| / baseline_std > UNUSUAL_IV_Z_SIGMA
                    (gated behind baseline.have_baseline)
  - "pc_skew":      ticker-wide put/call volume ratio outside
                    [UNUSUAL_PC_RATIO_LOWER, UNUSUAL_PC_RATIO_UPPER]
                    (flagged on EVERY contract that contributed, side-aware)
  - "large_print":  single-contract volume > UNUSUAL_SINGLE_CONTRACT_MULTIPLE *
                    30-day average for that (ticker, side) — requires history

The composite `score` in [0, 1] is a simple average of the trigger count
capped at 4, weighted equally. Good enough for v1; tune later.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pandas as pd

from app.config import get_settings
from app.options.history_store import IVBaseline


@dataclass
class DetectionResult:
    flagged: pd.DataFrame
    contracts_scanned: int
    reasons_counts: dict[str, int]


def _score(reasons: Iterable[str]) -> float:
    count = len(list(reasons))
    return min(count / 4.0, 1.0)


def detect(
    contracts: pd.DataFrame,
    *,
    iv_baseline: IVBaseline | None = None,
    avg_volume_by_contract: dict[str, float] | None = None,
    complete_chain: bool = True,
) -> DetectionResult:
    """Flag unusual contracts.

    Args:
        contracts: one row per contract (columns: ticker, contract_symbol, side,
            strike, expiration, volume, open_interest, iv, spot_price, ...).
        iv_baseline: rolling mean/std from `compute_iv_baseline`. If None or
            `have_baseline=False`, the IV-spike trigger is skipped.
        avg_volume_by_contract: historical 30d avg volume per contract_symbol,
            used for the large-print trigger. If None, that trigger is skipped.

    Returns a `DetectionResult` where `flagged` has extra columns:
        `unusual_reasons` (list[str]), `score` (float [0,1]), `vol_oi_ratio`,
        `iv_z` (when baseline available).
    """
    settings = get_settings()
    if contracts.empty:
        return DetectionResult(flagged=pd.DataFrame(), contracts_scanned=0, reasons_counts={})

    df = contracts.copy()

    legacy = df.get("legacy_counts", pd.Series(False, index=df.index))
    for field in ("volume", "open_interest"):
        counts = df[field].astype("Int64")
        df[field] = counts.mask(legacy & counts.eq(0))
    volume = df["volume"]
    oi = df["open_interest"]
    df["vol_oi_ratio"] = volume / oi.where(oi > 0)
    sweep_hit = (
        (df["vol_oi_ratio"] > settings.unusual_vol_oi_ratio)
        & (volume > settings.unusual_min_volume)
    ).fillna(False)

    # --- IV z-score (gated on baseline) ---
    iv_hit = pd.Series(False, index=df.index)
    if iv_baseline is not None and iv_baseline.have_baseline and iv_baseline.std > 0:
        df["iv_z"] = df.apply(
            lambda r: (
                (float(r["iv"]) - iv_baseline.mean) / iv_baseline.std
                if r.get("iv") is not None and pd.notna(r["iv"])
                else None
            ),
            axis=1,
        )
        iv_hit = df["iv_z"].fillna(0).abs() > settings.unusual_iv_z_sigma
    else:
        df["iv_z"] = None

    # --- put/call volume skew (one value per ticker) ---
    pc_hit = pd.Series(False, index=df.index)
    for _, sub in df.groupby("ticker"):
        if not complete_chain or sub["volume"].isna().any() or set(sub["side"]) != {"call", "put"}:
            continue
        call_vol = float(sub[sub["side"] == "call"]["volume"].sum())
        put_vol = float(sub[sub["side"] == "put"]["volume"].sum())
        if call_vol <= 0:
            continue
        pc = put_vol / call_vol
        skewed = (
            pc > settings.unusual_pc_ratio_upper or pc < settings.unusual_pc_ratio_lower
        )
        if skewed:
            pc_hit.loc[sub.index] = True

    # --- large print vs 30d avg ---
    large_hit = pd.Series(False, index=df.index)
    if avg_volume_by_contract:
        def _is_large(r: pd.Series) -> bool:
            avg = avg_volume_by_contract.get(str(r.get("contract_symbol", "")), 0.0)
            if avg <= 0 or pd.isna(r["volume"]):
                return False
            return float(r["volume"]) > settings.unusual_single_contract_multiple * avg
        large_hit = df.apply(_is_large, axis=1)

    # --- compose reasons + score ---
    reasons_col: list[list[str]] = []
    for i in df.index:
        rr: list[str] = []
        if bool(sweep_hit.get(i, False)):
            rr.append("sweep_vol_oi")
        if bool(iv_hit.get(i, False)):
            rr.append("iv_spike")
        if bool(pc_hit.get(i, False)):
            rr.append("pc_skew")
        if bool(large_hit.get(i, False)):
            rr.append("large_print")
        reasons_col.append(rr)

    df["unusual_reasons"] = reasons_col
    df["score"] = [_score(rr) for rr in reasons_col]
    flagged = df[df["score"] > 0].copy()

    reasons_counts: dict[str, int] = {}
    for rr in reasons_col:
        for name in rr:
            reasons_counts[name] = reasons_counts.get(name, 0) + 1

    return DetectionResult(
        flagged=flagged.reset_index(drop=True),
        contracts_scanned=len(df),
        reasons_counts=reasons_counts,
    )
