"""Shared helpers: read config.h, load raw recordings, call the C feature code."""
import ctypes
import glob
import os
import re
import subprocess

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INC = os.path.join(ROOT, "firmware", "Core", "Inc")
SRC = os.path.join(ROOT, "firmware", "Core", "Src")
BUILD = os.path.join(ROOT, "tools", "_build")
NON_FALL = {"still", "walking", "sit", "jump"}


def load_config():
    """Parse '#define NAME value' lines of config.h so Python and C never disagree."""
    cfg = {}
    with open(os.path.join(INC, "config.h")) as fh:
        for line in fh:
            m = re.match(r"\s*#define\s+(\w+)\s+([0-9.]+)f?\b", line)
            if m:
                v = m.group(2)
                cfg[m.group(1)] = float(v) if "." in v else int(v)
    return cfg


CFG = load_config()
FS = CFG["FS_HZ"]
WINDOW = CFG["WINDOW_SIZE"]
HOP = CFG["HOP_SIZE"]
NFEAT = CFG["NUM_FEATURES"]


def load_raw(path):
    """CSV with header ax,ay,az,gx,gy,gz (raw int16) -> (accel_g[n,3], gyro_dps[n,3])."""
    raw = np.loadtxt(path, delimiter=",", skiprows=1, dtype=np.float64, ndmin=2)
    acc = raw[:, 0:3] / CFG["ACCEL_LSB_PER_G"]
    gyr = raw[:, 3:6] / CFG["GYRO_LSB_PER_DPS"]
    return acc, gyr


def recording_files(folder):
    return sorted(glob.glob(os.path.join(folder, "*.csv")))


def kind_of(path):
    """File names are <activity>_<session>.csv, e.g. fall_loki03.csv."""
    return os.path.basename(path).split("_")[0]


def _build_lib():
    os.makedirs(BUILD, exist_ok=True)
    so = os.path.join(BUILD, "libfeatures.so")
    src = os.path.join(SRC, "features.c")
    deps = [src, os.path.join(INC, "fall_features.h"), os.path.join(INC, "config.h")]
    if not os.path.exists(so) or os.path.getmtime(so) < max(os.path.getmtime(d) for d in deps):
        subprocess.check_call(["gcc", "-O2", "-shared", "-fPIC", "-I", INC, src, "-lm", "-o", so])
    return so


class FeatureLib:
    """The exact C code that runs on the STM32, called from Python."""

    def __init__(self):
        self.lib = ctypes.CDLL(_build_lib())
        self.lib.features_extract.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)]
        self.lib.features_extract.restype = None
        names = (ctypes.c_char_p * NFEAT).in_dll(self.lib, "FEATURE_NAMES")
        self.names = [n.decode() for n in names]

    def extract(self, acc_g, gyr_dps):
        w = np.ascontiguousarray(np.hstack([acc_g, gyr_dps]), dtype=np.float32)   # (WINDOW, 6)
        out = np.zeros(NFEAT, dtype=np.float32)
        self.lib.features_extract(w.ctypes.data_as(ctypes.POINTER(ctypes.c_float)),
                                  out.ctypes.data_as(ctypes.POINTER(ctypes.c_float)))
        return out
