#!/usr/bin/env python3
"""ЛР8: вибірка метрик CPU/пам'яті/троттлінгу з Prometheus за інтервал тесту k6."""
import argparse
import json
import sys
import urllib.parse
import urllib.request
from collections import defaultdict

POD_RE = 'app-.*|db-.*|proxy-.*'
SELECTOR = f'namespace="ais-lab6",container!="",pod=~"{POD_RE}"'

QUERIES = {
    'cpu': f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{SELECTOR}}}[1m]))',
    'mem': f'sum by (pod) (container_memory_working_set_bytes{{{SELECTOR}}})',
    'throttled': f'sum by (pod) (rate(container_cpu_cfs_throttled_periods_total{{{SELECTOR}}}[1m]))',
    'periods': f'sum by (pod) (rate(container_cpu_cfs_periods_total{{{SELECTOR}}}[1m]))',
}


def prom_query_range(prom_url, query, start, end, step):
    params = {
        'query': query,
        'start': f'{start:.3f}',
        'end': f'{end:.3f}',
        'step': f'{step}s',
    }
    url = prom_url.rstrip('/') + '/api/v1/query_range?' + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.load(resp)
    if data.get('status') != 'success':
        raise RuntimeError(f'Prometheus error for {query}: {data}')
    return data['data']['result']


def parse_results(result):
    """dict: pod -> [(timestamp, value), ...]"""
    out = {}
    for item in result:
        pod = item.get('metric', {}).get('pod', '?')
        points = []
        for ts, val in item.get('values', []):
            try:
                fv = float(val)
            except (TypeError, ValueError):
                continue
            if fv != fv:  # NaN
                continue
            points.append((round(float(ts), 3), fv))
        if points:
            out[pod] = points
    return out


def combine(series_by_pod, prefix):
    by_ts = defaultdict(float)
    for pod, points in series_by_pod.items():
        if pod.startswith(prefix):
            for ts, val in points:
                by_ts[ts] += val
    return sorted(by_ts.items())


def stat(points, scale=1.0):
    vals = [v * scale for _, v in points]
    if not vals:
        return {'mean': 0.0, 'max': 0.0, 'min': 0.0, 'points': 0}
    return {
        'mean': sum(vals) / len(vals),
        'max': max(vals),
        'min': min(vals),
        'points': len(vals),
    }


def ratio(thr_points, per_points, prefix):
    thr = dict(combine(thr_points, prefix))
    per = dict(combine(per_points, prefix))
    ratios = []
    for ts in sorted(set(thr) & set(per)):
        if per[ts] > 0:
            ratios.append(thr[ts] / per[ts])
    if not ratios:
        return {'mean': 0.0, 'max': 0.0, 'points': 0}
    return {
        'mean': sum(ratios) / len(ratios),
        'max': max(ratios),
        'points': len(ratios),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', type=float, required=True)
    ap.add_argument('--end', type=float, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--prom-url', default='http://127.0.0.1:19090')
    ap.add_argument('--step', type=int, default=5)
    ap.add_argument('--pods', default='',
                    help='через кому: враховувати лише ці поди (актуальні на момент тесту)')
    args = ap.parse_args()

    allowed = {p.strip() for p in args.pods.split(',') if p.strip()}

    raw = {}
    for name, query in QUERIES.items():
        raw[name] = parse_results(
            prom_query_range(args.prom_url, query, args.start, args.end, args.step)
        )
        if allowed:
            raw[name] = {pod: pts for pod, pts in raw[name].items() if pod in allowed}

    result = {
        'start': args.start,
        'end': args.end,
        'step': args.step,
        'prom_url': args.prom_url,
        'pods_filter': sorted(allowed),
        'groups': {},
        'pods': {},
    }

    for group, prefix in [('app', 'app-'), ('db', 'db-'), ('proxy', 'proxy-')]:
        cpu_pts = combine(raw['cpu'], prefix)
        mem_pts = combine(raw['mem'], prefix)
        result['groups'][group] = {
            'cpu_m': stat(cpu_pts, 1000.0),
            'mem_mib': stat(mem_pts, 1.0 / (1024 * 1024)),
            'cpu_throttled_pct': ratio(raw['throttled'], raw['periods'], prefix),
        }

    pods = sorted(set().union(*[set(v) for v in raw.values()]))
    for pod in pods:
        result['pods'][pod] = {
            'cpu_m': stat(raw['cpu'].get(pod, []), 1000.0),
            'mem_mib': stat(raw['mem'].get(pod, []), 1.0 / (1024 * 1024)),
        }

    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    g = result['groups']
    print(
        f"Prometheus [{args.start:.0f}..{args.end:.0f}]: "
        f"app CPU {g['app']['cpu_m']['mean']:.1f}m (max {g['app']['cpu_m']['max']:.1f}m), "
        f"db CPU {g['db']['cpu_m']['mean']:.1f}m (max {g['db']['cpu_m']['max']:.1f}m), "
        f"proxy CPU {g['proxy']['cpu_m']['mean']:.1f}m; "
        f"app RAM {g['app']['mem_mib']['mean']:.1f}MiB, "
        f"db RAM {g['db']['mem_mib']['mean']:.1f}MiB, "
        f"proxy RAM {g['proxy']['mem_mib']['mean']:.1f}MiB; "
        f"throttled app/db/proxy: "
        f"{g['app']['cpu_throttled_pct']['mean']*100:.2f}%/"
        f"{g['db']['cpu_throttled_pct']['mean']*100:.2f}%/"
        f"{g['proxy']['cpu_throttled_pct']['mean']*100:.2f}%"
    )


if __name__ == '__main__':
    main()
