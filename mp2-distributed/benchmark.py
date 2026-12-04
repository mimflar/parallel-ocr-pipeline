"""Summarises the runs the master logged in benchmark_runs.csv.

Run the master once per configuration (1 node, 2 nodes, ...), with the same n_workers on
every node and expected_nodes set to the number of nodes, then run this script.
Runs where an image was requeued (fault-tolerance demos) are left out.
"""
import os
import csv
import sys
from collections import defaultdict

from common import BASE_DIR

RUN_LOG_FILE = os.path.join(BASE_DIR, 'benchmark_runs.csv')
GRAPH_FILE = os.path.join(BASE_DIR, 'benchmark.png')


def load_runs():
    if not os.path.exists(RUN_LOG_FILE):
        sys.exit(f"No runs logged yet: {RUN_LOG_FILE} does not exist. Run master.py first.")
    runs = defaultdict(lambda: defaultdict(list))  # processes_per_node -> nodes -> [elapsed]
    with open(RUN_LOG_FILE, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if int(row['requeued']) > 0 or '/' in row['processes_per_node']:
                continue  # skip fault runs and runs where nodes had different configs
            runs[row['processes_per_node']][int(row['nodes'])].append(float(row['elapsed_s']))
    return runs


def main():
    runs = load_runs()
    if not runs:
        sys.exit("No usable runs (all had requeues or mixed node configurations).")

    # Use the per-node configuration with the most runs logged
    procs = max(runs, key=lambda p: sum(len(v) for v in runs[p].values()))
    by_nodes = runs[procs]
    if 1 not in by_nodes:
        sys.exit(f"No 1-node run with {procs} process(es) per node; T1 is needed for speedup.")

    nodes = sorted(by_nodes)
    avg_time = {n: sum(by_nodes[n]) / len(by_nodes[n]) for n in nodes}
    t1 = avg_time[1]
    speedup = {n: t1 / avg_time[n] for n in nodes}   # S = T1 / Tn
    efficiency = {n: speedup[n] / n for n in nodes}  # E = S / n

    print(f"Benchmark summary ({procs} worker process(es) per node)")
    print(f"{'Nodes':<6} | {'Runs':<5} | {'Avg Time (s)':<13} | {'Speedup S':<10} | {'Efficiency E':<12}")
    for n in nodes:
        print(f"{n:<6} | {len(by_nodes[n]):<5} | {avg_time[n]:<13.2f} | {speedup[n]:<10.2f} | {efficiency[n]:<12.2f}")

    fastest = min(nodes, key=lambda n: avg_time[n])
    print(f"\nFastest configuration: {fastest} node(s) "
          f"(S = {speedup[fastest]:.2f}, E = {efficiency[fastest]:.2f})")
    multi = [n for n in nodes if n > 1]
    if multi:
        best_e = max(multi, key=lambda n: efficiency[n])
        print(f"Most efficient multi-node configuration: {best_e} node(s) (E = {efficiency[best_e]:.2f})")

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(13, 4))
    ax1.plot(nodes, [avg_time[n] for n in nodes], marker='o', color='black')
    ax1.set_title('Average time')
    ax1.set_ylabel('Seconds')

    ax2.plot(nodes, [speedup[n] for n in nodes], marker='o', color='black', label='Measured')
    ax2.plot(nodes, nodes, linestyle='--', color='gray', label='Ideal')
    ax2.set_title('Speedup S = T1 / Tn')
    ax2.legend()

    ax3.plot(nodes, [efficiency[n] for n in nodes], marker='o', color='black')
    ax3.axhline(1.0, linestyle='--', color='gray')
    ax3.set_title('Efficiency E = S / n')
    ax3.set_ylim(0, 1.1)

    for ax in (ax1, ax2, ax3):
        ax.set_xlabel('Worker nodes')
        ax.set_xticks(nodes)
        ax.grid(alpha=0.3)

    plt.tight_layout()
    plt.savefig(GRAPH_FILE, dpi=150)
    print(f"\nGraph saved to {GRAPH_FILE}")


if __name__ == '__main__':
    main()
