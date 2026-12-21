"""Calculation functions extracted unchanged from the supplied kod_last.py."""

import os
import numpy as np
import pandas as pd

CODE_ALIASES = {"4111": "4100"}

def _norm_code(c):
    """Normalise a COICOP code: '01111', 1111, '1111.0', "'01111" -> '1111'."""
    s = str(c).strip().lstrip("'").strip()
    if s.endswith(".0"):
        s = s[:-2]
    if s.isdigit():
        s = str(int(s))
    return s

_TR_TO_ASCII = str.maketrans({
    "\u0131": "i", "\u0130": "I", "\u011f": "g", "\u011e": "G",
    "\u00fc": "u", "\u00dc": "U", "\u015f": "s", "\u015e": "S",
    "\u00f6": "o", "\u00d6": "O", "\u00e7": "c", "\u00c7": "C",
})

def to_english(name):
    """Translate a Turkish group label to English (keyword based, robust)."""
    s = str(name).translate(_TR_TO_ASCII).lower()
    if "hizmet" in s:
        return "Services"
    if "enerji" in s:
        return "Energy"
    if "gida" in s:
        return "Food & Non-Alcoholic Beverages"
    if "alkol" in s:
        return "Alcohol, Tobacco & Gold"
    if "temel" in s:
        return "Core Goods"
    return str(name).strip()

def _value_at_december(obj, years_back):
    """For each date in year y, return the value at December of year y-years_back."""
    idx = obj.index
    target = pd.to_datetime(["{}-12-01".format(y - years_back) for y in idx.year])
    out = obj.reindex(target)
    out.index = idx
    return out

def prepare_price_data(raw_path, output_path, sheet_name="Sheet1", max_gap=3):
    """
    Reads the TUIK price file (yil, ay, category codes..., tufe).
    - zero index values -> NaN (category not yet / no longer in the basket)
    - drops categories with more than 50% missing observations
    - fills only SHORT INTERIOR gaps (<= max_gap months) by linear interpolation.
      Leading/trailing NaNs are left as NaN so a category entering or leaving
      the basket never produces artificial 0% or spike readings.
    """
    df = pd.read_excel(raw_path, sheet_name=sheet_name, header=0)
    df.columns = ["yil", "ay"] + list(df.columns[2:])
    df = df[pd.to_numeric(df["yil"], errors="coerce").notna()].copy()
    df["date"] = pd.to_datetime(
        df["yil"].astype(int).astype(str) + "-" + df["ay"].astype(int).astype(str),
        format="%Y-%m")
    df = df.drop(columns=["yil", "ay"]).set_index("date").sort_index()

    new_cols = []
    for c in df.columns:
        s = _norm_code(c)
        s = CODE_ALIASES.get(s, s)
        new_cols.append("tufe" if s.lower() == "tufe" else s)
    df.columns = new_cols
    df = df.loc[:, ~df.columns.duplicated()]

    df = df.apply(pd.to_numeric, errors="coerce").replace(0, np.nan)

    cats = [c for c in df.columns if c != "tufe"]
    keep = [c for c in cats if df[c].notna().sum() >= 0.5 * len(df)]
    dropped = sorted(set(cats) - set(keep))
    if dropped:
        print("Dropped (>50% missing):", dropped)
    df = df[keep + (["tufe"] if "tufe" in df.columns else [])]

    # Fill only short interior gaps
    for col in keep:
        s = df[col]
        isna = s.isna()
        if not isna.any():
            continue
        run_id = (isna != isna.shift()).cumsum()
        run_len = isna.groupby(run_id).transform("sum")
        interp = s.interpolate(method="linear", limit_area="inside")
        fill_mask = isna & (run_len <= max_gap) & interp.notna()
        df.loc[fill_mask, col] = interp[fill_mask]

    df.index.name = "date"
    df.to_csv(output_path)
    print("Prices ready: {} months x {} categories (+tufe: {})".format(
        df.shape[0], len(keep), "tufe" in df.columns))
    print("  Period: {} -> {}".format(df.index[0].date(), df.index[-1].date()))
    return output_path

def prepare_weights(raw_path, output_path):
    """
    Reads TUIK yearly weights (rows = codes, columns = years, ';'-separated,
    '..' = missing) and expands them to monthly frequency, constant within
    each calendar year. Rows are normalised to sum to 1.
    """
    raw = pd.read_csv(raw_path, sep=";", dtype=str)
    code_col = raw.columns[0]
    raw[code_col] = raw[code_col].map(_norm_code)
    raw = raw.drop_duplicates(subset=code_col).set_index(code_col)
    years = [c for c in raw.columns
             if str(c).strip().isdigit() and len(str(c).strip()) == 4]
    raw = raw[years].apply(
        lambda col: pd.to_numeric(col.str.replace(",", ".", regex=False),
                                  errors="coerce"))
    w_year = raw.T
    w_year.index = [int(y) for y in years]

    months = pd.date_range("{}-01-01".format(min(w_year.index)),
                           "{}-12-01".format(max(w_year.index)), freq="MS")
    w_month = w_year.loc[list(months.year)].copy()
    w_month.index = months
    row_sums = w_month.sum(axis=1).replace(0, np.nan)
    w_month = w_month.div(row_sums, axis=0)
    w_month.index.name = "date"
    w_month.to_csv(output_path)
    print("Weights ready: {} months x {} categories ({}-{})".format(
        w_month.shape[0], w_month.shape[1], min(w_year.index), max(w_year.index)))
    return output_path

