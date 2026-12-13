#!/usr/bin/env python3
"""Make fake raw recordings (still, walking, sit, jump, fall) so the whole pipeline
can be tested before real data exists. Real data replaces this: collect.py.

    python3 tools/simulate_data.py --out data/raw --seed 1
"""
import argparse
import os

import numpy as np

from common import CFG, FS

KINDS = {"still": 10, "walking": 14, "sit": 10, "jump": 8, "fall": 30}   # recordings per kind
SECONDS = 20


def unit(rng):
    v = rng.normal(size=3)
    return v / np.linalg.norm(v)


def smooth(t, t0, dur):
    x = np.clip((t - t0) / dur, 0, 1)
    return x * x * (3 - 2 * x)


def box(t, a, b):
    return ((t >= a) & (t < b)).astype(float)


def posture_path(rng, t, t0, dur, angle_deg):
    """Direction of gravity in the sensor frame; rotates by angle_deg around t0."""
    u0 = unit(rng)
    axis = np.cross(u0, unit(rng))
    axis /= np.linalg.norm(axis)
    a = np.radians(angle_deg)
    u1 = u0 * np.cos(a) + np.cross(axis, u0) * np.sin(a) + axis * np.dot(axis, u0) * (1 - np.cos(a))
    s = smooth(t, t0, dur)[:, None]
    u = (1 - s) * u0 + s * u1
    return u / np.linalg.norm(u, axis=1, keepdims=True)


def make(kind, rng):
    n = SECONDS * FS
    t = np.arange(n) / FS
    ph = rng.uniform(0, 2 * np.pi)
    f_step = rng.uniform(1.6, 2.2)
    lat_dir = unit(rng)
    walk = 0.3 * np.sin(2 * np.pi * f_step * t + ph) + 0.1 * np.sin(4 * np.pi * f_step * t)
    sway = np.sin(np.pi * f_step * t + ph)
    vert = np.zeros(n)
    mask = np.ones(n)
    angle, t_tilt, d_tilt, impact = 0.0, 0.0, 1.0, None
    burst = np.zeros(n)

    if kind == "still":
        mask[:] = 0
    elif kind == "walking":
        pass
    elif kind == "sit":
        ts = rng.uniform(4, 10)
        mask = (t < ts).astype(float)
        vert += -0.2 * box(t, ts, ts + 0.3) + 0.5 * np.exp(-((t - ts - 0.5) / 0.1) ** 2)
        angle, t_tilt, d_tilt = rng.uniform(10, 45), ts, 1.0
    elif kind == "jump":
        tj = rng.uniform(4, 12)
        mask = (t < tj - 0.2).astype(float) * rng.integers(0, 2)
        vert += -0.8 * box(t, tj, tj + 0.3) + rng.uniform(1.5, 3.0) * np.exp(-((t - tj - 0.3) / 0.03) ** 2)
        vert += 0.3 * np.exp(-(t - tj - 0.3).clip(0) / 0.2) * np.sin(2 * np.pi * 9 * (t - tj - 0.3)) * (t > tj + 0.3)
    elif kind == "fall":
        tf = rng.uniform(5, 12)
        dip = rng.uniform(0.15, 0.3)
        ti = tf + dip
        a_imp = rng.uniform(2.5, 4.5)
        mask = (t < tf).astype(float) * rng.integers(0, 2)
        vert += -0.7 * box(t, tf, ti) + a_imp * np.exp(-((t - ti) / 0.02) ** 2)
        vert += 0.25 * a_imp * np.exp(-(t - ti).clip(0) / 0.12) * np.sin(2 * np.pi * 11 * (t - ti)) * (t > ti)
        angle, t_tilt, d_tilt = rng.uniform(60, 90), ti - 0.1, 0.5
        burst = 150 * np.exp(-((t - ti) / 0.15) ** 2)
        impact = ti
    vert += walk * mask

    u = posture_path(rng, t, t_tilt, d_tilt, angle)
    acc = u * (1 + vert)[:, None] + (0.15 * sway * mask)[:, None] * lat_dir
    acc += rng.normal(0, 0.015, acc.shape)

    du = np.vstack([np.zeros(3), np.cross(u[:-1], u[1:])]) * FS * 57.3        # dps from posture change
    gyr = du + (25 * sway * mask)[:, None] * unit(rng) + burst[:, None] * unit(rng)
    gyr += rng.normal(0, 0.8, gyr.shape)
    return acc, gyr, impact


def to_raw(acc, gyr):
    r = np.hstack([acc * CFG["ACCEL_LSB_PER_G"], gyr * CFG["GYRO_LSB_PER_DPS"]])
    return np.clip(np.round(r), -32768, 32767).astype(int)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--scale", type=float, default=1.0, help="multiply the number of recordings")
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    os.makedirs(args.out, exist_ok=True)
    total = 0
    for kind, cnt in KINDS.items():
        for i in range(max(1, int(round(cnt * args.scale)))):
            acc, gyr, _ = make(kind, rng)
            path = os.path.join(args.out, f"{kind}_sim{args.seed}x{i:02d}.csv")
            np.savetxt(path, to_raw(acc, gyr), fmt="%d", delimiter=",", header="ax,ay,az,gx,gy,gz", comments="")
            total += 1
    print(f"wrote {total} simulated recordings to {args.out}")


if __name__ == "__main__":
    main()
