"""Each-way test. Rules in PREREG_EACH_WAY.md.  Usage: python test_each_way.py raceform.csv race_names.csv"""
import re
import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

RNG = np.random.default_rng(1)


def parse_sp(x):
    x = str(x).strip().lower()
    if x.startswith(("evens", "evs")):
        return 2.0
    m = re.match(r"(\d+)\s*/\s*(\d+)", x)
    return 1 + int(m[1]) / int(m[2]) if m else np.nan


def terms(n, hcp, all_fifth=False):
    """(places paid, fraction of win odds)."""
    if n < 5:
        return 0, 0.0
    if n < 8:
        return 2, 0.25
    if hcp and n >= 16:
        k, f = 4, 0.25
    elif hcp and n >= 12:
        k, f = 3, 0.25
    else:
        k, f = 3, 0.2
    return k, (0.2 if all_fifth else f)


def place_probs(q, lam, tau, k):
    """P(finish in first k) per runner: Harville with discounted strengths for 2nd (lam) and 3rd/4th (tau)."""
    n = len(q)
    b = q ** lam
    g = q ** tau
    off = 1.0 - np.eye(n)
    # second[i, j] = P(i wins, j second)
    second = q[:, None] * (b[None, :] / (b.sum() - b)[:, None]) * off
    total = q + second.sum(0)
    if k >= 3:
        rest = g.sum() - g[:, None] - g[None, :]
        np.fill_diagonal(rest, 1.0)
        a = second / rest                              # [i, j]
        third_total = g * (a.sum() - a.sum(1) - a.sum(0))   # l not in {i, j}; diagonal of a is 0
        total = total + third_total
    if k >= 4:
        third = a[:, :, None] * g[None, None, :]       # [i, j, l]
        i = np.arange(n)
        third[i, :, i] = 0.0
        third[:, i, i] = 0.0
        rest4 = g.sum() - g[:, None, None] - g[None, :, None] - g[None, None, :]
        rest4[rest4 <= 1e-12] = 1.0
        c = third / rest4
        total = total + g * (c.sum() - c.sum((1, 2)) - c.sum((0, 2)) - c.sum((0, 1)))
    return total


def boot(x, days, b=2000):
    s = pd.DataFrame({"x": x, "d": days}).groupby("d")["x"].agg(["sum", "size"]).to_numpy()
    pick = RNG.integers(0, len(s), (b, len(s)))
    m = s[pick, 0].sum(1) / s[pick, 1].sum(1)
    return x.mean(), np.quantile(m, 0.025), np.quantile(m, 0.975)


def line(label, ret, days):
    if len(ret) < 30:
        print(f"  {label}: only {len(ret)} bets")
        return
    r, lo, hi = boot(ret, days)
    print(f"  {label}: n={len(ret)} ROI={r:+.2%} CI {lo:+.2%} to {hi:+.2%}")


def load(path, names):
    d = pd.read_csv(path, dtype=str).merge(pd.read_csv(names, dtype=str), on="id", how="inner")
    d = d[d["date"] >= "2021-01-01"]
    suffix = d["course"].str.findall(r"\(([A-Z]{2,3})\)").str.join("")
    d = d[suffix.isin(["", "IRE", "AW"])].copy()
    d["rid"] = d["date"] + "_" + d["race_id"]
    d = d.drop_duplicates(["rid", "horse"])
    d["sp_dec"] = d["sp"].map(parse_sp)
    d["pos_n"] = pd.to_numeric(d["pos"], errors="coerce")
    d["hcp"] = d["race_name"].fillna("").str.contains(r"handicap|nursery|h'cap", case=False)
    g = d.groupby("rid")
    d["n"] = g["horse"].transform("size")
    ran = pd.to_numeric(d["ran"], errors="coerce")
    ok = (g["pos_n"].transform(lambda s: (s == 1).sum()) == 1) & \
         (g["sp_dec"].transform("count") == d["n"]) & (ran == d["n"]) & (d["n"] >= 5)
    print(f"runners kept {ok.sum()} of {len(d)}; handicap share {d.loc[ok, 'hcp'].mean():.1%}")
    return d[ok].sort_values(["date", "rid", "horse"]).reset_index(drop=True)


