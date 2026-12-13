#!/usr/bin/env python3
"""Benchmark feature groups (SMA, jerk, FFT, tilt) and model types on the real recordings.

    python3 tools/benchmark.py --raw data/raw --out results/benchmark

Evaluation = leave-one-recording-out (LORO): train on 17 recordings, test on the 18th, repeat 18x.
Two kinds of score:
  * window level : average precision (PR-AUC), sensitivity, specificity over all held-out windows
  * event level  : replay each held-out recording with the firmware's hop (64) and count
                   detected falls and false alarms, exactly as the board would see them
"""
import argparse, itertools, json, os, time

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier

from common import FS, WINDOW, HOP, FeatureLib, kind_of, load_raw, recording_files

TRAIN_HOP = 16          # dense windows for training (more fall examples), firmware still uses HOP
EDGE = 16

# ---------------------------------------------------------------- features (numpy, for the benchmark)
def window_features(a, g):
    """Superset of candidate features for one window. a: (W,3) g, g: (W,3) dps."""
    mag = np.linalg.norm(a, axis=1)
    gm = np.linalg.norm(g, axis=1)
    jerk = np.abs(np.diff(mag)) * FS
    x = (mag - mag.mean()) * np.hanning(WINDOW)
    spec = np.abs(np.fft.rfft(x))[1:]                     # drop DC
    freqs = np.fft.rfftfreq(WINDOW, 1 / FS)[1:]
    p = spec ** 2; ptot = p.sum() + 1e-12
    q = WINDOW // 4
    v1, v2 = a[:q].mean(0), a[-q:].mean(0)
    c = np.clip(v1 @ v2 / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-9), -1, 1)
    return {
        # SMA group
        "sma": np.mean(np.abs(a).sum(1)),
        "sma_gyro": np.mean(np.abs(g).sum(1)),
        # magnitude statistics (baseline group)
        "acc_max": mag.max(), "acc_min": mag.min(), "acc_std": mag.std(),
        # jerk group
        "jerk_max": jerk.max(), "jerk_rms": np.sqrt(np.mean(jerk ** 2)),
        # FFT group
        "fft_dom_freq": freqs[np.argmax(spec)], "fft_peak": spec.max() / WINDOW,
        "fft_low": p[freqs < 3].sum() / ptot, "fft_mid": p[(freqs >= 3) & (freqs < 10)].sum() / ptot,
        "fft_high": p[freqs >= 10].sum() / ptot,
        "fft_entropy": -np.sum((p / ptot) * np.log2(p / ptot + 1e-12)),
        # tilt / posture group
        "tilt_change": np.degrees(np.arccos(c)), "post_std": mag[-q:].std(),
        # gyroscope
        "gyro_max": gm.max(),
    }

GROUPS = {
    "SMA":  ["sma", "sma_gyro"],
    "Jerk": ["jerk_max", "jerk_rms"],
    "FFT":  ["fft_dom_freq", "fft_peak", "fft_low", "fft_mid", "fft_high", "fft_entropy"],
    "Tilt": ["tilt_change", "post_std"],
}
EXTRA = {"Mag": ["acc_max", "acc_min", "acc_std"], "Gyro": ["gyro_max"]}
FIRMWARE_10 = ["sma", "acc_max", "acc_min", "acc_std", "jerk_max", "gyro_max",
               "fft_dom_freq", "fft_peak", "tilt_change", "post_std"]


def make_windows(raw_dir, hop):
    rows = []
    for path in recording_files(raw_dir):
        kind = kind_of(path)
        acc, gyr = load_raw(path)
        rec = os.path.basename(path)[:-4]
        impact = int(np.argmax(np.linalg.norm(acc, axis=1))) if kind == "fall" else None
        for s in range(0, len(acc) - WINDOW + 1, hop):
            label, ambiguous = 0, False
            if impact is not None:
                pos = impact - s
                if EDGE <= pos < WINDOW - EDGE: label = 1
                elif 0 <= pos < WINDOW: ambiguous = True
            f = window_features(acc[s:s + WINDOW], gyr[s:s + WINDOW])
            f.update(rec=rec, activity=kind, label=label, ambiguous=ambiguous, start=s)
            rows.append(f)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- models
