#!/usr/bin/env python3
"""Talks to the guest agent (it_agent) of a running device over QMP.

The device build installs qemu-ios's it_agent in iOS. It polls the emulator through a cp15 tunnel, and the
host queues requests on the machine's QOM properties (qemu-ios contrib/it-agent/README.md):
agent-request takes "id op args\\n<base64 body>", agent-result returns "id status\\n<base64 body>".
There is no shell: commands are spawned with an argv, and files move with put/putpart.

  python3 tools/agent.py ping
  python3 tools/agent.py spawn /bin/launchctl list
  python3 tools/agent.py put LOCAL REMOTE [--mode 644]
  python3 tools/agent.py get REMOTE LOCAL
  python3 tools/agent.py chown 501 501 REMOTE
  python3 tools/agent.py unlink REMOTE
  python3 tools/agent.py launch com.apple.mobileipod      (open an app by its bundle ID)
  python3 tools/agent.py frontmost
  python3 tools/agent.py halt [--quit]      (shut iOS down cleanly; --quit then closes the emulator)
"""
import argparse
import base64
import itertools
import json
import os
import socket
import sys
import time

REQUEST_MAX = 256 * 1024
CHUNK = 192 * 1024


class AgentError(Exception):
    def __init__(self, op, status, output=b""):
        self.op, self.status, self.output = op, status, output
        text = output.decode("utf-8", "replace").strip()
        # Negative statuses are Darwin errnos (the guest's), so only the number is certain.
        super().__init__(f"{op}: status {status}" + (f": {text}" if text else ""))


class Agent:
    def __init__(self, socket_path, timeout=120):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(socket_path)
        self.file = self.sock.makefile("rwb")
        self.file.readline()                     # the QMP greeting
        self.qmp("qmp_capabilities")
        self.timeout = timeout
        self.ids = itertools.count(int(time.time() * 1000) % 10**9)

    def qmp(self, command, **arguments):
        message = {"execute": command}
        if arguments:
            message["arguments"] = arguments
        self.file.write(json.dumps(message).encode() + b"\n")
        self.file.flush()
        while True:
            reply = json.loads(self.file.readline())
            if "event" in reply:
                continue
            if "error" in reply:
                raise RuntimeError(f"{command}: {reply['error'].get('desc')}")
            return reply.get("return")

    def status(self):
        return self.qmp("qom-get", path="/machine", property="agent-status")

    def call(self, op, args="", body=b"", check=True):
        """One request; returns (status, output). Raises AgentError on a nonzero status if check."""
        request_id = f"h{next(self.ids)}"
        line = f"{request_id} {op}" + (f" {args}" if args else "")
        self.qmp("qom-set", path="/machine", property="agent-request",
                 value=line + "\n" + base64.b64encode(body).decode())
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            result = self.qmp("qom-get", path="/machine", property="agent-result")
            if result:
                head, _, encoded = result.partition("\n")
                got_id, _, status = head.partition(" ")
                if got_id != request_id:
                    continue                     # an older request's answer: drop it
                status, output = int(status), base64.b64decode(encoded)
                if check and status != 0:
                    raise AgentError(op, status, output)
                return status, output
            time.sleep(0.05)
        self.qmp("qom-set", path="/machine", property="agent-cancel", value=request_id)
        raise TimeoutError(f"{op}: no answer from the guest agent in {self.timeout} s")

    def wait_alive(self, seconds=120):
        deadline = time.monotonic() + seconds
        while self.status() != "alive":
            if time.monotonic() > deadline:
                raise TimeoutError("the guest agent is not running (is iOS booted?)")
            time.sleep(0.5)

    def ping(self):
        return self.call("ping")[1].decode()

    def spawn(self, argv, check=True):
        body = b"".join(a.encode() + b"\0" for a in argv)
        status, output = self.call("spawn", body=body, check=False)
        if check and status != 0:
            raise AgentError("spawn " + argv[0], status, output)
        return status, output

    def put(self, remote, data, mode=0o644, progress=None):
        if len(data) <= CHUNK:
            self.call("put", f"{remote} {mode:o}", data)
            return
        for offset in range(0, len(data), CHUNK):
            final = int(offset + CHUNK >= len(data))
            self.call("putpart", f"{offset} {final} {mode:o} {remote}", data[offset:offset + CHUNK])
            if progress:
                progress(min(offset + CHUNK, len(data)), len(data))

    def get(self, remote):
        status, output = self.call("get", remote, check=False)
        if status == 0:
            return output
        if status != -27:                        # EFBIG on Darwin: read it in ranges
            raise AgentError("get", status, output)
        data = b""
        while True:
            chunk = self.call("getrange", f"{len(data)} {1 << 20} {remote}")[1]
            if not chunk:
                return data
            data += chunk

    def chown(self, uid, gid, remote):
        self.call("chown", f"{uid} {gid} {remote}")

    def unlink(self, remote, missing_ok=False):
        status, output = self.call("unlink", remote, check=False)
        if status and not (missing_ok and status == -2):
            raise AgentError("unlink", status, output)

    def halt(self, seconds=90):
        """Shut iOS down cleanly (sync, then halt) and wait for the machine to stop."""
        self.call("sync")
        request_id = f"h{next(self.ids)}"
        self.qmp("qom-set", path="/machine", property="agent-request", value=f"{request_id} halt\n")
        deadline = time.monotonic() + seconds
        while self.qmp("query-status").get("status") == "running":
            if time.monotonic() > deadline:
                raise TimeoutError("iOS did not power off")
            time.sleep(0.5)


