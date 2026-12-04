import os
import sys
import csv
import time
import socket
import threading
from collections import deque, Counter
from datetime import datetime

from common import BASE_DIR, load_config, resolve_path, config_path_from_args
from protocol import send_msg, recv_msg

SOCKET_TIMEOUT = 30.0  # a worker that sends nothing for this long is treated as failed
IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.tiff', '.bmp')
OUTPUT_FILE = os.path.join(BASE_DIR, 'ocr_results.csv')
RUN_LOG_FILE = os.path.join(BASE_DIR, 'benchmark_runs.csv')


def load_master_config(config_path):
    config = load_config(config_path)
    config_dir = os.path.dirname(config_path)
    image_dir = resolve_path(config['image_dir'], config_dir)
    port = int(config['port'])
    # Optional: wait until this many worker nodes have connected before handing out work
    expected_nodes = int(config.get('expected_nodes', 1))
    return image_dir, port, expected_nodes


def load_labels(image_dir):
    """Reads labels.txt (filename,word) if present, for the accuracy check."""
    labels = {}
    labels_path = os.path.join(image_dir, 'labels.txt')
    if os.path.exists(labels_path):
        with open(labels_path, 'r', encoding='utf-8') as f:
            for line in f:
                parts = line.strip().split(',')
                if len(parts) == 2 and parts[0] != 'filename':
                    labels[parts[0].strip()] = parts[1].strip()
    return labels


def levenshtein(s1, s2):
    if len(s1) < len(s2):
        s1, s2 = s2, s1
    previous = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        current = [i + 1]
        for j, c2 in enumerate(s2):
            current.append(min(previous[j + 1] + 1, current[j] + 1, previous[j] + (c1 != c2)))
        previous = current
    return previous[-1]


def char_accuracy(expected, extracted):
    """Share of characters recognized correctly, from the edit distance."""
    if not expected and not extracted:
        return 100.0
    if not expected or not extracted:
        return 0.0
    max_len = max(len(expected), len(extracted))
    return (max_len - levenshtein(expected, extracted)) / max_len * 100


class MasterState:
    """All state shared by the master's connection threads. Every access goes through self.cond."""

    def __init__(self, image_dir, expected_nodes):
        self.cond = threading.Condition()
        self.pending = deque()       # (task_id, filename, filepath) waiting to be assigned
        self.in_progress = {}        # task_id -> (filename, filepath, node)
        self.results = {}            # task_id -> (filename, text, time_ms); completed tasks
        self.node_connections = Counter()  # node -> worker processes that connected from it
        self.node_completed = Counter()    # node -> images it finished
        self.requeued = 0
        self.expected_nodes = expected_nodes
        self.started = False
        self.stopping = False        # set on Ctrl+C so blocked threads can exit
        self.start_time = None
        self.end_time = None

        # IDs are assigned in sorted filename order so they are sequential and repeatable
        current_id = 1
        for filename in sorted(os.listdir(image_dir)):
            if filename.lower().endswith(IMAGE_EXTENSIONS):
                self.pending.append((current_id, filename, os.path.join(image_dir, filename)))
                current_id += 1
        self.total_tasks = len(self.pending)

    def _done(self):
        return len(self.results) >= self.total_tasks

    def is_done(self):
        with self.cond:
            return self._done()

    def register_worker(self, node):
        """Records a worker process; opens the start gate once enough distinct nodes have joined."""
        with self.cond:
            self.node_connections[node] += 1
            nodes = len(self.node_connections)
            if self.started:
                status = f"{nodes} node(s) connected"
            else:
                status = f"{nodes} of {self.expected_nodes} node(s) needed to start"
            print(f"[Master] Worker process from node '{node}' joined ({status}).")
            if not self.started and nodes >= self.expected_nodes:
                self.started = True
                self.start_time = time.perf_counter()
                print(f"[Master] {nodes} node(s) connected. Starting distribution of {self.total_tasks} images.")
                self.cond.notify_all()

    def get_task(self, node):
        """Blocks until a task is available. Returns None when every image is done."""
        with self.cond:
            while True:
                if self._done() or self.stopping:
                    return None
                if self.started and self.pending:
                    task_id, filename, filepath = self.pending.popleft()
                    self.in_progress[task_id] = (filename, filepath, node)
                    return task_id, filename, filepath
                # Nothing to hand out yet: either waiting for nodes, or the remaining
                # images are in progress elsewhere and may come back if that worker fails.
                self.cond.wait(timeout=1.0)

    def complete_task(self, task_id, text, time_ms, node):
        with self.cond:
            if task_id in self.results or task_id not in self.in_progress:
                return  # duplicate or unknown result: each image is recorded exactly once
            filename, _, _ = self.in_progress.pop(task_id)
            self.results[task_id] = (filename, text, time_ms)
            self.node_completed[node] += 1
            if self._done():
                self.end_time = time.perf_counter()
                self.cond.notify_all()  # wake threads waiting in get_task so they send SHUTDOWN

    def stop(self):
        with self.cond:
            self.stopping = True
            self.cond.notify_all()

    def requeue_task(self, task_id):
        """Puts an unfinished image back at the front of the queue for another worker."""
        with self.cond:
            if task_id in self.in_progress and task_id not in self.results:
                filename, filepath, node = self.in_progress.pop(task_id)
                self.pending.appendleft((task_id, filename, filepath))
                self.requeued += 1
                print(f"[Master] Requeued task {task_id} ({filename}) from failed worker on '{node}'.")
                self.cond.notify_all()