def models():
    return {
        "Threshold (acc_max)": None,
        "Logistic regression": lambda: make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=2000)),
        "Decision tree (d=4)": lambda: DecisionTreeClassifier(max_depth=4, min_samples_leaf=3, class_weight="balanced", random_state=0),
        "Random forest (10x d6)": lambda: RandomForestClassifier(10, max_depth=6, min_samples_leaf=2, class_weight="balanced", random_state=0),
        "Gradient boosting (30x d3)": lambda: GradientBoostingClassifier(n_estimators=30, max_depth=3, random_state=0),
        "SVM (RBF)": lambda: make_pipeline(StandardScaler(), SVC(class_weight="balanced", probability=True, random_state=0)),
        "k-NN (k=5)": lambda: make_pipeline(StandardScaler(), KNeighborsClassifier(5)),
    }


class Threshold:
    """Classic non-ML baseline: fall if peak acceleration magnitude > T (T picked on training data)."""
    def fit(self, X, y):
        pos, neg = X[y == 1, 0], X[y == 0, 0]
        self.t = (pos.min() + neg.max()) / 2 if pos.min() > neg.max() else np.percentile(pos, 10)
        return self
    def predict_proba(self, X):
        p = (X[:, 0] > self.t).astype(float); return np.c_[1 - p, p]


def loro(df_train, df_test, feats, factory):
    """Leave-one-recording-out. Returns held-out probabilities for df_test rows."""
    prob = np.zeros(len(df_test))
    for rec in df_test.rec.unique():
        tr = df_train[(df_train.rec != rec) & ~df_train.ambiguous]
        m = factory() if factory else Threshold()
        m.fit(tr[feats].to_numpy(), tr.label.to_numpy())
        te = (df_test.rec == rec).to_numpy()
        prob[te] = m.predict_proba(df_test.loc[te, feats].to_numpy())[:, 1]
    return prob


