import os
import csv
import time
import socket
import threading
from collections import deque
from protocol import send_msg, recv_msg

SOCKET_TIMEOUT = 30.0  # Reassign task if a worker hangs silently for 30s

def load_master_config(config_path="master_config.txt"):
    config = {}
    with open(config_path, 'r') as f:
        for line in f:
            if '=' in line:
                key, value = line.strip().split('=', 1)
                config[key.strip()] = value.strip()
    return config['image_dir'], int(config['port'])

class MasterState:
    def __init__(self, image_dir, output_file="ocr_results.csv"):
        self.cond = threading.Condition()
        self.pending = deque()
        self.in_progress = {}   # task_id -> (filename, filepath)
        self.completed = set()  # task_ids already written to CSV
        self.output_file = output_file
        self.start_time = None

        # Load all image paths into the pending queue
        current_id = 1
        for filename in sorted(os.listdir(image_dir)):
            if filename.lower().endswith(('.png', '.jpg', '.jpeg', '.tiff', '.bmp')):
                filepath = os.path.join(image_dir, filename)
                self.pending.append((current_id, filename, filepath))
                current_id += 1

        self.total_tasks = len(self.pending)
        print(f"[Master] Loaded {self.total_tasks} images from {image_dir}")

        # Initialize CSV file
        self.csv_file = open(self.output_file, 'w', newline='', encoding='utf-8')
        self.csv_writer = csv.writer(self.csv_file)
        self.csv_writer.writerow(['ID', 'Filename', 'Extracted Text', 'Processing Time (ms)'])

    def get_task(self):
        with self.cond:
            while True:
                # All images finished -> signal shutdown
                if len(self.completed) >= self.total_tasks:
                    return None

                # Assign next pending image
                if self.pending:
                    if self.start_time is None:
                        self.start_time = time.time()
                    task = self.pending.popleft()
                    task_id, filename, filepath = task
                    self.in_progress[task_id] = (filename, filepath)
                    return task

                # Pending is empty, but some tasks are still in_progress.
                # Wait in case a worker fails and a task gets requeued.
                self.cond.wait(timeout=1.0)

    def complete_task(self, task_id, filename, extracted_text, processing_time_ms):
        with self.cond:
            # Guarantee exactly-once output
            if task_id in self.completed:
                return

            self.in_progress.pop(task_id, None)
            self.completed.add(task_id)
            self.csv_writer.writerow([task_id, filename, extracted_text, processing_time_ms])
            self.csv_file.flush()

            if len(self.completed) >= self.total_tasks:
                self.cond.notify_all()

    def requeue_task(self, task_id):
        with self.cond:
            if task_id in self.in_progress and task_id not in self.completed:
                filename, filepath = self.in_progress.pop(task_id)
                self.pending.appendleft((task_id, filename, filepath))
                print(f"[Master] Requeued task {task_id} ({filename}) after worker disconnect.")
                self.cond.notify_all()

    def is_done(self):
        with self.cond:
            return len(self.completed) >= self.total_tasks

    def close(self):
        self.csv_file.close()

def handle_worker(conn, addr, state):
    conn.settimeout(SOCKET_TIMEOUT)
    current_task_id = None
    print(f"[Master] Worker connected from {addr}")

    try:
        while True:
            msg = recv_msg(conn)
            if msg is None:
                break  # Worker disconnected

            msg_type = msg.get("type")

            if msg_type == "REQUEST_TASK":
                task = state.get_task()
                if task is None:
                    send_msg(conn, {"type": "SHUTDOWN"})
                    break

                task_id, filename, filepath = task
                current_task_id = task_id

                # Read raw image bytes to send over the network
                with open(filepath, 'rb') as f:
                    img_bytes = f.read()

                send_msg(conn, {
                    "type": "TASK",
                    "id": task_id,
                    "filename": filename,
                    "bytes": img_bytes
                })

            elif msg_type == "RESULT":
                state.complete_task(
                    msg["id"],
                    msg["filename"],
                    msg["text"],
                    msg["time_ms"]
                )
                current_task_id = None

    except (socket.timeout, ConnectionResetError, BrokenPipeError, OSError) as e:
        print(f"[Master] Connection error with {addr}: {e}")
    finally:
        # Fault tolerance: if this worker died mid-task, put it back in the queue
        if current_task_id is not None:
            state.requeue_task(current_task_id)
        conn.close()

def main():
    image_dir, port = load_master_config("master_config.txt")
    state = MasterState(image_dir)

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", port))
    server.listen(64)
    server.settimeout(1.0)

    print(f"[Master] Listening on 0.0.0.0:{port}...")
    worker_threads = []

    try:
        while not state.is_done():
            try:
                conn, addr = server.accept()
                t = threading.Thread(target=handle_worker, args=(conn, addr, state))
                t.start()
                worker_threads.append(t)
            except socket.timeout:
                continue
    finally:
        # Wait for all active worker threads to receive SHUTDOWN and close
        for t in worker_threads:
            t.join()
        server.close()
        state.close()

    elapsed = time.time() - state.start_time if state.start_time else 0.0
    print(f"[Master] All {state.total_tasks} images processed in {elapsed:.2f} seconds.")
    print("[Master] Results saved to ocr_results.csv. Shutting down.")

if __name__ == '__main__':
    main()