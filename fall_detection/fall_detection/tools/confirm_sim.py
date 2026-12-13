"""Event-level replay of each held-out recording: model (hop 64) + posture confirmation stage."""
import os, numpy as np, pandas as pd
from train_final import dataset, soften, CANDIDATES, LIB, AUG_K, TRAIN_HOP, WINDOW, HOP
from common import load_raw, recording_files, kind_of

PRE, DELAY, POST = 100, 50, 100      # samples: 1 s before window, wait 0.5 s after, then 1 s of "post"
def angle(u, v):
    return np.degrees(np.arccos(np.clip(u @ v / (np.linalg.norm(u) * np.linalg.norm(v)), -1, 1)))

def replay(model, acc, gyr, tilt_min, still_max, confirm=True):
    alarms, cool = [], -1
    for s in range(0, len(acc) - WINDOW + 1, HOP):
        e = s + WINDOW
        if e < cool: continue
        f = LIB.extract(acc[s:e], gyr[s:e])
        if not model.predict(f[None])[0]: continue
        if confirm:
            if e + DELAY + POST > len(acc): continue
            pre = acc[max(0, s - PRE):s + 32].mean(0)
            post_seg = acc[e + DELAY:e + DELAY + POST]
            tilt = angle(pre, post_seg.mean(0)); still = np.linalg.norm(post_seg, axis=1).std()
            if tilt < tilt_min or still > still_max: continue
        alarms.append(e); cool = e + 300
    return alarms

aug = dataset("data/raw", TRAIN_HOP, (1.0,) + AUG_K)
files = recording_files("data/raw")
res = {}
for confirm in (False, True):
    for k in (1.0, 0.6, 0.4, 0.25):
        caught = fa = 0; detail = {}
        for p in files:
            rec = os.path.basename(p)[:-4]; kind = kind_of(p)
            if k != 1.0 and kind != "fall": continue
            tr = aug[(aug.rec != rec) & ~aug.ambiguous]
            m = CANDIDATES["Random forest 10x d6"]().fit(tr[LIB.names].to_numpy(), tr.label.to_numpy())
            acc, gyr = load_raw(p)
            imp = int(np.argmax(np.linalg.norm(acc, axis=1)))
            if k != 1.0: acc, gyr = soften(acc, gyr, k)
            al = replay(m, acc, gyr, 45, 0.15, confirm)
            if kind == "fall":
                good = [a for a in al if imp < a <= imp + WINDOW + HOP]
                caught += bool(good); fa += len(al) - len(good[:1])
            else: fa += len(al)
            detail[rec] = len(al)
        res[(confirm, k)] = (caught, fa)
        print(f"confirm={confirm} k={k}: falls caught {caught}/8, false alarms {fa}", detail if k == 1.0 else "")
