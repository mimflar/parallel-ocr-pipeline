import os
import io
import sys
import time
import socket
import multiprocessing as mp

os.environ["OMP_THREAD_LIMIT"] = "1"  # one Tesseract thread per process, so processes do not compete

import pytesseract
from PIL import Image, ImageOps

from common import load_config, config_path_from_args, setup_tessdata
from protocol import send_msg, recv_msg

OCR_CONFIG = r'--oem 1 --psm 8 -c tessedit_char_whitelist=abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
CONNECT_RETRIES = 30  # keep trying for ~30 s in case the master starts after the workers


def load_worker_config(config_path):
    config = load_config(config_path)
    return {
        'master_host': config['master_host'],
        'master_port': int(config['master_port']),
        'n_workers': int(config['n_workers']),
        # Optional: name shown on the master (defaults to this machine's hostname)
        'node_name': config.get('node_name') or socket.gethostname(),
        # Optional: extra delay per image, to make stopping a node mid-run easy to demo
        'task_delay_ms': int(config.get('task_delay_ms', 0)),
    }


def preprocess(img_bytes):
    """Decodes the image in memory and cleans it up for Tesseract."""
    img = Image.open(io.BytesIO(img_bytes)).convert('RGBA')
    background = Image.new('RGBA', img.size, (255, 255, 255, 255))
    background.alpha_composite(img)              # flatten transparency onto white
    gray = background.convert('L')               # grayscale
    return ImageOps.autocontrast(gray, cutoff=1)  # stretch contrast, ignoring speckle outliers


def run_ocr(img_bytes):
    return pytesseract.image_to_string(preprocess(img_bytes), config=OCR_CONFIG).strip()


def connect(host, port, worker_id):
    for attempt in range(CONNECT_RETRIES):
        try:
            return socket.create_connection((host, port), timeout=5)
        except OSError:
            if attempt == 0:
                print(f"[Worker-{worker_id}] Master at {host}:{port} not reachable yet, retrying...")
            time.sleep(1)
    return None


def worker_process(worker_id, cfg, processed):
    sock = connect(cfg['master_host'], cfg['master_port'], worker_id)
    if sock is None:
        print(f"[Worker-{worker_id}] Could not reach master. Exiting.")
        return
    sock.settimeout(None)  # the master may hold a request while it waits for other nodes

    try:
        send_msg(sock, {'type': 'HELLO', 'node': cfg['node_name']})
        print(f"[Worker-{worker_id}] Connected to master at {cfg['master_host']}:{cfg['master_port']}")

        while True:
            send_msg(sock, {'type': 'REQUEST_TASK'})
            msg, payload = recv_msg(sock)

            if msg is None or msg.get('type') == 'SHUTDOWN':
                print(f"[Worker-{worker_id}] Received SHUTDOWN. Exiting.")
                break

            if msg.get('type') == 'TASK':
                start = time.perf_counter()
                try:
                    text = run_ocr(payload)
                except Exception as e:
                    # A bad image must not kill the worker, or it would be requeued forever
                    print(f"[Worker-{worker_id}] OCR failed on {msg['filename']}: {e}")
                    text = ''
                if cfg['task_delay_ms']:
                    time.sleep(cfg['task_delay_ms'] / 1000)
                time_ms = int((time.perf_counter() - start) * 1000)

                send_msg(sock, {'type': 'RESULT', 'id': msg['id'], 'filename': msg['filename'],
                                'text': text, 'time_ms': time_ms})

                # Node-local shared counter, protected by the Value's own lock
                with processed.get_lock():
                    processed.value += 1

    except (OSError, ValueError) as e:
        print(f"[Worker-{worker_id}] Disconnected from master: {e}")
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()


def main():
    config_path = config_path_from_args(sys.argv, 'worker_config.txt')
    cfg = load_worker_config(config_path)
    tessdata = setup_tessdata()
    print(f"[Node {cfg['node_name']}] Starting {cfg['n_workers']} worker process(es) "
          f"targeting {cfg['master_host']}:{cfg['master_port']}")
    print(f"[Node {cfg['node_name']}] tessdata: {tessdata or 'system default'}")

    processed = mp.Value('i', 0)
    processes = [
        mp.Process(target=worker_process, args=(i + 1, cfg, processed))
        for i in range(cfg['n_workers'])
    ]
    for p in processes:
        p.start()
    try:
        for p in processes:
            p.join()
    except KeyboardInterrupt:
        print(f"[Node {cfg['node_name']}] Interrupted. Stopping worker processes.")
        for p in processes:
            p.terminate()
        for p in processes:
            p.join()

    print(f"[Node {cfg['node_name']}] {processed.value} image(s) processed on this node. "
          f"All worker processes terminated.")


if __name__ == '__main__':
    main()
