#!/usr/bin/env python3
"""Robustness check: how do models cope with SOFTER falls than the ones recorded?

The recorded falls all hit 10-14 g, so almost anything separates them. Real falls onto a bed,
a sofa or a slide down a wall are much gentler. Here the dynamic part of every held-out fall is
scaled by k (gravity and the posture change are kept), the model is trained on the original data
(leave-one-recording-out) and we count how many attenuated falls are still caught.
This is SYNTHETIC: use it to compare models, not as a real accuracy number.

    python3 tools/stress_test.py
"""
import os
import numpy as np
import pandas as pd
from scipy.ndimage import uniform_filter1d

from benchmark import (FIRMWARE_10, GROUPS, EXTRA, HOP, TRAIN_HOP, WINDOW, EDGE, Threshold,
                       make_windows, models, window_features)
from common import kind_of, load_raw, recording_files


def soften(acc, gyr, k):
    grav = uniform_filter1d(acc, size=50, axis=0)           # 0.5 s moving average = gravity / posture
    return grav + k * (acc - grav), gyr * k


def fall_caught(model, feats, path, k):
    acc, gyr = load_raw(path)
    impact = int(np.argmax(np.linalg.norm(acc, axis=1)))
    acc, gyr = soften(acc, gyr, k)
    for s in range(0, len(acc) - WINDOW + 1, HOP):
        if 0 <= impact - s < WINDOW:
            f = window_features(acc[s:s + WINDOW], gyr[s:s + WINDOW])
            if model.predict_proba(np.array([[f[n] for n in feats]]))[0, 1] >= 0.5:
                return 1
    return 0


def main(raw="data/raw", out="results/benchmark"):
    train = make_windows(raw, TRAIN_HOP)
    falls = [p for p in recording_files(raw) if kind_of(p) == "fall"]
    sets = {"Firmware 10": FIRMWARE_10,
            "All 16": sum(GROUPS.values(), []) + EXTRA["Mag"] + EXTRA["Gyro"],
            "Mag only": EXTRA["Mag"]}
    candidates = [("Threshold (acc_max)", None, ["acc_max"])]
    for mname in ["Logistic regression", "Decision tree (d=4)", "Random forest (10x d6)", "SVM (RBF)"]:
        for sname, feats in sets.items():
            if mname != "Random forest (10x d6)" and sname != "Firmware 10":
                continue
            candidates.append((f"{mname} / {sname}", models()[mname], feats))
    rows = []
    for name, fac, feats in candidates:
        row = {"model": name}
        for k in (1.0, 0.6, 0.4, 0.25):
            caught = 0
            for p in falls:
                rec = os.path.basename(p)[:-4]
                tr = train[(train.rec != rec) & ~train.ambiguous]
                m = (fac() if fac else Threshold()).fit(tr[feats].to_numpy(), tr.label.to_numpy())
                caught += fall_caught(m, feats, p, k)
            row[f"k={k}"] = f"{caught}/{len(falls)}"
        rows.append(row)
        print(row, flush=True)
    pd.DataFrame(rows).to_csv(f"{out}/soft_fall_stress.csv", index=False)


if __name__ == "__main__":
    main()
