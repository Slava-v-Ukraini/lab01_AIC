#!/usr/bin/env python3
"""ЛР7: зведення результатів k6 і kubectl top у таблицю для звіту.

Читає results/lr7/<mode>-<i>.json та results/lr7/top-<mode>-<i>.txt,
друкує markdown-таблицю (рядок на повтор) і середні значення по ingress.
"""
import argparse
import csv
import glob
import json
import os
import re
import statistics
import sys

MODES = [("nodeport", "NodePort"), ("loadbalancer", "LoadBalancer")]


def parse_cpu_m(value):
    """'12m' -> 12 (mcpu), '1' -> 1000, '500n' -> 0.5."""
    value = value.strip()
    if value.endswith("m"):
        return float(value[:-1])
    if value.endswith("n"):
        return float(value[:-1]) / 1e6
    return float(value) * 1000.0


def parse_top(path):
    """Повертає список знімків: (cpu_app_m, cpu_nginx_m)."""
    snapshots = []
    cur_app = None
    cur_proxy = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip()
            if line.startswith("---"):
                if cur_app is not None and (cur_app or cur_proxy):
                    snapshots.append((cur_app, cur_proxy))
                cur_app, cur_proxy = 0.0, 0.0
                continue
            m = re.match(
                r"^(\S+)\s+([0-9.]+[mn]?|[0-9.]+)\s+(\S+)\s*$", line
            )
            if not m:
                continue
            name, cpu, _mem = m.groups()
            cpu_m = parse_cpu_m(cpu)
            if name.startswith("app-"):
                cur_app += cpu_m
            elif name.startswith("proxy-"):
                cur_proxy += cpu_m
    if cur_app is not None and (cur_app or cur_proxy):
        snapshots.append((cur_app, cur_proxy))
    return snapshots


def load_row(out_dir, mode, run):
    summary_path = os.path.join(out_dir, f"{mode}-{run}.json")
    top_path = os.path.join(out_dir, f"top-{mode}-{run}.txt")
    if not os.path.exists(summary_path) or not os.path.exists(top_path):
        return None
    metrics = json.load(open(summary_path, encoding="utf-8"))["metrics"]
    req_rate = metrics.get("http_reqs", {}).get("rate", 0.0)
    fail_rate = metrics.get("http_req_failed", {}).get("value", 0.0)
    p95 = metrics.get("http_req_duration", {}).get("p(95)", 0.0)
    dropped = metrics.get("dropped_iterations", {}).get("count", 0)
    req_count = metrics.get("http_reqs", {}).get("count", 0)
    snaps = parse_top(top_path)
    if snaps:
        app_cpu = statistics.mean(s[0] for s in snaps)
        proxy_cpu = statistics.mean(s[1] for s in snaps)
    else:
        app_cpu = proxy_cpu = 0.0
    return {
        "mode": mode,
        "run": run,
        "success_tps": req_rate * (1.0 - fail_rate),
        "req_rate": req_rate,
        "p95_ms": p95,
        "error_pct": fail_rate * 100.0,
        "app_cpu_m": app_cpu,
        "nginx_cpu_m": proxy_cpu,
        "dropped": dropped,
        "requests": req_count,
        "samples": len(snaps),
    }


def fmt(x, nd=1):
    return f"{x:.{nd}f}".replace(".", ",")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/lr7")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--csv", default=None)
    args = ap.parse_args()

    rows = []
    for mode, _label in MODES:
        for run in range(1, args.runs + 1):
            row = load_row(args.out, mode, run)
            if row:
                rows.append(row)

    if not rows:
        print(f"Немає результатів у {args.out}", file=sys.stderr)
        sys.exit(1)

    print("| Ingress | Повтор | Успішні TPS | p95, мс | Помилки, % | CPU Nginx, m | CPU app (сума), m | Загублено |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        label = dict(MODES)[r["mode"]]
        print(
            f"| {label} | {r['run']} | {fmt(r['success_tps'])} | {fmt(r['p95_ms'])} "
            f"| {fmt(r['error_pct'], 2)} | {fmt(r['nginx_cpu_m'])} "
            f"| {fmt(r['app_cpu_m'])} | {int(r['dropped'])} |"
        )

    print()
    print("| Ingress | Повторів | TPS сер./мін–макс | p95 сер., мс | Помилки сер., % | CPU Nginx сер., m | CPU app сер., m |")
    print("|---|---:|---|---:|---:|---:|---:|")
    for mode, label in MODES:
        mrows = [r for r in rows if r["mode"] == mode]
        if not mrows:
            continue
        tps = [r["success_tps"] for r in mrows]
        p95 = [r["p95_ms"] for r in mrows]
        err = [r["error_pct"] for r in mrows]
        nginx = [r["nginx_cpu_m"] for r in mrows]
        app = [r["app_cpu_m"] for r in mrows]
        print(
            f"| {label} | {len(mrows)} | {fmt(statistics.mean(tps))} "
            f"({fmt(min(tps))}–{fmt(max(tps))}) | {fmt(statistics.mean(p95))} "
            f"| {fmt(statistics.mean(err), 2)} | {fmt(statistics.mean(nginx))} "
            f"| {fmt(statistics.mean(app))} |"
        )

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
