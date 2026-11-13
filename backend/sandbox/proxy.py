"""CONNECT-only gateway for one disposable sandbox, with exact host/port ACLs."""
import ipaddress
import json
import os
import select
import socket
import socketserver

ALLOWED = set(json.loads(os.environ.get("SANDBOX_ALLOWED_HOSTS", "[]")))


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(15)
        upstream = None
        try:
            request = self.rfile.readline(4097)
            if len(request) > 4096:
                return
            method, authority, protocol = request.decode("ascii").strip().split(" ")
            host, port_string = authority.rsplit(":", 1)
            port = int(port_string)
            if method != "CONNECT" or protocol not in {"HTTP/1.0", "HTTP/1.1"} or host.lower() not in ALLOWED or port not in {80, 443}:
                self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                return
            for _ in range(100):
                header = self.rfile.readline(4097)
                if len(header) > 4096:
                    return
                if header == b"\r\n":
                    break
            else:
                return
            # Connect to the inspected address, avoiding a second DNS lookup.
            addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            for family, kind, proto, _, address in addresses:
                ip = ipaddress.ip_address(address[0])
                if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
                    continue
                candidate = socket.socket(family, kind, proto)
                candidate.settimeout(10)
                try:
                    candidate.connect(address)
                    upstream = candidate
                    break
                except OSError:
                    candidate.close()
            if upstream is None:
                self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                return
            self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            self.wfile.flush()
            sockets = [self.connection, upstream]
            while True:
                readable, _, _ = select.select(sockets, [], [], 30)
                if not readable:
                    return
                for current in readable:
                    data = current.recv(65536)
                    if not data:
                        return
                    (upstream if current is self.connection else self.connection).sendall(data)
        except (OSError, ValueError, UnicodeError):
            return
        finally:
            if upstream:
                upstream.close()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 32


if __name__ == "__main__":
    with Server(("0.0.0.0", 8080), Handler) as server:
        server.serve_forever()