def handle_worker(conn, addr, state):
    """Serves one worker process for the life of its connection."""
    conn.settimeout(SOCKET_TIMEOUT)
    node = addr[0]
    current_task_id = None

    try:
        msg, _ = recv_msg(conn)
        if msg is None or msg.get('type') != 'HELLO':
            print(f"[Master] Connection from {addr} did not start with HELLO; closing.")
            return
        node = str(msg.get('node') or addr[0])
        state.register_worker(node)

        while True:
            msg, _ = recv_msg(conn)
            if msg is None:
                break  # worker closed the connection

            msg_type = msg.get('type')

            if msg_type == 'REQUEST_TASK':
                task = state.get_task(node)
                if task is None:
                    send_msg(conn, {'type': 'SHUTDOWN'})
                    break

                task_id, filename, filepath = task
                current_task_id = task_id  # set before sending so a failed send is requeued
                with open(filepath, 'rb') as f:
                    img_bytes = f.read()
                send_msg(conn, {'type': 'TASK', 'id': task_id, 'filename': filename}, img_bytes)

            elif msg_type == 'RESULT':
                if msg.get('id') == current_task_id:
                    state.complete_task(current_task_id, msg.get('text', ''), int(msg.get('time_ms', 0)), node)
                    current_task_id = None

    except (OSError, ValueError) as e:  # socket.timeout and connection errors are OSError
        print(f"[Master] Lost worker on '{node}' {addr}: {e}")
    finally:
        # Fault tolerance: an image this worker had not finished goes back to the queue
        if current_task_id is not None:
            state.requeue_task(current_task_id)
        conn.close()


def write_results(state, output_file):
    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['ID', 'Filename', 'Extracted Text', 'Processing Time (ms)'])
        for task_id in sorted(state.results):
            filename, text, time_ms = state.results[task_id]
            writer.writerow([task_id, filename, text, time_ms])


def append_run_log(state, elapsed, avg_accuracy):
    """Appends one line per run so benchmark.py can compute speedup and efficiency."""
    procs = sorted(set(state.node_connections.values()))
    new_file = not os.path.exists(RUN_LOG_FILE)
    with open(RUN_LOG_FILE, 'a', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(['timestamp', 'nodes', 'processes_per_node', 'total_processes',
                             'images', 'elapsed_s', 'avg_accuracy', 'requeued', 'images_per_node'])
        writer.writerow([
            datetime.now().isoformat(timespec='seconds'),
            len(state.node_connections),
            '/'.join(str(p) for p in procs),
            sum(state.node_connections.values()),
            len(state.results),
            f"{elapsed:.3f}",
            f"{avg_accuracy:.2f}" if avg_accuracy is not None else '',
            state.requeued,
            ' '.join(f"{n}:{state.node_completed[n]}" for n in sorted(state.node_connections)),
        ])


def main():
    config_path = config_path_from_args(sys.argv, 'master_config.txt')
    image_dir, port, expected_nodes = load_master_config(config_path)
    state = MasterState(image_dir, expected_nodes)
    print(f"[Master] Loaded {state.total_tasks} images from {image_dir}")
    if state.total_tasks == 0:
        print("[Master] No images found. Exiting.")
        return

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('0.0.0.0', port))
    server.listen(64)
    server.settimeout(1.0)
    print(f"[Master] Listening on 0.0.0.0:{port}, waiting for {expected_nodes} worker node(s)...")

    threads = []
    try:
        while not state.is_done():
            try:
                conn, addr = server.accept()
            except socket.timeout:
                continue
            t = threading.Thread(target=handle_worker, args=(conn, addr, state))
            t.start()
            threads.append(t)
    except KeyboardInterrupt:
        print("[Master] Interrupted. Results so far will be written.")
        state.stop()
    finally:
        server.close()  # stop accepting; nodes that connect now are refused and exit
        for t in threads:
            t.join()    # each worker gets SHUTDOWN (or times out) before its thread ends

    write_results(state, OUTPUT_FILE)

    elapsed = (state.end_time or time.perf_counter()) - state.start_time if state.start_time else 0.0
    labels = load_labels(image_dir)
    scored = [char_accuracy(labels[fn], text) for fn, text, _ in state.results.values() if fn in labels]
    avg_accuracy = sum(scored) / len(scored) if scored else None

    print("-" * 50)
    print(f"[Master] {len(state.results)}/{state.total_tasks} images processed in {elapsed:.2f} s "
          f"by {len(state.node_connections)} node(s).")
    for node in sorted(state.node_connections):
        print(f"[Master]   {node}: {state.node_connections[node]} process(es), "
              f"{state.node_completed[node]} image(s)")
    print(f"[Master] Images requeued after worker failure: {state.requeued}")
    if avg_accuracy is not None:
        print(f"[Master] Average character accuracy: {avg_accuracy:.2f}% over {len(scored)} labelled images")
    print(f"[Master] Results saved to {OUTPUT_FILE}")

    if state.is_done():
        append_run_log(state, elapsed, avg_accuracy)
        print(f"[Master] Run logged to {RUN_LOG_FILE}")
    print("[Master] Shutting down.")


if __name__ == '__main__':
    main()
