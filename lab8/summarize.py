#!/usr/bin/env python3
"""ЛР8: зведення результатів k6 + Prometheus у таблицю для різних конфігурацій."""
import argparse
import glob
import json
import os

LABELS_ORDER = ['baseline', 'tuned-v1', 'tuned-v2', 'tuned-v3', 'final-1', 'final-2', 'final-3']


def fmt(x, nd=1):
    return f'{x:.{nd}f}'.replace('.', ',')


def load(label, out_dir):
    k6_path = os.path.join(out_dir, f'{label}-k6.json')
    prom_path = os.path.join(out_dir, f'{label}-prom.json')
    if not os.path.exists(k6_path) or not os.path.exists(prom_path):
        return None
    m = json.load(open(k6_path, encoding='utf-8'))['metrics']
    req_rate = m.get('http_reqs', {}).get('rate', 0.0)
    fail = m.get('http_req_failed', {}).get('value', 0.0)
    p = json.load(open(prom_path, encoding='utf-8'))
    g = p['groups']
    return {
        'label': label,
        'tps': req_rate * (1 - fail),
        'p95': m.get('http_req_duration', {}).get('p(95)', 0.0),
        'err': fail * 100.0,
        'dropped': m.get('dropped_iterations', {}).get('count', 0),
        'app_cpu': g['app']['cpu_m']['mean'],
        'app_cpu_max': g['app']['cpu_m']['max'],
        'db_cpu': g['db']['cpu_m']['mean'],
        'proxy_cpu': g['proxy']['cpu_m']['mean'],
        'app_mem': g['app']['mem_mib']['mean'],
        'db_mem': g['db']['mem_mib']['mean'],
        'proxy_mem': g['proxy']['mem_mib']['mean'],
        'app_thr': g['app']['cpu_throttled_pct']['mean'] * 100.0,
        'db_thr': g['db']['cpu_throttled_pct']['mean'] * 100.0,
        'proxy_thr': g['proxy']['cpu_throttled_pct']['mean'] * 100.0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='results/lr8')
    args = ap.parse_args()

    labels = []
    for path in glob.glob(os.path.join(args.out, '*-k6.json')):
        label = os.path.basename(path)[:-len('-k6.json')]
        labels.append(label)
    labels = sorted(set(labels), key=lambda x: (LABELS_ORDER.index(x) if x in LABELS_ORDER else 99, x))

    rows = [r for r in (load(lbl, args.out) for lbl in labels) if r]
    if not rows:
        print('Немає результатів')
        return

    headers = [
        'Конфігурація', 'TPS', 'p95, мс', 'Помилки, %', 'Dropped',
        'CPU app, m', 'CPU db, m', 'CPU proxy, m',
        'RAM app, MiB', 'RAM db, MiB', 'RAM proxy, MiB',
        'Thr app/db/proxy, %',
    ]
    print('| ' + ' | '.join(headers) + ' |')
    print('|' + '|'.join(['---'] * len(headers)) + '|')
    for r in rows:
        print('| ' + ' | '.join([
            r['label'],
            fmt(r['tps']),
            fmt(r['p95']),
            fmt(r['err'], 2),
            str(int(r['dropped'])),
            fmt(r['app_cpu']),
            fmt(r['db_cpu']),
            fmt(r['proxy_cpu']),
            fmt(r['app_mem']),
            fmt(r['db_mem']),
            fmt(r['proxy_mem']),
            f"{fmt(r['app_thr'], 2)}/{fmt(r['db_thr'], 2)}/{fmt(r['proxy_thr'], 2)}",
        ]) + ' |')


if __name__ == '__main__':
    main()
