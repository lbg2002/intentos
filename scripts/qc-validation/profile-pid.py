#!/usr/bin/env python3
"""Sample a specified already-isolated Linux process; no names, arguments or filenames collected."""
import argparse
import json
import math
import os
from pathlib import Path
import time

def read_proc(base):
    # comm can contain whitespace or right parentheses. Never record comm or cmdline.
    fields = (base / "stat").read_text().rsplit(") ", 1)[1].split()
    if fields[0] == "Z":
        raise ProcessLookupError()
    return {
        "identity": int(fields[19]), "ticks": int(fields[11]) + int(fields[12]),
        "rss_bytes": int(fields[21]) * os.sysconf("SC_PAGE_SIZE"),
        "fd": sum(1 for _ in (base / "fd").iterdir()), "threads": int(fields[17]),
    }

def nearest_rank(values, pct):
    return sorted(values)[max(0, math.ceil(pct * len(values)) - 1)]

def sample(read, interval, count, monotonic=time.monotonic, sleep=time.sleep):
    start = monotonic()
    samples = []
    failures = []
    identity = None
    for i in range(count):
        sleep(max(0, start + interval*i - monotonic()))
        try:
            row = read()
            if identity is not None and row["identity"] != identity:
                raise ProcessLookupError()
            identity = row.pop("identity")
            row["elapsed_s"] = monotonic() - start
            samples.append(row)
        except (OSError, ValueError, IndexError) as exc:
            failures.append({"sample": i, "error": type(exc).__name__})
            break
    report = {"requested": count, "samples": samples, "failures": failures,
              "complete": len(samples) == count, "scope": "one PID, excluding children",
              "rss_p50_bytes": None, "rss_p95_bytes": None,
              "cpu_mean_pct_one_core": None}
    if samples:
        rss = [x["rss_bytes"] for x in samples]
        report.update(rss_p50_bytes=nearest_rank(rss, .5), rss_p95_bytes=nearest_rank(rss, .95),
                      rss_max_bytes=max(rss))
    if len(samples) > 1:
        duration = samples[-1]["elapsed_s"] - samples[0]["elapsed_s"]
        if duration > 0:
            report["cpu_mean_pct_one_core"] = 100 * (samples[-1]["ticks"] - samples[0]["ticks"]) / os.sysconf("SC_CLK_TCK") / duration
    return report

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pid", type=int)
    p.add_argument("--interval", type=float, default=10.0)
    p.add_argument("--count", type=int, default=61)
    a = p.parse_args()
    if a.pid < 1 or not 0.05 <= a.interval <= 600 or not 2 <= a.count <= 10001:
        p.error("positive PID, interval 0.05..600 s, count 2..10001 required")
    report = sample(lambda: read_proc(Path("/proc") / str(a.pid)), a.interval, a.count)
    print(json.dumps(report, separators=(",", ":"), allow_nan=False))
    return 0 if report["complete"] else 1
if __name__ == "__main__":
    raise SystemExit(main())
