#!/usr/bin/env python3
"""Record labelled raw data from the STM32 (Loki).

1. Set APP_MODE_LOG to 1 in firmware/Core/Inc/config.h, rebuild and flash.
2. Run, for example:
       python3 tools/collect.py --port COM5 --label walking --session loki01
       python3 tools/collect.py --port /dev/ttyACM0 --label fall --session loki07 --seconds 20
   Labels: still, walking, sit, jump, fall  (anything else counts as a non-fall activity).
   For falls: stay upright for a few seconds, then fall onto a crash mat, then lie still.
   --port is the board's USB virtual COM port (COMx on Windows, /dev/ttyACM0 on Linux, /dev/cu.usbmodem* on Mac).
   Close PuTTY / other serial programs first: only one program can open the port.
Needs: pip install pyserial
"""
import argparse
import os
import time

try:
    import serial
except ImportError:
    raise SystemExit("pyserial is missing. Install it with: pip install pyserial")

from common import FS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--baud", type=int, default=460800,
                    help="ignored for the USB virtual COM port; only matters when CONSOLE_USB is 0")
    ap.add_argument("--label", required=True)
    ap.add_argument("--session", required=True, help="recording id, unique per recording")
    ap.add_argument("--seconds", type=int, default=20)
    ap.add_argument("--out", default="data/raw")
    args = ap.parse_args()
    if "_" in args.label:
        raise SystemExit("label must not contain '_'")

    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, f"{args.label}_{args.session}.csv")
    want = args.seconds * FS
    rows = []
    with serial.Serial(args.port, args.baud, timeout=1) as ser:
        ser.reset_input_buffer()
        for c in (3, 2, 1):
            print(f"starting in {c}...", flush=True)
            time.sleep(1)
        ser.reset_input_buffer()
        print("RECORDING - go!", flush=True)
        while len(rows) < want:
            line = ser.readline().decode(errors="ignore").strip()
            parts = line.split(",")
            if len(parts) == 6:
                try:
                    rows.append([int(p) for p in parts])
                except ValueError:
                    pass
    with open(path, "w") as fh:
        fh.write("ax,ay,az,gx,gy,gz\n")
        for r in rows:
            fh.write(",".join(map(str, r)) + "\n")
    print(f"saved {len(rows)} samples to {path}")


if __name__ == "__main__":
    main()
