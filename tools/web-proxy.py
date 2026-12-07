#!/usr/bin/env python3
"""The web proxy the device's PAC points at (10.0.2.100:3128), for one guest connection on stdin/stdout.

FirmwareKit bakes /usr/share/ltm/proxy.pac into the image: every public host goes through
"PROXY 10.0.2.100:3128; DIRECT". On macOS, Light Touch's helper serves that proxy. Without one, each
connection waits for the proxy to time out before it falls back to DIRECT, so Safari and Cydia crawl.
scripts/06-run.sh hands each connection to this script through QEMU's slirp guestfwd (cmd:), which
connects the guest's socket to the command's stdin and stdout.

What it does:
- plain HTTP requests are forwarded. When a site answers with a redirect to https (most do now), the
  host is remembered and fetched over https from then on, and https Locations are rewritten to http, so
  iOS 3's TLS 1.0 never has to reach a modern server. Cydia's repositories and old-style pages load.
- CONNECT (https from the guest) is tunnelled as is: iOS 3 negotiates TLS itself, which most modern sites refuse.
- Private, loopback and link-local destinations are refused, as the netdev's lan=off refuses them,
  so the proxy is no way into the PC or its network. --allow-lan lifts that.

Log: ~/.cache/old-ios-web-proxy/proxy.log
"""
import argparse
import http.client
import ipaddress
import json
import os
import select
import socket
import ssl
import sys
import time
import urllib.parse

STATE = os.path.expanduser("~/.cache/old-ios-web-proxy")
HTTPS_HOSTS = os.path.join(STATE, "https-hosts.json")
HOP = {"connection", "keep-alive", "proxy-connection", "proxy-authorization", "proxy-authenticate", "te",
       "trailer", "transfer-encoding", "upgrade"}
TIMEOUT = 30


def log(line):
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(os.path.join(STATE, "proxy.log"), "a") as f:
            f.write(time.strftime("%H:%M:%S ") + line + "\n")
    except OSError:
        pass


def https_hosts():
    try:
        return set(json.load(open(HTTPS_HOSTS)))
    except (OSError, ValueError):
        return set()


def remember_https(host):
    hosts = https_hosts()
    if host not in hosts:
        hosts.add(host)
        os.makedirs(STATE, exist_ok=True)
        tmp = f"{HTTPS_HOSTS}.{os.getpid()}"
        json.dump(sorted(hosts), open(tmp, "w"))
        os.replace(tmp, HTTPS_HOSTS)


def allowed(host, allow_lan):
    if allow_lan:
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True                              # let the upstream request report it
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved \
                or ip.is_unspecified:
            return False
    return True


class Conn:
    """The guest's side: buffered reads over the socket on stdin."""

    def __init__(self, sock):
        self.sock = sock
        self.buf = b""

    def readline(self, limit=65536):
        while b"\n" not in self.buf:
            if len(self.buf) > limit:
                raise ValueError("header line too long")
            chunk = self.sock.recv(65536)
            if not chunk:
                break
            self.buf += chunk
        line, sep, rest = self.buf.partition(b"\n")
        self.buf = rest
        return line + sep

    def read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                break
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def send(self, data):
        self.sock.sendall(data)


def reply(conn, status, reason, body=b"", headers=()):
    head = f"HTTP/1.1 {status} {reason}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n"
    head += "".join(f"{k}: {v}\r\n" for k, v in headers)
    conn.send(head.encode("latin-1") + b"\r\n" + body)


def tunnel(conn, target, allow_lan):
    host, _, port = target.rpartition(":")
    host = host.strip("[]")
    if not allowed(host, allow_lan):
        log(f"CONNECT {target} refused (local address)")
        return reply(conn, 403, "Forbidden", b"Local addresses are not reachable from the device.\n")
    try:
        up = socket.create_connection((host, int(port or 443)), timeout=TIMEOUT)
    except OSError as e:
        log(f"CONNECT {target} failed: {e}")
        return reply(conn, 502, "Bad Gateway", f"{e}\n".encode())
    log(f"CONNECT {target}")
    conn.send(b"HTTP/1.1 200 Connection established\r\n\r\n")
    if conn.buf:
        up.sendall(conn.buf)
        conn.buf = b""
    up.settimeout(None)
    conn.sock.settimeout(None)
    pair = {conn.sock: up, up: conn.sock}
    while True:
        ready, _, _ = select.select(list(pair), [], [], 300)
        if not ready:
            return
        for s in ready:
            data = s.recv(65536)
            if not data:
                return
            pair[s].sendall(data)


