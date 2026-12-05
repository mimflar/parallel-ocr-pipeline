"""Summarises the runs the master logged in benchmark_runs.csv.

For each per-node setting (n_workers), run the master with 1 worker node and with 2+ worker
nodes, using the same n_workers on every node and expected_nodes set to the node count.
Speedup and efficiency are computed against the 1-node run with the same n_workers:
    S = T1 / Tn        E = S / n
Runs where an image was requeued (fault-tolerance demos) are left out.

Usage: python benchmark.py [run_log.csv]
With no argument it reads mp2-distributed/benchmark_runs.csv. The graph is saved as
benchmark.png in the same folder as the run log.
"""
import os
import csv
import sys
from collections import defaultdict

from common import BASE_DIR

DEFAULT_RUN_LOG = os.path.join(BASE_DIR, 'benchmark_runs.csv')


def load_runs(run_log):
    if not os.path.exists(run_log):
        sys.exit(f"No runs logged yet: {run_log} does not exist. Run master.py first.")
    runs = defaultdict(lambda: defaultdict(list))  # processes_per_node -> nodes -> [elapsed]
    with open(run_log, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if int(row['requeued']) > 0 or '/' in row['processes_per_node']:
                continue  # skip fault runs and runs where nodes had different settings
            runs[int(row['processes_per_node'])][int(row['nodes'])].append(float(row['elapsed_s']))
    return runs


def main():
    run_log = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_RUN_LOG
    graph_file = os.path.join(os.path.dirname(run_log), 'benchmark.png')
    runs = load_runs(run_log)
    summary = {}  # (procs, nodes) -> (runs, avg_time, speedup, efficiency)

    print(f"{'Processes/node':<15} | {'Nodes':<6} | {'Runs':<5} | {'Avg Time (s)':<13} | "
          f"{'Speedup S':<10} | {'Efficiency E':<12}")
    for procs in sorted(runs):
        by_nodes = runs[procs]
        if 1 not in by_nodes:
            print(f"{procs:<15} | (no 1-node run, so no T1; skipped)")
            continue
        t1 = sum(by_nodes[1]) / len(by_nodes[1])
        for n in sorted(by_nodes):
            avg = sum(by_nodes[n]) / len(by_nodes[n])
            s = t1 / avg
            e = s / n
            summary[(procs, n)] = (len(by_nodes[n]), avg, s, e)
            print(f"{procs:<15} | {n:<6} | {len(by_nodes[n]):<5} | {avg:<13.2f} | {s:<10.2f} | {e:<12.2f}")

    if not summary:
        sys.exit("No usable runs: each n_workers setting needs at least one 1-node run.")

    fastest = min(summary, key=lambda k: summary[k][1])
    _, t, s, e = summary[fastest]
    print(f"\nFastest overall: {fastest[1]} node(s) x {fastest[0]} process(es) per node "
          f"({t:.2f} s, S = {s:.2f}, E = {e:.2f})")
    multi = [k for k in summary if k[1] > 1]
    if multi:
        best_e = max(multi, key=lambda k: summary[k][3])
        print(f"Most efficient multi-node setup: {best_e[1]} node(s) x {best_e[0]} process(es) per node "
              f"(E = {summary[best_e][3]:.2f})")

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    # x axis: processes per node; one line per worker-node count
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(14, 4))
    all_procs = sorted({p for p, _ in summary})
    for n in sorted({n for _, n in summary}):
        procs = sorted(p for p, m in summary if m == n)
        label = f"{n} worker node(s)"
        ax1.plot(procs, [summary[(p, n)][1] for p in procs], marker='o', label=label)
        if n > 1:
            ax2.plot(procs, [summary[(p, n)][2] for p in procs], marker='o', label=label)
            ax2.axhline(n, linestyle='--', color='gray', label=f"Ideal ({n}x)")
            ax3.plot(procs, [summary[(p, n)][3] for p in procs], marker='o', label=label)

    ax1.set_title('Average time')
    ax1.set_ylabel('Seconds')
    ax1.set_ylim(bottom=0)
    ax2.set_title('Speedup S = T1 / Tn')
    ax2.set_ylim(0, max(n for _, n in summary) * 1.15)
    ax3.axhline(1.0, linestyle='--', color='gray', label='Ideal')
    ax3.set_title('Efficiency E = S / n')
    ax3.set_ylim(0, 1.2)

    for ax in (ax1, ax2, ax3):
        ax.set_xlabel('Processes per node (n_workers)')
        ax.set_xticks(all_procs)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)

    plt.tight_layout()
    plt.savefig(graph_file, dpi=150)
    print(f"\nGraph saved to {graph_file}")


if __name__ == '__main__':
    main()
