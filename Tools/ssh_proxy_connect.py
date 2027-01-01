"""ssh ProxyCommand via local HTTP CONNECT proxy (Clash 127.0.0.1:7897).

Usage (as ssh ProxyCommand):  python Tools/ssh_proxy_connect.py %h %p
Why: this host routes GitHub ssh through the local Clash proxy; the Git for
Windows connect.exe helper is not installed here, so a python tunnel stands in.
"""
import os
import socket
import sys
import threading


def main() -> int:
    if len(sys.argv) < 3:
        sys.stderr.write("usage: ssh_proxy_connect.py <host> <port>\n")
        return 2
    host, port = sys.argv[1], int(sys.argv[2])
    proxy = (os.environ.get("BM_SSH_PROXY_HOST", "127.0.0.1"),
             int(os.environ.get("BM_SSH_PROXY_PORT", "7897")))

    sock = socket.create_connection(proxy, timeout=20)
    sock.settimeout(None)
    req = f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode()
    sock.sendall(req)
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            sys.stderr.write("proxy closed before CONNECT reply\n")
            return 3
        buf += chunk
    head, _, rest = buf.partition(b"\r\n\r\n")
    if b" 200 " not in head.split(b"\r\n")[0]:
        sys.stderr.write("proxy refused: " + head.decode("latin-1") + "\n")
        return 4
    if rest:
        sys.stdout.buffer.write(rest)
        sys.stdout.buffer.flush()

    def pump(src, dst):
        try:
            while True:
                data = src.read(4096) if hasattr(src, "read") else src.recv(4096)
                if not data:
                    break
                dst.write(data)
                dst.flush()
        except Exception:
            pass

    t = threading.Thread(target=pump, args=(sock, sys.stdout.buffer), daemon=True)
    t.start()
    pump(sys.stdin.buffer, sock)
    try:
        sock.shutdown(socket.SHUT_WR)
    except OSError:
        pass
    t.join(timeout=3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
