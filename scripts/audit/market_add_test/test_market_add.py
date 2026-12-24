"""First test: does a form model add information to the market price? Rules in PREREG.md.

Usage: python test_market_add.py raceform.csv bsp_dir
"""
import pathlib
import re
import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize

RNG = np.random.default_rng(1)


def norm(s):
    return s.fillna("").str.replace(r"\([^)]*\)", "", regex=True).str.lower().str.replace(r"[^a-z0-9]", "", regex=True)


def parse_sp(x):
    x = str(x).strip().lower()
    if x.startswith(("evens", "evs")):
        return 2.0
    m = re.match(r"(\d+)\s*/\s*(\d+)", x)
    return 1 + int(m[1]) / int(m[2]) if m else np.nan


def parse_dist(x):
    s = str(x).replace("½", ".5").replace("¼", ".25").replace("¾", ".75")
    m = re.match(r"(?:(\d+)m)?\s*(?:([\d.]+)f)?", s)
    v = (float(m[1] or 0) * 8 + float(m[2] or 0)) if m else 0
    return v or np.nan


def num(s):
    return pd.to_numeric(s, errors="coerce")


def load(path):
    d = pd.read_csv(path, dtype=str)
    d["date"] = pd.to_datetime(d["date"])
    d["rid"] = d["date"].dt.strftime("%Y%m%d") + "_" + d["race_id"]
    d["h"] = norm(d["horse"]) + d["horse"].str.extract(r"(\([A-Z]+\))", expand=False).fillna("")
    d["hn"] = norm(d["horse"])
    d = d.drop_duplicates(["rid", "h"]).sort_values(["date", "rid", "h"]).reset_index(drop=True)
    d["field"] = d.groupby("rid")["h"].transform("size")
    pos = num(d["pos"])
    d["won"] = (pos == 1).astype(float)
    d["placed"] = (pos <= 3).astype(float)
    d["npos"] = ((pos - 1) / (d["field"] - 1).clip(lower=1)).clip(0, 1).fillna(1.0)
    d["btn_n"] = num(d["btn"]).clip(0, 60)
    d["rpr_n"], d["ts_n"], d["or_n"] = num(d["rpr"]), num(d["ts"]), num(d["or_rating"])
    wgt = d["wgt"].str.extract(r"(\d+)-(\d+)").astype(float)
    d["lbs"] = wgt[0] * 14 + wgt[1]
    d["dist_f"] = d["dist"].map(parse_dist)
    d["going_g"] = d["going"].fillna("").str.split().str[0]
    d["cls"] = num(d["class_raw"].str.extract(r"(\d)", expand=False))
    d["draw_rel"] = num(d["draw"]) / d["field"]
    d["age_n"] = num(d["age"])
    d["sp_dec"] = d["sp"].map(parse_sp)
    return d


def prior_stats(d, keys, col="won", prior=0.10, k=20):
    """Shrunk rate from strictly earlier dates only (same-day runs excluded)."""
    day = d.groupby(keys + ["date"], dropna=False)[col].agg(["sum", "size"])
    cum = day.groupby(level=list(range(len(keys))), dropna=False).cumsum() - day
    rate = (cum["sum"] + k * prior) / (cum["size"] + k)
    idx = pd.MultiIndex.from_frame(d[keys + ["date"]])
    return rate.reindex(idx).to_numpy(), cum["size"].reindex(idx).to_numpy()


