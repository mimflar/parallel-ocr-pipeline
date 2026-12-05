# MP2 results

Recorded on 2026-12-04 on the group's three VMs. Each VM runs Ubuntu 24.04 with 2 CPU cores, 4 GB RAM and Tesseract 5.3.4.

| Role | VM | Internal IP |
|---|---|---|
| Master | csc611m-07-server0 | 10.20.201.54 |
| Worker node 1 | csc611m-07-server1 | 10.20.201.55 |
| Worker node 2 | csc611m-07-server2 | 10.20.201.56 |

All 100 images were processed in every run. Average character accuracy was 93.84%.

## demo/

This is a regular run with the spec's config files and no arguments: `python mp2-distributed/master.py` and `python mp2-distributed/worker.py`, using `master_config.txt` and `worker_config.txt`. There were 2 worker nodes, each with `n_workers=5`, the fastest setting in the benchmark. Recorded on 2026-12-05. Both workers were started first and connected as soon as the master was up.

- 100/100 images in 1.87 s.
- server1 processed 50 images and server2 processed 50.
- 0 requeued, and 93.84% average character accuracy.

The spec's `master_config.txt` doesn't make the master wait for every node, so it starts handing out images as soon as the first worker connects. Workers pull tasks as they finish them, so the split between nodes can differ from run to run. An earlier demo with `n_workers=2` (2026-12-04, in the git history) split 42/58 and took 3.23 s. The extracted text was identical in both runs.

`ocr_results.csv` is the output CSV to submit. It has IDs 1–100 sorted by ID, with each image exactly once. The console output of each node is in `master.log`, `server1.log` and `server2.log`.

## benchmark_1to6/ (final benchmark)

This combines the 18 runs in `benchmark/` (1–3 processes per node, 2026-12-04) with the 18 runs for 4–6 processes in `benchmark_4to6/` (2026-12-05). That's 3 runs with 1 worker node and 3 with 2 for every `n_workers` setting from 1 to 6. T1 is the 1-node time with the same `n_workers`.

| Processes/node | 1 node (s) | 2 nodes (s) | Speedup S = T1/Tn | Efficiency E = S/n |
|---|---|---|---|---|
| 1 | 10.80 | 5.46 | 1.98 | 0.99 |
| 2 | 5.41 | 2.73 | 1.98 | 0.99 |
| 3 | 3.71 | 1.94 | 1.91 | 0.96 |
| 4 | 3.79 | 1.92 | 1.97 | 0.99 |
| 5 | 3.66 | 1.85 | 1.98 | 0.99 |
| 6 | 3.77 | 1.92 | 1.96 | 0.98 |

- **Optimal: 2 nodes × 5 processes per node, at 1.85 s.** That's 5.8x faster than 1 node × 1 process (10.80 s). The 40 extra runs in `benchmark_extra10/` confirm this: 5 was fastest in 9 of 10 rounds.
- **Lighter option: 2 nodes × 3 processes per node, at 1.94 s (5.6x).** That's 95% of the best speedup with 40% fewer processes per node.
- Up to 3 processes per node, each extra process cuts the time a lot. After that the time levels off at about 3.7 s on 1 node and 1.9 s on 2 nodes, because each VM has only 2 cores. 5 processes is about 0.1 s (5%) faster than 3, and 6 is slower again.
- A second node gives close to the ideal 2x speedup at every setting (1.91–1.98x).

Files: `benchmark_runs.csv` (all 36 runs), `summary.txt` (output of `benchmark.py`) and `benchmark.png`. The console logs are in the two folders below.

## benchmark/

These are the first 18 runs, from 2026-12-04: 1, 2 and 3 processes per node, with 3 runs on 1 worker node and 3 on 2 for each. They used the config files in `mp2-distributed/configs/`.

Files:

- `benchmark_runs.csv`: the master's log of every run, including the images each node processed.
- `summary.txt`: output of `benchmark.py` for these runs only.
- `benchmark.png`: time, speedup and efficiency chart.
- `logs/`: console output of the master and each worker for every run. Each file name has the run number, node count and processes.

## benchmark_4to6/

These are extra runs from 2026-12-05 for 4, 5 and 6 processes per node, using `configs/worker_4proc.txt`, `worker_5proc.txt` and `worker_6proc.txt`. The 1 and 3 process settings were also run again as a same-day check. They came within 0.05 s of the first benchmark (1 process: 10.80 s and 5.48 s; 3 processes: 3.76 s and 1.95 s), so the two days can be combined.

Files: `benchmark_runs.csv` (all 30 runs, including the check), `summary.txt`, `benchmark.png`, and `logs/` with the master and worker output for every run. Each file name is `p<processes>_n<nodes>_r<run>`.

## benchmark_extra10/

These are 40 extra 2-node runs from 2026-12-05, to check that 5 processes per node really is fastest. There were 10 rounds, and each round ran 3, 4, 5 and 6 processes once, so any slow drift on the VMs affected every setting equally.

| Processes/node | Runs | Mean (s) | Std dev (s) | Min–max (s) |
|---|---|---|---|---|
| 3 | 10 | 1.939 | 0.021 | 1.907–1.976 |
| 4 | 10 | 1.943 | 0.046 | 1.901–2.050 |
| 5 | 10 | **1.856** | 0.022 | 1.833–1.908 |
| 6 | 10 | 1.897 | 0.018 | 1.862–1.926 |

- 5 processes was the fastest in 9 of the 10 rounds. 6 won the other one.
- 5 was faster than 3 by 4.5%, than 4 by 4.7% and than 6 by 2.2%. The run-to-run spread is about 0.02 s, so these gaps are clearly larger than the noise (Welch t from 4.7 to 8.8).
- This confirms the 3-run result: 2 nodes × 5 processes is the optimal configuration. The margin over 3 processes is small, though.

Files: `benchmark_runs.csv`, `summary.txt`, and `logs/` with the master and worker output for every run.

## fault_tolerance/

A run with 2 nodes × 2 processes, using `worker_fault.txt`, which adds 0.5 s per image. About 6 s in, server2's worker was sent SIGINT (the same as Ctrl+C):

- The master requeued the two images server2 was working on, task 39 (img0039.png) and task 40 (img0040.png).
- server1 finished the remaining images. Final split: server1 82 images, server2 18.
- `ocr_results_fault.csv` has all 100 images, IDs 1–100, each exactly once.

Files: `master.log`, `server1.log`, `server2.log` and `ocr_results_fault.csv`.
