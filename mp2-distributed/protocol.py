import json
import struct

# Every message is: [4-byte JSON length][4-byte payload length][JSON header][raw payload bytes]
# The JSON header carries the message type and fields; the payload carries image bytes (if any).
# JSON is used instead of pickle so a node never runs code from data it receives.
HEADER = struct.Struct('>II')
MAX_JSON_BYTES = 1 * 1024 * 1024
MAX_PAYLOAD_BYTES = 64 * 1024 * 1024


def send_msg(sock, msg, payload=b''):
    """Sends a JSON message with an optional binary payload."""
    data = json.dumps(msg).encode('utf-8')
    sock.sendall(HEADER.pack(len(data), len(payload)) + data + payload)


def recv_exact(sock, n):
    """Reads exactly n bytes from the socket, returning None on EOF."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def recv_msg(sock):
    """Reads one message. Returns (msg, payload), or (None, b'') if the peer closed the connection."""
    header = recv_exact(sock, HEADER.size)
    if header is None:
        return None, b''

    json_len, payload_len = HEADER.unpack(header)
    if json_len > MAX_JSON_BYTES or payload_len > MAX_PAYLOAD_BYTES:
        raise ValueError(f"Message too large ({json_len} + {payload_len} bytes)")

    data = recv_exact(sock, json_len)
    payload = recv_exact(sock, payload_len) if payload_len else b''
    if data is None or payload is None:
        return None, b''

    return json.loads(data.decode('utf-8')), payload