def load_category_mapping(mapping_path):
    """Returns {English group name: [normalised codes]} and warns on overlaps."""
    df = pd.read_excel(mapping_path, header=0)
    mapping = {}
    for col in df.columns:
        codes = [_norm_code(c) for c in df[col].dropna().tolist()]
        codes = [c for c in codes if c and c.lower() != "nan"]
        if codes:
            mapping[to_english(col)] = list(dict.fromkeys(codes))
    seen = {}
    for g, codes in mapping.items():
        for c in codes:
            if c in seen:
                print("  WARNING: code {} is in both '{}' and '{}'".format(c, seen[c], g))
            seen[c] = g
    print("Groups loaded:", list(mapping.keys()))
    return mapping

def load_data(price_path, weights_path):
    prices = pd.read_csv(price_path, index_col="date", parse_dates=True).sort_index()
    prices.columns = [str(c) for c in prices.columns]
    prices = prices.apply(pd.to_numeric, errors="coerce")
    tufe = prices["tufe"].copy() if "tufe" in prices.columns else None

    weights = pd.read_csv(weights_path, index_col="date", parse_dates=True).sort_index()
    weights.columns = [str(c) for c in weights.columns]
    # Months after the last weight year (e.g. 2025) inherit the last available weights
    weights = weights.reindex(prices.index, method="ffill")

    cats = [c for c in prices.columns if c != "tufe"]
    common = [c for c in cats if c in weights.columns]
    no_weight = sorted(set(cats) - set(common))
    if no_weight:
        print("  Categories with prices but no weight (dropped):", no_weight)
    print("  Matched categories (price & weight): {}".format(len(common)))

    prices = prices[common].copy()
    weights = weights[common].copy()
    weights = weights.div(weights.sum(axis=1), axis=0)
    if tufe is not None:
        prices["tufe"] = tufe
    return prices, weights

def compute_monthly_inflation(prices):
    """Month-on-month % change per category (no forward-filling of gaps)."""
    cat = prices.drop(columns=["tufe"], errors="ignore")
    infl = (cat / cat.shift(1) - 1) * 100
    return infl.dropna(how="all")

def rolling_ar1_residuals(inflation, window=120, min_obs=20):
    """
    For each category: fit AR(1) on months [t-window, t-1], then take the
    one-step-ahead residual at t. Returns (residuals, rho_hat).
    """
    dates = inflation.index
    T = len(dates)
    residuals = pd.DataFrame(np.nan, index=dates, columns=inflation.columns)
    rho_hat = pd.DataFrame(np.nan, index=dates, columns=inflation.columns)

    for col in inflation.columns:
        y = inflation[col].values.astype(float)
        res_col = np.full(T, np.nan)
        rho_col = np.full(T, np.nan)
        for t in range(window, T):
            if np.isnan(y[t]) or np.isnan(y[t - 1]):
                continue
            y_win = y[t - window:t]
            x_l, y_c = y_win[:-1], y_win[1:]
            m = ~(np.isnan(x_l) | np.isnan(y_c))
            if m.sum() < min_obs:
                continue
            x_l, y_c = x_l[m], y_c[m]
            xm, ym = x_l.mean(), y_c.mean()
            sxx = ((x_l - xm) ** 2).sum()
            if sxx == 0:
                continue
            rho = ((x_l - xm) * (y_c - ym)).sum() / sxx
            mu = ym - rho * xm
            res_col[t] = y[t] - mu - rho * y[t - 1]
            rho_col[t] = rho
        residuals[col] = res_col
        rho_hat[col] = rho_col
    return residuals, rho_hat

def compute_momentum_signals(residuals, k=3):
    """
    M+ = 1 if the last k residuals are all > 0, M- = 1 if all < 0.
    NaN where the category does not yet have k valid residuals (so it is
    excluded from the shares instead of counted as 'no momentum').
    """
    valid = residuals.notna().astype(float)
    pos = (residuals > 0).astype(float)
    neg = (residuals < 0).astype(float)
    has_k = valid.rolling(k, min_periods=k).sum() == k
    M_pos = (pos.rolling(k, min_periods=k).sum() == k).astype(float).where(has_k)
    M_neg = (neg.rolling(k, min_periods=k).sum() == k).astype(float).where(has_k)
    return M_pos, M_neg

