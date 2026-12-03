import struct
import pickle

def send_msg(sock, obj):
    """Serializes an object and sends it with a 4-byte length prefix."""
    data = pickle.dumps(obj)
    header = struct.pack('>I', len(data))
    sock.sendall(header + data)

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
    """Reads a length-prefixed message and deserializes it."""
    header = recv_exact(sock, 4)
    if not header:
        return None
    msg_len = struct.unpack('>I', header)[0]
    payload = recv_exact(sock, msg_len)
    if not payload:
        return None
    return pickle.loads(payload)