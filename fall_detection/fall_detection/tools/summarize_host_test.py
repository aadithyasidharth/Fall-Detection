#!/usr/bin/env python3
"""Read the output of host/test_pipeline (file,windows,falls lines) and print a recording-level result."""
import sys
from collections import defaultdict

from common import kind_of

stats = defaultdict(lambda: [0, 0])   # kind -> [recordings, recordings with an alarm]
for line in sys.stdin:
    parts = line.strip().split(",")
    if len(parts) != 3:
        continue
    kind = kind_of(parts[0])
    stats[kind][0] += 1
    stats[kind][1] += int(int(parts[2]) > 0)

print("Firmware detector on held-out recordings (alarm = at least one fall window)")
for kind, (n, hit) in sorted(stats.items()):
    tag = "caught" if kind == "fall" else "false alarm"
    print(f"  {kind:8s} {hit:2d} of {n:2d} recordings with alarm  ({tag})")
f = stats.get("fall", [0, 0])
nf = [sum(v[0] for k, v in stats.items() if k != "fall"), sum(v[1] for k, v in stats.items() if k != "fall")]
print(f"\nFall recall: {f[1]}/{f[0]}   Non-fall recordings with a false alarm: {nf[1]}/{nf[0]}")