def compute_weighted_shares(M_pos, M_neg, weights):
    """
    S+_t = sum_i w_it M+_it, S-_t = sum_i w_it M-_it, with weights normalised
    over categories that have a valid momentum signal at t.
    Months where no category is valid return NaN (not a fake 0).
    """
    idx = M_pos.index.intersection(weights.index)
    cols = [c for c in M_pos.columns if c in weights.columns]
    Mp, Mn = M_pos.loc[idx, cols], M_neg.loc[idx, cols]
    w = weights.loc[idx, cols]
    w = w.where(Mp.notna() & w.notna() & (w > 0))
    w = w.div(w.sum(axis=1), axis=0)
    S_pos = (w * Mp).sum(axis=1, min_count=1)
    S_neg = (w * Mn).sum(axis=1, min_count=1)
    return S_pos, S_neg

def compute_ism_index(S_pos, S_neg):
    return (S_pos - S_neg).rename("ISM_Index")

def compute_headline_yoy(prices):
    if "tufe" not in prices.columns:
        print("Warning: 'tufe' column not found.")
        return pd.Series(dtype=float, name="Headline_CPI_12m")
    tufe = prices["tufe"]
    return ((tufe / tufe.shift(12) - 1) * 100).rename("Headline_CPI_12m")

def print_diagnostics(residuals, M_pos, M_neg, ism):
    n_valid = M_pos.notna().sum().sum()
    print("=" * 60)
    print(" TURKISH ISM INDEX - DIAGNOSTICS")
    print("=" * 60)
    print(" First residual        : {}".format(
        residuals.dropna(how="all").index[0].date()))
    print(" First ISM reading     : {}".format(ism.first_valid_index().date()))
    print(" Last ISM reading      : {}".format(ism.last_valid_index().date()))
    print(" Categories            : {}".format(residuals.shape[1]))
    print(" Share of k-pos runs   : {:.1f}%".format(M_pos.sum().sum() / n_valid * 100))
    print(" Share of k-neg runs   : {:.1f}%".format(M_neg.sum().sum() / n_valid * 100))
    print(" ISM mean / std        : {:.4f} / {:.4f}".format(ism.mean(), ism.std()))
    print(" ISM min / max         : {:.4f} / {:.4f}".format(ism.min(), ism.max()))
    last = ism.last_valid_index()
    print(" Latest ISM ({})   : {:+.4f}".format(last.strftime("%Y-%m"), ism[last]))
    print("=" * 60)

def build_turkish_ism(price_path, weights_path, window=120, k=3):
    print("Step 1/5 Loading data...")
    prices, weights = load_data(price_path, weights_path)
    print("Step 2/5 Monthly inflation...")
    inflation = compute_monthly_inflation(prices)
    print("Step 3/5 Rolling AR(1) residuals (window={})...".format(window))
    residuals, rho_hat = rolling_ar1_residuals(inflation, window=window)
    print("Step 4/5 Momentum signals (k={})...".format(k))
    M_pos, M_neg = compute_momentum_signals(residuals, k=k)
    print("Step 5/5 Weighted shares and ISM...")
    S_pos, S_neg = compute_weighted_shares(M_pos, M_neg, weights)
    ism = compute_ism_index(S_pos, S_neg)
    headline = compute_headline_yoy(prices)
    print_diagnostics(residuals, M_pos, M_neg, ism)
    return dict(prices=prices, weights=weights, inflation=inflation,
                residuals=residuals, rho_hat=rho_hat, M_pos=M_pos, M_neg=M_neg,
                S_pos=S_pos, S_neg=S_neg, ISM=ism, headline=headline)

def export_results(res, path):
    df = pd.DataFrame({"ISM_INDEX": res["ISM"], "S_pos": res["S_pos"],
                       "S_neg": res["S_neg"], "Headline_CPI_12m": res["headline"]})
    df.index.name = "date"
    df.to_csv(path)
    print("Saved:", path)

def _matched(codes, available):
    avail = set(available)
    return [c for c in codes if c in avail]

def compute_ism_by_group(residuals, weights, mapping, k=3):
    M_pos, M_neg = compute_momentum_signals(residuals, k=k)
    out = {}
    for g, codes in mapping.items():
        cols = _matched(codes, residuals.columns)
        print("  {:<32s}: {}/{} categories matched".format(g, len(cols), len(codes)))
        if not cols:
            continue
        S_p, S_n = compute_weighted_shares(M_pos[cols], M_neg[cols], weights[cols])
        out[g] = compute_ism_index(S_p, S_n)
    return pd.DataFrame(out)

def compute_ism_leave_one_out(residuals, weights, mapping, k=3):
    M_pos, M_neg = compute_momentum_signals(residuals, k=k)
    S_p, S_n = compute_weighted_shares(M_pos, M_neg, weights)
    out = {"Full": compute_ism_index(S_p, S_n)}
    for g, codes in mapping.items():
        drop = set(_matched(codes, residuals.columns))
        keep = [c for c in residuals.columns if c not in drop]
        S_p, S_n = compute_weighted_shares(M_pos[keep], M_neg[keep], weights[keep])
        out["Excl. " + g] = compute_ism_index(S_p, S_n)
        print("  Excl. {:<26s}: {} categories removed".format(g, len(drop)))
    return pd.DataFrame(out)