def forward(conn, method, url, version, headers, allow_lan):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "http" or not parts.hostname:
        return reply(conn, 400, "Bad Request", b"Only absolute http:// URLs and CONNECT are proxied.\n")
    host = parts.hostname
    port = parts.port
    path = urllib.parse.urlunsplit(("", "", parts.path or "/", parts.query, ""))
    if not allowed(host, allow_lan):
        log(f"{method} {url} refused (local address)")
        return reply(conn, 403, "Forbidden", b"Local addresses are not reachable from the device.\n")
    length = int(headers.get("content-length", "0") or 0)
    body = conn.read(length) if length else None
    send_headers = {k: v for k, v in headers.items() if k not in HOP}
    send_headers["connection"] = "close"

    secure = host in https_hosts() and port in (None, 80)
    for attempt in range(2):
        try:
            if secure:
                up = http.client.HTTPSConnection(host, 443, timeout=TIMEOUT, context=ssl.create_default_context())
            else:
                up = http.client.HTTPConnection(host, port or 80, timeout=TIMEOUT)
            up.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in send_headers.items():
                up.putheader(k, v)
            up.endheaders(body)
            resp = up.getresponse()
        except (OSError, http.client.HTTPException) as e:
            log(f"{method} {url} failed: {e}")
            return reply(conn, 502, "Bad Gateway", f"{e}\n".encode())
        location = resp.getheader("Location", "")
        if not secure and resp.status in (301, 302, 303, 307, 308) and location.startswith("https://"):
            target = urllib.parse.urlsplit(location)
            if target.hostname:
                remember_https(target.hostname)
            if target.hostname == host and (target.path or "/") == (parts.path or "/") and attempt == 0:
                resp.close()
                up.close()
                secure = True                    # the same page over https: fetch it here instead
                continue
        break

    log(f"{method} {url} -> {resp.status}{' (https)' if secure else ''}")
    out = [f"HTTP/1.1 {resp.status} {resp.reason}"]
    chunked = (resp.getheader("Transfer-Encoding") or "").lower() == "chunked"
    for k, v in resp.getheaders():
        lk = k.lower()
        if lk in HOP or lk in ("strict-transport-security", "alt-svc"):
            continue
        if lk == "content-length" and chunked:
            continue
        if lk == "location" and v.startswith("https://"):
            v = "http://" + v[len("https://"):]
        out.append(f"{k}: {v}")
    out.append("Connection: close")
    conn.send(("\r\n".join(out) + "\r\n\r\n").encode("latin-1", "replace"))
    if method != "HEAD":
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            conn.send(chunk)
    up.close()


def serve(sock, allow_lan):
    conn = Conn(sock)
    sock.settimeout(TIMEOUT)
    line = conn.readline().decode("latin-1").strip()
    if not line:
        return
    try:
        method, target, version = line.split(" ", 2)
    except ValueError:
        return reply(conn, 400, "Bad Request")
    headers = {}
    while True:
        h = conn.readline().decode("latin-1")
        if h in ("\r\n", "\n", ""):
            break
        k, _, v = h.partition(":")
        headers[k.strip().lower()] = v.strip()
    if method == "CONNECT":
        return tunnel(conn, target, allow_lan)
    return forward(conn, method, target, version, headers, allow_lan)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stdio", action="store_true", help="serve the one connection on stdin/stdout (guestfwd cmd:)")
    p.add_argument("--listen", metavar="PORT", type=int, help="or listen on 127.0.0.1:PORT, for testing")
    p.add_argument("--allow-lan", action="store_true")
    a = p.parse_args()
    if a.stdio:
        # slirp hands the command the guest's socket as stdin, stdout and stderr: nothing may print.
        devnull = os.open(os.devnull, os.O_WRONLY)
        sock = socket.socket(fileno=os.dup(0))
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        try:
            serve(sock, a.allow_lan)
        except Exception as e:  # noqa: BLE001 - one connection; log and drop it
            log(f"error: {e!r}")
        finally:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
    elif a.listen:
        server = socket.create_server(("127.0.0.1", a.listen))
        print(f"listening on 127.0.0.1:{a.listen}", file=sys.stderr)
        while True:
            client, _ = server.accept()
            if os.fork() == 0:
                server.close()
                try:
                    serve(client, a.allow_lan)
                except Exception as e:  # noqa: BLE001
                    log(f"error: {e!r}")
                client.close()
                os._exit(0)
            client.close()
            try:
                while os.waitpid(-1, os.WNOHANG)[0]:
                    pass
            except ChildProcessError:
                pass
    else:
        p.error("pass --stdio or --listen PORT")


if __name__ == "__main__":
    main()