def default_socket(device):
    return f"/tmp/qemu-ios-{device}.qmp"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--device", default="n88ap-7E18")
    p.add_argument("--socket")
    sub = p.add_subparsers(dest="op", required=True)
    sub.add_parser("ping")
    sub.add_parser("status")
    s = sub.add_parser("spawn"); s.add_argument("argv", nargs=argparse.REMAINDER)
    s = sub.add_parser("put"); s.add_argument("local"); s.add_argument("remote"); s.add_argument("--mode", default="644")
    s = sub.add_parser("get"); s.add_argument("remote"); s.add_argument("local")
    s = sub.add_parser("chown"); s.add_argument("uid"); s.add_argument("gid"); s.add_argument("remote")
    s = sub.add_parser("unlink"); s.add_argument("remote")
    s = sub.add_parser("halt"); s.add_argument("--quit", action="store_true")
    s = sub.add_parser("launch"); s.add_argument("bundle_id")
    sub.add_parser("frontmost")
    a = p.parse_args()
    agent = Agent(a.socket or default_socket(a.device))
    if a.op == "status":
        print(agent.status())
        return
    agent.wait_alive()
    if a.op == "ping":
        sys.stdout.write(agent.ping())
    elif a.op == "spawn":
        status, output = agent.spawn(a.argv, check=False)
        sys.stdout.buffer.write(output)
        sys.exit(status if status >= 0 else 1)
    elif a.op == "put":
        agent.put(a.remote, open(a.local, "rb").read(), int(a.mode, 8),
                  progress=lambda done, total: print(f"\r{done * 100 // total}%", end="", file=sys.stderr))
    elif a.op == "get":
        open(a.local, "wb").write(agent.get(a.remote))
    elif a.op == "chown":
        agent.chown(int(a.uid), int(a.gid), a.remote)
    elif a.op == "unlink":
        agent.unlink(a.remote)
    elif a.op == "launch":
        agent.call("launch", a.bundle_id)
    elif a.op == "frontmost":
        sys.stdout.write(agent.call("frontmost")[1].decode())
    elif a.op == "halt":
        agent.halt()
        if a.quit:
            try:
                agent.qmp("quit")
            except (ConnectionError, json.JSONDecodeError):
                pass                             # the emulator closed the socket as it quit


if __name__ == "__main__":
    main()