def features(d):
    g = d.groupby("h", sort=False)  # rows are in date order, one run per horse per day
    f = pd.DataFrame(index=d.index)
    f["days_off"] = (d["date"] - g["date"].shift()).dt.days.clip(upper=700)
    f["debut"] = f["days_off"].isna().astype(float)
    for col in ["npos", "btn_n", "rpr_n", "ts_n"]:
        lags = pd.concat([g[col].shift(i) for i in (1, 2, 3)], axis=1)
        f[col + "_last"] = lags.iloc[:, 0]
        f[col + "_mean3"] = lags.mean(axis=1)
        if col in ("rpr_n", "ts_n"):
            f[col + "_best3"] = lags.max(axis=1)
    f["or_now"] = d["or_n"]
    f["or_change"] = d["or_n"] - g["or_n"].shift()
    f["rpr_minus_or"] = f["rpr_n_last"] - d["or_n"]
    f["lbs"] = d["lbs"]
    f["lbs_change"] = d["lbs"] - g["lbs"].shift()
    f["age"] = d["age_n"]
    f["draw_rel"] = d["draw_rel"]
    f["dist_change"] = d["dist_f"] - g["dist_f"].shift()
    f["class_change"] = d["cls"] - g["cls"].shift()
    f["jockey_change"] = (d["jockey"] != g["jockey"].shift()).astype(float)
    f["new_trainer"] = ((d["trainer"] != g["trainer"].shift()) & (f["debut"] == 0)).astype(float)
    d = d.assign(dist_band=(d["dist_f"] / 2).round(), pair=d["trainer"] + "|" + d["jockey"])
    d["month"] = d["date"].dt.year * 12 + d["date"].dt.month
    for name, keys, col, prior in [
        ("horse_win", ["h"], "won", 0.10), ("horse_place", ["h"], "placed", 0.30),
        ("course", ["h", "course"], "won", 0.10), ("dist", ["h", "dist_band"], "won", 0.10),
        ("going", ["h", "going_g"], "won", 0.10), ("trainer", ["trainer"], "won", 0.10),
        ("jockey", ["jockey"], "won", 0.10), ("pair", ["pair"], "won", 0.10),
        ("trainer_course", ["trainer", "course"], "won", 0.10),
        ("trainer_recent", ["trainer", "month"], "won", 0.10),
        ("sire", ["h"], "npos", 0.5),
    ]:
        if name == "sire":
            continue
        f[name + "_rate"], n = prior_stats(d, keys, col, prior)
        if name in ("horse_win", "trainer", "jockey"):
            f[name + "_n"] = np.log1p(np.nan_to_num(n))
    return f


def to_model_matrix(f, rid):
    """Each feature relative to its own race, missing = race average, plus a missing flag."""
    cols = {}
    for c in f.columns:
        x = f[c].astype(float)
        miss = x.isna()
        centred = (x - x.groupby(rid).transform("mean")).fillna(0.0)
        cols[c] = centred
        if 0.02 < miss.mean() < 0.98:
            cols[c + "_miss"] = miss.astype(float)
    return pd.DataFrame(cols)


def softmax_by(z, starts, sizes):
    z = z - np.repeat(np.maximum.reduceat(z, starts), sizes)
    e = np.exp(z)
    return e / np.repeat(np.add.reduceat(e, starts), sizes)


