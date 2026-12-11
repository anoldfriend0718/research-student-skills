"""Relay local TCP to a single Tailscale peer via tailscale nc."""

import argparse
import contextlib
import ipaddress
import os
import shutil
import socket
import socketserver
import subprocess
import threading


TAILNET_NETWORKS = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)


def port(value):
    number = int(value)
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("expected a TCP port from 1 to 65535")
    return number


def tailnet_address(value):
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected the verified peer Tailnet IP") from exc
    if not any(address in network for network in TAILNET_NETWORKS):
        raise argparse.ArgumentTypeError("address is outside the Tailnet ranges")
    return str(address)


def upload(client, process):
    try:
        while True:
            data = client.recv(65536)
            if not data:
                return
            pending = memoryview(data)
            while pending:
                written = process.stdin.write(pending)
                if not written:
                    return
                pending = pending[written:]
    except OSError:
        pass
    finally:
        with contextlib.suppress(OSError):
            process.stdin.close()


class RelayHandler(socketserver.BaseRequestHandler):
    def handle(self):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with subprocess.Popen(
            self.server.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            bufsize=0, creationflags=flags
        ) as process:
            writer = threading.Thread(target=upload, args=(self.request, process), daemon=True)
            writer.start()
            try:
                while True:
                    data = process.stdout.read(65536)
                    if not data:
                        break
                    self.request.sendall(data)
            except OSError:
                pass
            finally:
                with contextlib.suppress(OSError):
                    self.request.shutdown(socket.SHUT_RDWR)
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                writer.join(timeout=3)


class LoopbackRelay(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--peer", required=True, type=tailnet_address)
    parser.add_argument("--peer-port", required=True, type=port)
    parser.add_argument("--listen-port", required=True, type=port)
    parser.add_argument("--tailscale", default="tailscale")
    parser.add_argument("--socket", help="Optional existing Tailscale control socket or pipe")
    args = parser.parse_args()
    executable = shutil.which(args.tailscale)
    if not executable:
        parser.error("tailscale CLI not found")
    command = [executable]
    if args.socket:
        command.append("--socket=" + args.socket)
    command.extend(["nc", args.peer, str(args.peer_port)])
    with LoopbackRelay(("127.0.0.1", args.listen_port), RelayHandler) as relay:
        relay.command = command
        print("Listening on 127.0.0.1:{}".format(args.listen_port), flush=True)
        try:
            relay.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