def main():
    d = load(sys.argv[1], sys.argv[2])
    train = (d["date"] < "2024-01-01").to_numpy()
    starts = np.r_[0, np.flatnonzero(d["rid"].to_numpy()[1:] != d["rid"].to_numpy()[:-1]) + 1, len(d)]
    races = [slice(a, b) for a, b in zip(starts[:-1], starts[1:])]
    sp, pos = d["sp_dec"].to_numpy(), d["pos_n"].fillna(999).to_numpy()
    inv = 1.0 / sp

    def nll_win(a):
        out = 0.0
        for s in races:
            if not train[s.start]:
                continue
            p = inv[s] ** a
            out -= np.log(p[pos[s] == 1][0] / p.sum())
        return out

    a = minimize_scalar(nll_win, bounds=(0.7, 1.6), method="bounded").x
    q = np.empty(len(d))
    for s in races:
        p = inv[s] ** a
        q[s] = p / p.sum()

    def nll_pos(e, place):
        out = 0.0
        for s in races:
            if not train[s.start]:
                continue
            ps, v = pos[s], q[s] ** e
            hit = ps == place
            before = ps < place
            if hit.sum() != 1 or before.sum() != place - 1:
                continue
            out -= np.log(v[hit][0] / v[~before].sum())
        return out

    lam = minimize_scalar(nll_pos, args=(2,), bounds=(0.4, 1.3), method="bounded").x
    tau = minimize_scalar(nll_pos, args=(3,), bounds=(0.3, 1.3), method="bounded").x
    print(f"fitted on 2021-23: win power {a:.3f}, 2nd discount {lam:.3f}, 3rd discount {tau:.3f}")

    days = d["date"].to_numpy()
    for all_fifth in (False, True):
        ev = np.empty(len(d))
        ret = np.empty(len(d))
        pp = np.empty(len(d))
        hit = np.empty(len(d))
        for s in races:
            n = s.stop - s.start
            k, f = terms(n, d["hcp"].iat[s.start], all_fifth)
            p = place_probs(q[s], lam, tau, k)
            ps = pos[s]
            # dead heat: horses sharing a finishing position split the paying slots left
            share = np.zeros(n)
            for v in np.unique(ps[ps <= k]):
                tied = ps == v
                share[tied] = min(1.0, (k - v + 1) / tied.sum())
            place_odds = 1 + (sp[s] - 1) * f
            ev[s] = 0.5 * (q[s] * sp[s] - 1) + 0.5 * (p * place_odds - 1)
            ret[s] = 0.5 * np.where(ps == 1, sp[s] - 1, -1.0) + 0.5 * (share * place_odds - 1)
            pp[s], hit[s] = p, share
        label = "ALL 1/5 (secondary)" if all_fifth else "STANDARD TERMS"
        print(f"\n=== {label} ===")
        for name, m in (("2021-23 (fit)", train), ("2024-25 (TEST)", ~train)):
            print(f" {name}: races {sum(1 for s in races if m[s.start])}")
            print(f"  place probability predicted {pp[m].mean():.4f}, happened {hit[m].mean():.4f}")
            line("every runner each-way", ret[m], days[m])
            for t in (0.0, 0.02, 0.05, 0.10):
                sel = m & (ev > t)
                tag = "  <-- PRIMARY" if (not all_fifth and t == 0.0 and name.startswith("2024")) else ""
                line(f"expected value > {t:.2f}{tag}", ret[sel], days[sel])
                if tag and sel.sum():
                    x = d[sel]
                    print(f"   primary bets: avg odds {sp[sel].mean():.1f}, median field {x['n'].median():.0f}, "
                          f"handicap share {x['hcp'].mean():.0%}, predicted value {ev[sel].mean():+.1%}")
        if not all_fifth:
            d["ret"], d["ev"] = ret, ev

    print("\n=== plain table (secondary): race type x field x price rank; chosen on 2021-23 ===")
    d["rank"] = d.groupby("rid")["sp_dec"].rank(method="min").clip(upper=5).astype(int)
    d["fld"] = pd.cut(d["n"], [4, 7, 8, 11, 15, 99], labels=["5-7", "8", "9-11", "12-15", "16+"]).astype(str)
    cell = d[train].groupby(["hcp", "fld", "rank"])["ret"].agg(["mean", "size"])
    best = cell[(cell["size"] >= 300)].sort_values("mean", ascending=False).head(5)
    te = d[~train]
    for key, row in best.iterrows():
        m = (te["hcp"] == key[0]) & (te["fld"] == key[1]) & (te["rank"] == key[2])
        print(f" hcp={key[0]} field={key[1]} price rank={key[2]}: 2021-23 ROI {row['mean']:+.2%} (n={int(row['size'])})")
        line("  2024-25", te.loc[m, "ret"].to_numpy(), te.loc[m, "date"].to_numpy())


if __name__ == "__main__":
    main()