def fit_clogit(X, y, rid, l2=1.0):
    starts = np.flatnonzero(np.r_[True, rid[1:] != rid[:-1]])
    sizes = np.diff(np.r_[starts, len(rid)])

    def loss(w):
        p = softmax_by(X @ w, starts, sizes)
        return -np.log(p[y == 1] + 1e-15).sum() + 0.5 * l2 * w @ w, X.T @ (p - y) + l2 * w

    r = minimize(loss, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B", options={"maxiter": 1000})
    print(f"  fit converged={r.success} races={len(starts)} params={X.shape[1]}")
    return r.x


def predict(X, w, rid):
    starts = np.flatnonzero(np.r_[True, rid[1:] != rid[:-1]])
    return softmax_by(X @ w, starts, np.diff(np.r_[starts, len(rid)]))


def boot(values, days, n=4000):
    """95% interval of sum(values)/count, resampling whole race days."""
    t = pd.DataFrame({"v": values, "d": days}).groupby("d")["v"].agg(["sum", "size"]).to_numpy()
    idx = RNG.integers(0, len(t), (n, len(t)))
    m = t[idx, 0].sum(1) / t[idx, 1].sum(1)
    return t[:, 0].sum() / t[:, 1].sum(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def load_bsp(folder):
    frames = [pd.read_csv(p, usecols=lambda c: c.upper() in ("EVENT_DT", "SELECTION_NAME", "BSP", "WIN_LOSE"),
                          on_bad_lines="skip").rename(columns=str.upper)
              for p in sorted(pathlib.Path(folder).glob("*.csv"))]
    b = pd.concat(frames)
    b["date"] = pd.to_datetime(b["EVENT_DT"].str[:10], format="%d-%m-%Y")
    b["hn"] = norm(b["SELECTION_NAME"].astype(str).str.replace(r"^\d+\.\s*", "", regex=True))
    b["BSP"] = num(b["BSP"])
    return b[b["BSP"] > 1].drop_duplicates(["date", "hn"])[["date", "hn", "BSP", "WIN_LOSE"]]


def run_market(name, d, X1, market_odds, bet=False):
    """Stage 2 on 2023: form score + log market probability. Test on 2024 to mid-2025."""
    e = d.assign(odds=market_odds)
    e = e[e["date"] >= "2023-01-01"]
    ok = e.groupby("rid")["odds"].transform("count").eq(e["field"]) & e.groupby("rid")["won"].transform("sum").eq(1)
    e = e[ok].copy()
    q = 1 / e["odds"]
    e["lm"] = np.log(q / q.groupby(e["rid"]).transform("sum"))
    e["lf"] = np.log(X1.loc[e.index] + 1e-15)
    tr, te = e[e["date"] < "2024-01-01"], e[e["date"] >= "2024-01-01"]
    out = {}
    for label, cols in (("market", ["lm"]), ("form+market", ["lm", "lf"])):
        w = fit_clogit(tr[cols].to_numpy(), tr["won"].to_numpy(), tr["rid"].to_numpy(), l2=0.01)
        out[label] = predict(te[cols].to_numpy(), w, te["rid"].to_numpy())
        print(f"  {label} weights on {cols}: {np.round(w, 3)}")
    won = te["won"].to_numpy() == 1
    print(f"\n=== {name}: test races {won.sum()} ({te['date'].min():%Y-%m-%d} to {te['date'].max():%Y-%m-%d}) ===")
    for label, p in out.items():
        print(f"  log-likelihood per race, {label}: {np.log(p[won]).mean():.5f}")
    diff = np.log(out["form+market"][won]) - np.log(out["market"][won])
    print("  form+market minus market: %.5f  95%% CI %.5f to %.5f" % boot(diff, te["date"].to_numpy()[won]))
    if bet:
        odds = te["odds"].to_numpy()
        for com in (0.05, 0.02):
            for label, p in out.items():
                edge = p * (1 + (odds - 1) * (1 - com)) - 1
                for thr in (0.0, 0.05, 0.10, 0.20):
                    m = edge > thr
                    if m.sum() < 30:
                        print(f"  bets {label} edge>{thr:.2f} com={com:.0%}: only {m.sum()} bets")
                        continue
                    ret = np.where(won[m], (odds[m] - 1) * (1 - com), -1.0)
                    r, lo, hi = boot(ret, te["date"].to_numpy()[m])
                    tag = "  <-- PRIMARY" if (label == "form+market" and com == 0.05 and thr == 0.05) else ""
                    print(f"  bets {label} edge>{thr:.2f} com={com:.0%}: n={m.sum()} avg odds={odds[m].mean():.1f} "
                          f"ROI={r:+.2%} CI {lo:+.2%} to {hi:+.2%}{tag}")


def main():
    d = load(sys.argv[1])
    print("rows", len(d), "span", d["date"].min().date(), d["date"].max().date())
    f = features(d)
    # GB and IRE: courses with no country suffix, or (IRE) / all-weather markers.
    suffix = d["course"].str.findall(r"\(([A-Z]{2,3})\)").str.join("")
    home = suffix.isin(["", "IRE", "AW"])
    one_winner = d.groupby("rid")["won"].transform("sum").eq(1)
    keep = home & one_winner
    d, f = d[keep], f[keep]
    X = to_model_matrix(f, d["rid"])
    fit = (d["date"] >= "2021-01-01") & (d["date"] < "2023-01-01")
    sd = X[fit].std().replace(0, 1)
    X = (X / sd).clip(-8, 8)
    print("\nstage 1 (form only), fit 2021-2022")
    w = fit_clogit(X[fit].to_numpy(), d.loc[fit, "won"].to_numpy(), d.loc[fit, "rid"].to_numpy(), l2=5.0)
    p1 = pd.Series(predict(X.to_numpy(), w, d["rid"].to_numpy()), index=d.index)
    for label, m in (("fit 2021-22", fit), ("unseen 2023+", d["date"] >= "2023-01-01")):
        top = d[m].assign(p=p1[m]).sort_values("p", ascending=False).drop_duplicates("rid")
        fav = d[m].sort_values("sp_dec").drop_duplicates("rid")
        print(f"  {label}: form model top pick wins {top['won'].mean():.1%}; favourite wins {fav['won'].mean():.1%}")
    print("  largest form weights:", pd.Series(w, index=X.columns).abs().sort_values(ascending=False).head(10).round(2).to_dict())

    b = load_bsp(sys.argv[2])
    merged = d[["date", "hn"]].merge(b, on=["date", "hn"], how="left")
    merged.index = d.index
    inwin = d["date"] >= "2023-01-01"
    matched = merged.loc[inwin, "BSP"].notna()
    agree = (merged.loc[inwin, "WIN_LOSE"][matched] == d.loc[inwin, "won"][matched]).mean()
    print(f"\nBSP match: {matched.mean():.2%} of 2023+ GB/IRE runners; winner flag agrees {agree:.2%}")
    print("\nPRIMARY: market = Betfair SP")
    run_market("Betfair SP", d, p1, merged["BSP"], bet=True)
    print("\nSECONDARY: market = industry SP")
    run_market("Industry SP", d, p1, d["sp_dec"])


if __name__ == "__main__":
    main()
