"""Rules in PREREG_NONLINEAR.md. Usage: python test_nonlinear.py raceform.csv bsp_dir market_add_test_dir"""
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd

sys.path.insert(0, sys.argv[3])
import test_market_add as m  # noqa: E402

PARAMS = dict(objective="binary", learning_rate=0.02, num_leaves=31, min_data_in_leaf=500, feature_fraction=0.8,
              bagging_fraction=0.8, bagging_freq=1, lambda_l2=5.0, seed=1, deterministic=True, verbosity=-1)
ROUNDS = 800


def normalise(p, rid):
    s = pd.Series(p, index=rid.index)
    return s / s.groupby(rid).transform("sum")


def main():
    d = m.load(sys.argv[1])
    f = m.features(d)
    suffix = d["course"].str.findall(r"\(([A-Z]{2,3})\)").str.join("")
    keep = suffix.isin(["", "IRE", "AW"]) & d.groupby("rid")["won"].transform("sum").eq(1)
    d, f = d[keep], f[keep]
    rel = m.to_model_matrix(f, d["rid"]).add_prefix("rel_")
    X = pd.concat([f.astype(float), rel, d[["field", "dist_f", "cls"]].astype(float)], axis=1)
    fit = (d["date"] >= "2021-01-01") & (d["date"] < "2023-01-01")
    model = lgb.train(PARAMS, lgb.Dataset(X[fit], d.loc[fit, "won"]), ROUNDS)
    p1 = normalise(model.predict(X), d["rid"])
    for label, mask in (("fit 2021-22", fit), ("unseen 2023+", d["date"] >= "2023-01-01")):
        top = d[mask].assign(p=p1[mask]).sort_values("p", ascending=False).drop_duplicates("rid")
        print(f"  {label}: top pick wins {top['won'].mean():.1%}")
    gain = pd.Series(model.feature_importance("gain"), index=X.columns).sort_values(ascending=False)
    print("  most used inputs:", list(gain.head(8).index))

    b = m.load_bsp(sys.argv[2])
    merged = d[["date", "hn"]].merge(b, on=["date", "hn"], how="left")
    merged.index = d.index
    print("\nPRIMARY: market = Betfair SP")
    m.run_market("Betfair SP", d, p1, merged["BSP"], bet=True)

    print("\nSECONDARY: LightGBM starting from industry SP, fit 2021-2023")
    priced = d.groupby("rid")["sp_dec"].transform("count").eq(d["field"])
    q = 1 / d.loc[priced, "sp_dec"]
    q = q / q.groupby(d.loc[priced, "rid"]).transform("sum")
    base = np.log(q / (1 - q.clip(upper=0.99)))
    train = priced & (d["date"] >= "2021-01-01") & (d["date"] < "2024-01-01")
    test = priced & (d["date"] >= "2024-01-01")
    res = lgb.train(PARAMS, lgb.Dataset(X[train], d.loc[train, "won"], init_score=base[train[priced]]), ROUNDS)
    raw = res.predict(X[test], raw_score=True) + base[test[priced]].to_numpy()
    with_form = normalise(1 / (1 + np.exp(-raw)), d.loc[test, "rid"])
    lq = np.log(q)
    tr = train[priced].to_numpy()
    w = m.fit_clogit(lq[tr].to_numpy()[:, None], d.loc[train, "won"].to_numpy(), d.loc[train, "rid"].to_numpy(), l2=0.01)
    te = test[priced].to_numpy()
    alone = m.predict(lq[te].to_numpy()[:, None], w, d.loc[test, "rid"].to_numpy())
    won = d.loc[test, "won"].to_numpy() == 1
    diff = np.log(with_form.to_numpy()[won]) - np.log(alone[won])
    print(f"  test races {won.sum()}")
    print("  price+form minus price alone: %.5f  95%% CI %.5f to %.5f" % m.boot(diff, d.loc[test, "date"].to_numpy()[won]))


if __name__ == "__main__":
    main()
