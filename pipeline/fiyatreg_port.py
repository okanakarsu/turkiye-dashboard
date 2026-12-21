
"""Python port of FiyatReg.do (Akarsu & Aktug, supply/demand-driven retail inflation, Shapiro method).
Per sector i:  ln Q_t and ln(100 P_t) each regressed on L1-12 lnP, L1-12 lnQ, trend (Stata %tm), trend^2 (OLS).
Label: demand if residual signs match, supply if opposite. With band=0.1 a month counts only if BOTH
|residuals| exceed band*SD (sector SD of residuals), else ambiguous.
Sector monthly inflation = pct change of P; component running product over 12 months, computed within sector;
aggregate = weighted mean across 7 sectors with yearly weights (Stata: collapse (mean) [fweight=floor(w*10000)])."""
import numpy as np, pandas as pd
SECTORS = ["Computer","Equipment","Food","Fuel","Internet","Pharma","Textile"]
def stata_tm(per): return (per.year - 1960) * 12 + (per.month - 1)
def _resid(y, X):
    ok = ~np.isnan(X).any(1) & ~np.isnan(y)
    b, *_ = np.linalg.lstsq(X[ok], y[ok], rcond=None)
    r = np.full(len(y), np.nan); r[ok] = y[ok] - X[ok] @ b; return r
def sector_labels(P, Q, lags=12, trend=True, band=0.0):
    """P, Q: Series indexed by monthly Period (one sector). Returns DataFrame with residuals and label."""
    lp, lq = np.log(P*100), np.log(Q)
    cols = [lp.shift(j) for j in range(1,lags+1)] + [lq.shift(j) for j in range(1,lags+1)]
    X = pd.concat(cols, axis=1).values
    tm = stata_tm(P.index).astype(float)
    X = np.column_stack([X, np.ones(len(P))] + ([tm, tm**2] if trend else []))
    eq, ep = _resid(lq.values, X), _resid(lp.values, X)
    df = pd.DataFrame({"e_p": ep, "e_q": eq}, index=P.index).dropna()
    sp, sq = band*np.std(df.e_p, ddof=1), band*np.std(df.e_q, ddof=1)
    sup = ((df.e_p < -sp) & (df.e_q > sq)) | ((df.e_p > sp) & (df.e_q < -sq))
    dem = ((df.e_p > sp) & (df.e_q > sq)) | ((df.e_p < -sp) & (df.e_q < -sq))
    df["label"] = np.where(sup, "SUP", np.where(dem, "DEM", "AMG"))
    return df
def decompose(panel, weights, lags=12, trend=True, band=0.0, sectors=SECTORS):
    """panel: long DataFrame with columns SEKTOR, p (Period), Fiyat, Hacim. weights: DataFrame Year x SEKTOR."""
    rows = []
    for s in sectors:
        g = panel[panel.SEKTOR==s].set_index("p").sort_index()
        lab = sector_labels(g.Fiyat, g.Hacim, lags, trend, band)
        infl = g.Fiyat.pct_change()*100
        out = pd.DataFrame(index=lab.index)
        for k in ["SUP","DEM","AMG"]:
            m = (lab.label==k).astype(float) * infl.loc[lab.index] / 100 + 1
            out[k+"monthly"] = (m-1)*100
            out[k+"yearly"] = (m.rolling(12).apply(np.prod, raw=True) - 1) * 100
        out["SEKTOR"] = s; out["w"] = [np.floor(weights.loc[p.year, s]*10000) for p in out.index]
        rows.append(out)
    L = pd.concat(rows).reset_index().rename(columns={"index":"p"})
    agg = L.dropna(subset=["SUPyearly"]).groupby("p").apply(lambda g: pd.Series({c: np.average(g[c], weights=g.w) for c in
            ["SUPyearly","DEMyearly","AMGyearly","SUPmonthly","DEMmonthly","AMGmonthly"]}))
    return agg, L
