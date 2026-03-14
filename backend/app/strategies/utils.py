import pandas as pd


def normalize_ohlcv(data: pd.DataFrame) -> pd.DataFrame:
    if data.empty:
        return data
    df = data.copy()
    rename_map = {}
    for col in df.columns:
        lc = col.lower()
        if lc in {"open", "high", "low", "close", "volume"}:
            rename_map[col] = lc
    df = df.rename(columns=rename_map)
    return df
