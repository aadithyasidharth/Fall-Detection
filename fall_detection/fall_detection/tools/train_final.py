#!/usr/bin/env python3
"""Train the deployable model on the 10 firmware features (computed by the real features.c),
with optional soft-fall augmentation, compare candidates, export the winner to fall_model.h.

    python3 tools/train_final.py --raw data/raw --header firmware/Core/Inc/fall_model.h

Augmentation: each training fall recording is also added with its dynamic part scaled by
k in AUG_K (gravity / posture change kept, gyro scaled too). The held-out recording's copies are
never in the training set.
"""
import argparse, json, os

import joblib
import numpy as np
import pandas as pd
from scipy.ndimage import uniform_filter1d
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from common import HOP, WINDOW, FeatureLib, kind_of, load_raw, recording_files
from train_fall_model import count_nodes, export_c_header

TRAIN_HOP, EDGE = 16, 16
AUG_K = (0.35, 0.5, 0.7)
STRESS_K = (0.6, 0.4, 0.25)
LIB = FeatureLib()


def soften(acc, gyr, k):
    grav = uniform_filter1d(acc, size=50, axis=0)
    return grav + k * (acc - grav), gyr * k


def windows(acc, gyr, rec, kind, hop, impact):
    rows = []
    for s in range(0, len(acc) - WINDOW + 1, hop):
        label, amb = 0, False
        if impact is not None:
            pos = impact - s
            if EDGE <= pos < WINDOW - EDGE: label = 1
            elif 0 <= pos < WINDOW: amb = True
        f = LIB.extract(acc[s:s + WINDOW], gyr[s:s + WINDOW])
        rows.append(dict(zip(LIB.names, f.tolist()), rec=rec, activity=kind, label=label, ambiguous=amb))
    return rows


def dataset(raw, hop, ks=(1.0,)):
    rows = []
    for p in recording_files(raw):
        kind = kind_of(p); rec = os.path.basename(p)[:-4]
        acc, gyr = load_raw(p)
        impact = int(np.argmax(np.linalg.norm(acc, axis=1))) if kind == "fall" else None
        for k in (ks if kind == "fall" else (1.0,)):
            a, g = (acc, gyr) if k == 1.0 else soften(acc, gyr, k)
            for r in windows(a, g, rec, kind, hop, impact):
                r["k"] = k; rows.append(r)
    return pd.DataFrame(rows)


CANDIDATES = {
    "Decision tree d5": lambda: DecisionTreeClassifier(max_depth=5, min_samples_leaf=3, class_weight="balanced", random_state=0),
    "Random forest 10x d6": lambda: RandomForestClassifier(10, max_depth=6, min_samples_leaf=2, class_weight="balanced", random_state=0),
    "Random forest 20x d8": lambda: RandomForestClassifier(20, max_depth=8, min_samples_leaf=2, class_weight="balanced", random_state=0),
    "Logistic regression": lambda: make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=3000)),
}


def evaluate(train, test, stress, fac):
    names = LIB.names
    caught, fa, soft = 0, 0, {k: 0 for k in STRESS_K}
    fa_by = {}
    for rec in test.rec.unique():
        tr = train[(train.rec != rec) & ~train.ambiguous]
        m = fac().fit(tr[names].to_numpy(), tr.label.to_numpy())
        te = test[test.rec == rec]
        pred = m.predict(te[names].to_numpy())
        hit = (te.label == 1) | te.ambiguous
        if te.activity.iloc[0] == "fall":
            caught += int(pred[hit.to_numpy()].max() == 1)
            for k in STRESS_K:
                s = stress[(stress.rec == rec) & (stress.k == k)]
                sh = ((s.label == 1) | s.ambiguous).to_numpy()
                soft[k] += int(m.predict(s[names].to_numpy())[sh].max() == 1)
        n = int(pred[~hit.to_numpy()].sum()); fa += n
        fa_by[te.activity.iloc[0]] = fa_by.get(te.activity.iloc[0], 0) + n
    return caught, fa, soft, fa_by


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--header", default="firmware/Core/Inc/fall_model.h")
    ap.add_argument("--results", default="results")
    ap.add_argument("--final", default="Random forest 10x d6")
    args = ap.parse_args()

    plain = dataset(args.raw, TRAIN_HOP)
    aug = dataset(args.raw, TRAIN_HOP, (1.0,) + AUG_K)
    test = dataset(args.raw, HOP)
    stress = dataset(args.raw, HOP, STRESS_K)
    stress = stress[stress.activity == "fall"]
    n_falls = test[test.activity == "fall"].rec.nunique()
    nonfall_min = len(test[test.activity != "fall"]) * HOP / 100 / 60

    rows = []
    for name, fac in CANDIDATES.items():
        for tag, tr in [("no", plain), ("yes", aug)]:
            c, fa, soft, fa_by = evaluate(tr, test, stress, fac)
            m = fac().fit(tr[~tr.ambiguous][LIB.names].to_numpy(), tr[~tr.ambiguous].label.to_numpy())
            size = count_nodes(m) if hasattr(m, "tree_") or hasattr(m, "estimators_") else 11
            rows.append({"model": name, "augmented": tag, "real_falls": f"{c}/{n_falls}",
                         "false_alarms": fa, **{f"soft k={k}": f"{soft[k]}/{n_falls}" for k in STRESS_K},
                         "fa_by_activity": fa_by, "size (nodes/weights)": size})
            print(rows[-1], flush=True)
    os.makedirs(args.results, exist_ok=True)
    df = pd.DataFrame(rows); df.to_csv(f"{args.results}/benchmark/final_candidates.csv", index=False)

    # final model on all data (augmented)
    fac = CANDIDATES[args.final]
    tr = aug[~aug.ambiguous]
    final = fac().fit(tr[LIB.names].to_numpy(), tr.label.to_numpy())
    export_c_header(final, LIB.names, args.header)
    joblib.dump({"model": final, "features": LIB.names}, f"{args.results}/fall_model.joblib")
    best = df[(df.model == args.final) & (df.augmented == "yes")].iloc[0].to_dict()
    best.update(tree_nodes=count_nodes(final), features=LIB.names, non_fall_minutes=round(nonfall_min, 1),
                note="leave-one-recording-out on real data; soft k = synthetic attenuated falls")
    best["fa_by_activity"] = {k: int(v) for k, v in best["fa_by_activity"].items()}
    json.dump(best, open(f"{args.results}/results.json", "w"), indent=2)
    imp = sorted(zip(LIB.names, final.feature_importances_), key=lambda x: -x[1])
    print("\nfinal:", args.final, "nodes", count_nodes(final))
    print("importances:", [(n, round(v, 3)) for n, v in imp])


if __name__ == "__main__":
    main()
