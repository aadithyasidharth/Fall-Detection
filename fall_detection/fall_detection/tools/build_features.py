#!/usr/bin/env python3
"""Raw recordings -> features.csv (Sidd's feature code, labels from Loki's recordings).

    python3 tools/build_features.py --raw data/raw --out data/features.csv

Window labelling:
  * recordings not named fall_*  -> every window is 0 (no fall)
  * fall_* recordings            -> the impact is the sample with the largest acceleration.
      impact well inside the window (16..WINDOW-16)  -> 1
      impact close to a window edge                  -> dropped (ambiguous)
      impact outside the window                      -> 0 (walking before / lying after)
"""
import argparse

import numpy as np
import pandas as pd

from common import HOP, WINDOW, FeatureLib, kind_of, load_raw, recording_files

EDGE = 16


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/features.csv")
    args = ap.parse_args()

    lib = FeatureLib()
    rows = []
    for path in recording_files(args.raw):
        kind = kind_of(path)
        acc, gyr = load_raw(path)
        impact = int(np.argmax(np.linalg.norm(acc, axis=1))) if kind == "fall" else None
        session = path.split("/")[-1][:-4]
        for start in range(0, len(acc) - WINDOW + 1, HOP):
            label = 0
            if impact is not None:
                pos = impact - start
                if EDGE <= pos < WINDOW - EDGE:
                    label = 1
                elif 0 <= pos < WINDOW:
                    continue
            f = lib.extract(acc[start:start + WINDOW], gyr[start:start + WINDOW])
            rows.append([session, kind, label] + [float(x) for x in f])
    if not rows:
        raise SystemExit(f"no recordings found in {args.raw}")
    df = pd.DataFrame(rows, columns=["session", "activity", "label"] + lib.names)
    df.to_csv(args.out, index=False)
    print(f"{len(df)} windows ({int(df.label.sum())} fall) from {df.session.nunique()} recordings -> {args.out}")


if __name__ == "__main__":
    main()