def scores(df_test, prob):
    d = df_test.assign(prob=prob, pred=(prob >= 0.5).astype(int))
    w = d[~d.ambiguous]
    tp = int(((w.pred == 1) & (w.label == 1)).sum()); fn = int(((w.pred == 0) & (w.label == 1)).sum())
    tn = int(((w.pred == 0) & (w.label == 0)).sum()); fp = int(((w.pred == 1) & (w.label == 0)).sum())
    # event level on the firmware hop: a fall is caught if any window touching the impact fires;
    # a false alarm is any firing window that does not contain the impact
    caught, false_alarms = 0, 0
    for rec, r in d.groupby("rec"):
        hit_impact = r[(r.label == 1) | r.ambiguous]
        if r.activity.iloc[0] == "fall":
            caught += int(hit_impact.pred.max() == 1)
        false_alarms += int(r[(r.label == 0) & ~r.ambiguous].pred.sum())
    return {"AP": average_precision_score(w.label, w.prob), "sens": tp / max(tp + fn, 1),
            "spec": tn / max(tn + fp, 1), "TP": tp, "FN": fn, "TN": tn, "FP": fp,
            "falls_caught": caught, "false_alarms": false_alarms}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="results/benchmark")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    # sanity check: numpy features == the C features that run on the STM32
    lib = FeatureLib()
    acc, gyr = load_raw(recording_files(args.raw)[0])
    c = lib.extract(acc[:WINDOW], gyr[:WINDOW]); p = window_features(acc[:WINDOW], gyr[:WINDOW])
    diff = max(abs(c[i] - p[n]) / (abs(p[n]) + 1e-3) for i, n in enumerate(lib.names))
    print(f"python vs C feature max relative difference: {diff:.2e}")

    train = make_windows(args.raw, TRAIN_HOP)
    test = make_windows(args.raw, HOP)                      # what the board sees
    n_fall = test[test.activity == "fall"].rec.nunique()
    print(f"train windows {len(train)} ({int(train.label.sum())} fall), "
          f"test windows {len(test)} ({int(test.label.sum())} fall), {test.rec.nunique()} recordings, {n_fall} falls")
    hours = len(test[test.activity != "fall"]) * HOP / FS / 3600

    rf = models()["Random forest (10x d6)"]
    out = {}

    # 1) every combination of the four PPT feature groups
    rows = []
    for k in range(1, 5):
        for combo in itertools.combinations(GROUPS, k):
            feats = sum((GROUPS[g] for g in combo), [])
            s = scores(test, loro(train, test, feats, rf))
            rows.append({"features": " + ".join(combo), "n_feat": len(feats), **s})
    for name, feats in [("All 4 + Mag + Gyro", sum(GROUPS.values(), []) + EXTRA["Mag"] + EXTRA["Gyro"]),
                        ("Firmware 10 (features.c)", FIRMWARE_10),
                        ("Mag only (acc max/min/std)", EXTRA["Mag"])]:
        s = scores(test, loro(train, test, feats, rf))
        rows.append({"features": name, "n_feat": len(feats), **s})
    groups_df = pd.DataFrame(rows)
    groups_df.to_csv(f"{args.out}/feature_groups.csv", index=False)
    print("\n== Feature groups (random forest, LORO) ==")
    print(groups_df[["features", "n_feat", "AP", "sens", "spec", "falls_caught", "false_alarms"]].round(3).to_string(index=False))

    # 2) ablation: drop one group from the firmware set
    rows = []
    drop_sets = {"none": [], "SMA": ["sma"], "Jerk": ["jerk_max"], "FFT": ["fft_dom_freq", "fft_peak"],
                 "Tilt": ["tilt_change", "post_std"], "Mag": ["acc_max", "acc_min", "acc_std"], "Gyro": ["gyro_max"]}
    for g, drop in drop_sets.items():
        feats = [f for f in FIRMWARE_10 if f not in drop]
        s = scores(test, loro(train, test, feats, rf))
        rows.append({"dropped": g, **s})
    abl = pd.DataFrame(rows); abl.to_csv(f"{args.out}/ablation.csv", index=False)
    print("\n== Ablation on the firmware set ==")
    print(abl[["dropped", "AP", "sens", "spec", "falls_caught", "false_alarms"]].round(3).to_string(index=False))

    # 3) model comparison on the firmware feature set
    rows = []
    for name, fac in models().items():
        feats = ["acc_max"] if fac is None else FIRMWARE_10
        t0 = time.time(); s = scores(test, loro(train, test, feats, fac))
        rows.append({"model": name, **s, "train_s": round(time.time() - t0, 2)})
    # raw-signal MLP: no hand-made features, learns from the 128-sample magnitude directly
    def raw_mag(df_):
        X = []
        for _, r in df_.iterrows():
            a, _g = load_raw(os.path.join(args.raw, r.rec + ".csv"))
            X.append(np.linalg.norm(a[r.start:r.start + WINDOW], axis=1))
        return np.array(X)
    Xtr, Xte = raw_mag(train), raw_mag(test)
    prob = np.zeros(len(test))
    for rec in test.rec.unique():
        m = (train.rec != rec) & ~train.ambiguous
        clf = make_pipeline(StandardScaler(), MLPClassifier((32, 16), max_iter=500, random_state=0))
        clf.fit(Xtr[m.to_numpy()], train.label[m])
        te = (test.rec == rec).to_numpy(); prob[te] = clf.predict_proba(Xte[te])[:, 1]
    rows.append({"model": "MLP on raw |a| (no features)", **scores(test, prob), "train_s": None})
    mdl = pd.DataFrame(rows); mdl.to_csv(f"{args.out}/models.csv", index=False)
    print("\n== Models (firmware 10 features, LORO) ==")
    print(mdl[["model", "AP", "sens", "spec", "falls_caught", "false_alarms"]].round(3).to_string(index=False))

    # 4) class separation per feature: how far apart are falls and the hardest non-fall?
    sep = []
    w = test[~test.ambiguous]
    for f in sum(GROUPS.values(), []) + EXTRA["Mag"] + EXTRA["Gyro"]:
        pos, neg = w[w.label == 1][f], w[w.label == 0][f]
        lo, hi = (pos.min(), neg.max()) if pos.median() > neg.median() else (neg.min(), pos.max())
        sep.append({"feature": f, "fall_median": pos.median(), "nonfall_median": neg.median(),
                    "gap": lo - hi, "separable": lo > hi})
    sep = pd.DataFrame(sep); sep.to_csv(f"{args.out}/separation.csv", index=False)
    print("\n== Single-feature separation (gap > 0 means one threshold splits them perfectly) ==")
    print(sep.round(3).to_string(index=False))
    json.dump({"non_fall_hours": hours, "falls": int(n_fall)}, open(f"{args.out}/meta.json", "w"))
    train.to_csv(f"{args.out}/windows_train.csv", index=False)


if __name__ == "__main__":
    main()
