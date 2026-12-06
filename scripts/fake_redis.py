"""A tiny Redis-protocol test double for the local rehearsal.

The host has no redis-server binary and installing software is out of scope, so the
local dry run talks real RESP to this in-process server (SET/GET/DEL/EXISTS/INCR/TTL/
EXPIRE/FLUSHDB/PING/SHUTDOWN). The CI job runs against the real `redis:7` image from
docker compose, so nothing here is used to claim Redis was verified.
"""
import socket
import sys
import threading
import time

STORE = {}
EXPIRES = {}
LOCK = threading.Lock()


def _read_command(conn) -> list[str] | None:
    buffer = b""
    while b"\r\n" not in buffer:
        chunk = conn.recv(4096)
        if not chunk:
            return None
        buffer += chunk
    line, rest = buffer.split(b"\r\n", 1)
    if not line.startswith(b"*"):
        return None
    count = int(line[1:])
    args = []
    data = rest
    for _ in range(count):
        while b"\r\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                return None
            data += chunk
        header, data = data.split(b"\r\n", 1)
        size = int(header[1:])
        while len(data) < size + 2:
            chunk = conn.recv(4096)
            if not chunk:
                return None
            data += chunk
        args.append(data[:size].decode("utf-8"))
        data = data[size + 2 :]
    return args


def _expired(key: str) -> bool:
    deadline = EXPIRES.get(key)
    if deadline is None:
        return False
    if time.time() > deadline:
        STORE.pop(key, None)
        EXPIRES.pop(key, None)
        return True
    return False


def handle(conn) -> None:
    while True:
        try:
            args = _read_command(conn)
        except Exception:
            return
        if not args:
            return
        cmd = args[0].lower()
        try:
            if cmd == "ping":
                conn.sendall(b"+PONG\r\n")
            elif cmd == "set":
                with LOCK:
                    STORE[args[1]] = args[2]
                    if len(args) >= 5 and args[3].lower() == "ex":
                        EXPIRES[args[1]] = time.time() + int(args[4])
                conn.sendall(b"+OK\r\n")
            elif cmd == "get":
                with LOCK:
                    _expired(args[1])
                    value = STORE.get(args[1])
                conn.sendall(b"$-1\r\n" if value is None else f"${len(value)}\r\n{value}\r\n".encode())
            elif cmd == "del":
                with LOCK:
                    existed = 1 if STORE.pop(args[1], None) is not None else 0
                    EXPIRES.pop(args[1], None)
                conn.sendall(f":{existed}\r\n".encode())
            elif cmd == "exists":
                with LOCK:
                    _expired(args[1])
                    conn.sendall(f":{1 if args[1] in STORE else 0}\r\n".encode())
            elif cmd == "incr":
                with LOCK:
                    value = int(STORE.get(args[1], "0")) + 1
                    STORE[args[1]] = str(value)
                conn.sendall(f":{value}\r\n".encode())
            elif cmd == "ttl":
                deadline = EXPIRES.get(args[1])
                conn.sendall(f":{-1 if deadline is None else max(0, int(deadline - time.time()))}\r\n".encode())
            elif cmd == "flushdb":
                with LOCK:
                    STORE.clear()
                    EXPIRES.clear()
                conn.sendall(b"+OK\r\n")
            elif cmd == "shutdown":
                conn.sendall(b"+OK\r\n")
                return
            else:
                conn.sendall(b"-ERR unknown command\r\n")
        except Exception:
            conn.sendall(b"-ERR internal\r\n")


def serve(port: int) -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen(64)
    print(f"fake-redis listening on 127.0.0.1:{port}", flush=True)
    while True:
        client, _ = server.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 6390)
