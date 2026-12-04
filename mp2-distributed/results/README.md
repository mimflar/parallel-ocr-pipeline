# MP2 results

Recorded on 2026-12-04 on the group's three VMs. Each VM runs Ubuntu 24.04 with 2 CPU cores, 4 GB RAM and Tesseract 5.3.4.

| Role | VM | Internal IP |
|---|---|---|
| Master | csc611m-07-server0 | 10.20.201.54 |
| Worker node 1 | csc611m-07-server1 | 10.20.201.55 |
| Worker node 2 | csc611m-07-server2 | 10.20.201.56 |

All 100 images were processed in every run. Average character accuracy was 93.84%.

## demo/

A regular run with the spec's config files and no arguments: `python mp2-distributed/master.py` and `python mp2-distributed/worker.py`, using `master_config.txt` and `worker_config.txt`. That's 2 worker nodes with `n_workers=2` each. Both workers were started first and connected as soon as the master was up.

- 100/100 images in 3.23 s.
- server1 processed 42 images and server2 processed 58.
- 0 requeued, 93.84% average character accuracy.

The spec's `master_config.txt` does not make the master wait for every node, so it starts handing out images as soon as the first worker connects. Here server2 connected a moment before server1. Workers pull tasks as they finish them, so server2 got a short head start, and that shows in the 42/58 split and in the time being longer than the benchmark's 2.73 s for the same setup. The benchmark used `expected_nodes` so every node was working when its timer started.

`ocr_results.csv` is the output CSV to submit: IDs 1–100, each image exactly once, sorted by ID. The console output of each node is in `master.log`, `server1.log` and `server2.log`.

## benchmark/

There were 18 runs: for each `n_workers` setting (1, 2 and 3 processes per node), 3 runs with 1 worker node and 3 runs with 2 worker nodes. They used the config files in `mp2-distributed/configs/`. T1 is the 1-node time with the same `n_workers`.

| Processes/node | Nodes | Avg time (s) | Speedup S = T1/Tn | Efficiency E = S/n |
|---|---|---|---|---|
| 1 | 1 | 10.80 | 1.00 | 1.00 |
| 1 | 2 | 5.46 | 1.98 | 0.99 |
| 2 | 1 | 5.41 | 1.00 | 1.00 |
| 2 | 2 | 2.73 | 1.98 | 0.99 |
| 3 | 1 | 3.71 | 1.00 | 1.00 |
| 3 | 2 | 1.94 | 1.91 | 0.96 |

- Fastest overall: 2 nodes × 3 processes per node, 1.94 s.
- Most efficient multi-node setup: 2 nodes × 2 processes per node (E = 0.99). This matches each VM's 2 cores.

Files:

- `benchmark_runs.csv`: the master's log of every run, including the images each node processed.
- `summary.txt`: output of `benchmark.py`.
- `benchmark.png`: time, speedup and efficiency chart.
- `logs/`: console output of the master and each worker for every run. The run number, node count and processes are in each file name.

## fault_tolerance/

A run with 2 nodes × 2 processes, using `worker_fault.txt`, which adds 0.5 s per image. About 6 s in, server2's worker was sent SIGINT (the same as Ctrl+C):

- The master requeued the two images server2 was working on, task 39 (img0039.png) and task 40 (img0040.png).
- server1 finished the remaining images. Final split: server1 82 images, server2 18.
- `ocr_results_fault.csv` has all 100 images, IDs 1–100, each exactly once.

Files: `master.log`, `server1.log`, `server2.log` and `ocr_results_fault.csv`.
