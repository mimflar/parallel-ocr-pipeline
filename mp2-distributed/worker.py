import os
import time
import socket
import tempfile
import multiprocessing as mp
import pytesseract
from protocol import send_msg, recv_msg

os.environ["OMP_THREAD_LIMIT"] = "1"

def load_worker_config(config_path="worker_config.txt"):
    config = {}
    with open(config_path, 'r') as f:
        for line in f:
            if '=' in line:
                key, value = line.strip().split('=', 1)
                config[key.strip()] = value.strip()
    return config['master_host'], int(config['master_port']), int(config['n_workers'])

def worker_process(worker_id, master_host, master_port):
    custom_config = r'--tessdata-dir ./tessdata --oem 1 --psm 8 -c tessedit_char_whitelist=abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((master_host, master_port))
        print(f"[Worker-{worker_id}] Connected to master at {master_host}:{master_port}")

        while True:
            send_msg(sock, {"type": "REQUEST_TASK"})
            msg = recv_msg(sock)

            if msg is None or msg.get("type") == "SHUTDOWN":
                print(f"[Worker-{worker_id}] Received SHUTDOWN. Exiting.")
                break

            if msg.get("type") == "TASK":
                task_id = msg["id"]
                filename = msg["filename"]
                img_bytes = msg["bytes"]
                ext = os.path.splitext(filename)[1] or ".png"

                start_time = time.time()

                # Write bytes to a temp file for Tesseract, then clean up
                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
                    tmp.write(img_bytes)
                    tmp_path = tmp.name

                try:
                    extracted_text = pytesseract.image_to_string(tmp_path, config=custom_config).strip()
                finally:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)

                processing_time_ms = int((time.time() - start_time) * 1000)

                send_msg(sock, {
                    "type": "RESULT",
                    "id": task_id,
                    "filename": filename,
                    "text": extracted_text,
                    "time_ms": processing_time_ms
                })

    except (ConnectionRefusedError, ConnectionResetError, BrokenPipeError, OSError) as e:
        print(f"[Worker-{worker_id}] Disconnected from master: {e}")
    finally:
        sock.close()

if __name__ == '__main__':
    master_host, master_port, n_workers = load_worker_config("worker_config.txt")
    print(f"Starting {n_workers} worker process(es) targeting {master_host}:{master_port}...")

    processes = [
        mp.Process(target=worker_process, args=(i + 1, master_host, master_port))
        for i in range(n_workers)
    ]

    for p in processes:
        p.start()
    for p in processes:
        p.join()

    print("All local worker processes terminated cleanly.")