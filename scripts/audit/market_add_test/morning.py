import sys, pathlib, numpy as np, pandas as pd
sys.path.insert(0, sys.argv[1]); import test_market_add as t
d = t.load(sys.argv[2]); f = t.features(d)
suffix = d["course"].str.findall(r"\(([A-Z]{2,3})\)").str.join("")
keep = suffix.isin(["", "IRE", "AW"]) & d.groupby("rid")["won"].transform("sum").eq(1)
d, f = d[keep], f[keep]
X = t.to_model_matrix(f, d["rid"]); fit = (d["date"] >= "2021-01-01") & (d["date"] < "2023-01-01")
X = (X / X[fit].std().replace(0, 1)).clip(-8, 8)
w = t.fit_clogit(X[fit].to_numpy(), d.loc[fit, "won"].to_numpy(), d.loc[fit, "rid"].to_numpy(), l2=5.0)
p1 = t.predict(X.to_numpy(), w, d["rid"].to_numpy())
cols = ("EVENT_DT", "SELECTION_NAME", "BSP", "MORNINGWAP", "MORNINGTRADEDVOL")
b = pd.concat([pd.read_csv(p, usecols=lambda c: c.upper() in cols, on_bad_lines="skip").rename(columns=str.upper)
               for p in sorted(pathlib.Path(sys.argv[3]).glob("*.csv"))])
b["date"] = pd.to_datetime(b["EVENT_DT"].str[:10], format="%d-%m-%Y")
b["hn"] = t.norm(b["SELECTION_NAME"].astype(str).str.replace(r"^\d+\.\s*", "", regex=True))
for c in ("BSP", "MORNINGWAP", "MORNINGTRADEDVOL"): b[c] = pd.to_numeric(b[c], errors="coerce")
b = b.drop_duplicates(["date", "hn"])[["date", "hn", "BSP", "MORNINGWAP", "MORNINGTRADEDVOL"]]
e = d[["date", "hn", "rid", "won", "field"]].assign(p1=p1).merge(b, on=["date", "hn"], how="left")
e = e[e["date"] >= "2023-01-01"]
good = (e["MORNINGWAP"] > 1) & (e["MORNINGTRADEDVOL"] > 0) & (e["BSP"] > 1)
full = good.groupby(e["rid"]).transform("sum").eq(e["field"])
print("races with every runner morning-priced: %d of %d" % (e[full]["rid"].nunique(), e["rid"].nunique()))
e = e[full].sort_values(["date", "rid"]).copy()
q = 1 / e["MORNINGWAP"]; e["lm"] = np.log(q / q.groupby(e["rid"]).transform("sum")); e["lf"] = np.log(e["p1"] + 1e-15)
tr, te = e[e["date"] < "2024-01-01"], e[e["date"] >= "2024-01-01"]
won = te["won"].to_numpy() == 1; days = te["date"].to_numpy(); odds = te["MORNINGWAP"].to_numpy(); out = {}
for label, c in (("morning", ["lm"]), ("form+morning", ["lm", "lf"])):
    wt = t.fit_clogit(tr[c].to_numpy(), tr["won"].to_numpy(), tr["rid"].to_numpy(), l2=0.01)
    out[label] = t.predict(te[c].to_numpy(), wt, te["rid"].to_numpy()); print(" ", label, "weights", np.round(wt, 3))
print("test races", won.sum())
print("form adds, log-lik per race: %.5f  CI %.5f to %.5f" % t.boot(np.log(out["form+morning"][won]) - np.log(out["morning"][won]), days[won]))
for label, p in out.items():
    for thr in (0.05, 0.10):
        m = p * (1 + (odds - 1) * 0.95) - 1 > thr
        if m.sum() < 30: print(label, thr, "only", m.sum(), "bets"); continue
        r = t.boot(np.where(won[m], (odds[m] - 1) * 0.95, -1.0), days[m])
        mv = np.log(odds[m] / te["BSP"].to_numpy()[m])
        print("%-13s edge>%.2f n=%d avg odds %.1f ROI %+.2f%% CI %+.2f%% to %+.2f%% | beat BSP %.1f%%, mean log move %+.3f; median morning volume £%.0f" %
              (label, thr, m.sum(), odds[m].mean(), r[0]*100, r[1]*100, r[2]*100, (mv > 0).mean()*100, mv.mean(), np.median(te["MORNINGTRADEDVOL"].to_numpy()[m])))
