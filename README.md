# Parallel and Distributed OCR Pipeline

CSC611M machine projects:

- `mp1-parallel/`: MP1, a multiprocess OCR pipeline on a single machine.
- `mp2-distributed/`: MP2, the same pipeline split into one master node and several worker nodes that talk only over TCP sockets.

Shared files at the repo root:

- `dataset/`: the 100 test images and `labels.txt` (expected text per image).
- `tessdata/`: the Tesseract English model. Both projects find it automatically.

All scripts work out paths from their own location, so they can be started from any folder. Relative paths inside a config file are taken from the folder that holds that config file.

## Setup (every machine)

1. Install Tesseract OCR and make sure `tesseract` is on PATH.
   - Windows: the [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki), then add `C:\Program Files\Tesseract-OCR` to PATH.
   - macOS: `brew install tesseract`
   - Linux: `sudo apt install tesseract-ocr`
2. Install the Python packages:

   ```bash
   pip install -r requirements.txt
   ```

3. Copy this repo onto the machine. Worker nodes need `mp2-distributed/` and `tessdata/`. Only the master needs `dataset/`.

## MP1: parallel pipeline

Edit `mp1-parallel/config.txt`:

```
image_dir=../dataset
n_workers=2
```

```bash
python mp1-parallel/main.py        # one run, writes mp1-parallel/ocr_results.csv
python mp1-parallel/benchmark.py   # 1/2/4/8 workers, writes mp1-parallel/benchmark.png
```

## MP2: distributed pipeline

### How it works

- The **master** (`master.py`) is the only node with the images. It keeps each image in one of three states: pending, in progress (and on which node), or completed. All of that state is behind one `threading.Condition`, and each worker connection is served by its own thread.
- Each **worker node** (`worker.py`) starts `n_workers` processes. Each process opens its own connection to the master and loops:
  1. Ask for a task.
  2. Receive the image bytes.
  3. Preprocess the image: flatten transparency, convert to grayscale, autocontrast.
  4. Run Tesseract on it.
  5. Send the text and processing time back.

  The node's processes share one image counter, an `mp.Value` protected by its lock.
- **Protocol** (`protocol.py`): every message is a length-prefixed JSON header, plus the raw image bytes for tasks. Message types are `HELLO`, `REQUEST_TASK`, `TASK`, `RESULT` and `SHUTDOWN`.
- **Fault tolerance**: if a worker's connection drops, or it sends nothing for 30 s, the master puts that worker's unfinished image back at the front of the queue. A result is only accepted from the connection that holds that task, and only once, so each image appears in the output exactly once.
- **Shutdown**: when every image is completed, each worker's next request is answered with `SHUTDOWN`. The worker processes exit, the master joins all its connection threads, then writes `ocr_results.csv` sorted by ID.

### Configuration

`mp2-distributed/master_config.txt`:

```
image_dir=../dataset
port=5000
```

`mp2-distributed/worker_config.txt`:

```
master_host=10.20.201.54
master_port=5000
n_workers=5
```

`n_workers=5` was the fastest setting in our benchmark (see Benchmark below).

These are the files the spec asks for, and they are used when no argument is given. Optional extra keys:

- Master: `expected_nodes=N` waits for N worker nodes before handing out work (default 1).
- Worker: `node_name=...` sets the name shown on the master (default: hostname).
- Worker: `task_delay_ms=500` slows each image down, for the fault-tolerance demo.

Either program also takes a config path as its first argument, for example `python worker.py other_config.txt`.

### Running

On the master machine (open the port in the firewall):

```bash
python mp2-distributed/master.py
```

On each worker machine:

```bash
python mp2-distributed/worker.py
```

Workers retry the connection for about 30 s, so the master and workers can be started in either order. When the run finishes, the master prints:

- the total time
- how many images each node processed
- how many images were requeued
- the average character accuracy against `labels.txt`

The results go to `mp2-distributed/ocr_results.csv`.

### Benchmark

Every completed run is appended to `mp2-distributed/benchmark_runs.csv` on the master. Ready-made config files for each kind of run are in `mp2-distributed/configs/`:

| File | Used on | Setting |
|---|---|---|
| `master_1node.txt`, `master_2nodes.txt` | Master | `expected_nodes` = 1 or 2 |
| `worker_1proc.txt` … `worker_6proc.txt` | Workers | `n_workers` = 1 to 6 |
| `worker_fault.txt` | Workers | `n_workers=2` plus `task_delay_ms=500`, for the fault demo |

Pass the file as an argument, for example `python mp2-distributed/master.py mp2-distributed/configs/master_2nodes.txt`.

To benchmark:

1. Use the same `n_workers` on every worker node.
2. For each `n_workers` setting, do runs with 1 worker node and with 2 worker nodes, setting `expected_nodes` to the node count. Repeat each a few times.
3. Run:

   ```bash
   python mp2-distributed/benchmark.py
   ```

For each `n_workers` setting it prints the average time, speedup S = T1 / Tn and efficiency E = S / n, where T1 is the 1-node time with the same `n_workers`. It names the fastest setting overall and the most efficient multi-node one, and saves `mp2-distributed/benchmark.png`. Runs with requeued images (fault demos) are skipped.

To summarize a saved run log instead, pass its path. The graph is saved next to it:

```bash
python mp2-distributed/benchmark.py mp2-distributed/results/benchmark_1to6/benchmark_runs.csv
```

Our results from the VMs are in `mp2-distributed/results/` (see its README). The fastest setup was 2 worker nodes × 5 processes per node: 1.85 s for 100 images, compared with 10.80 s for 1 node × 1 process.

### Fault-tolerance demo

1. Set `task_delay_ms=500` on the workers so the run takes long enough.
2. Start the master and two worker nodes.
3. Partway through, stop one node: press Ctrl+C, kill the process, or shut down the VM.

The master logs `Lost worker on ...` and `Requeued task ...`, the surviving node finishes the remaining images, and the CSV still has every image exactly once. If a VM is powered off without closing its connections, the master notices after the 30 s timeout.
