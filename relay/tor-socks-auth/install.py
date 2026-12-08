#!/usr/bin/env python3
"""Add authenticated SOCKS without changing the existing private Tor listener.

Run as root with the adjacent compose template. Secrets remain on the host.
Does not open the firewall or print credentials. Refuses an existing auth setup.
"""
import argparse
import ipaddress
import json
import os
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode

IMAGE = "gogost/gost:3.3.3@sha256:f266f957c6e4f8d433ed23202a5745fa4969d08f3f0ef034fb9357345e16ad67"


def run(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    if result.returncode:
        # Application output can contain credentials. Do not include it here.
        raise RuntimeError(f"{args[0]} failed (exit {result.returncode})")
    return result.stdout


def make_config(listen, upstream, credential):
    return {
        "services": [{"name": "tor-auth", "addr": listen,
                      "handler": {"type": "socks5", "auth": credential, "chain": "tor"},
                      "listener": {"type": "tcp"}}],
        "chains": [{"name": "tor", "hops": [{"name": "tor-hop", "nodes": [{
            "name": "local-tor", "addr": upstream,
            "connector": {"type": "socks5"}, "dialer": {"type": "tcp"},
        }]}]}],
        "log": {"level": "warn", "format": "json", "output": "stderr"},
    }


def receive(sock, size):
    data = b""
    while len(data) < size:
        block = sock.recv(size - len(data))
        if not block:
            raise RuntimeError("SOCKS connection closed")
        data += block
    return data


def probe(host, port, mode, credential):
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.settimeout(5)
        sock.sendall(b"\x05\x01" + (b"\x00" if mode == "none" else b"\x02"))
        selected = receive(sock, 2)
        if mode == "none":
            assert selected == b"\x05\xff", "Unauthenticated access accepted"
            return
        assert selected == b"\x05\x02", "Unexpected auth method"
        user = credential["username"].encode()
        password = (credential["password"] if mode == "correct" else "invalid-password").encode()
        sock.sendall(b"\x01" + bytes([len(user)]) + user + bytes([len(password)]) + password)
        result = receive(sock, 2)
        assert result[1] == (0 if mode == "correct" else 1), "Unexpected authentication result"


def private_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")
    path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind-ip", required=True, help="Specific public IPv4; never 0.0.0.0")
    parser.add_argument("--server", required=True, help="Telegram link hostname or IP")
    parser.add_argument("--local-port", type=int, default=9557)
    args = parser.parse_args()
    address = ipaddress.IPv4Address(args.bind_ip)
    assert not address.is_unspecified and not address.is_loopback
    assert 1024 <= args.local_port <= 65535
    assert os.geteuid() == 0, "Run as root"
    os.umask(0o077)
    base = Path("/opt/tor-9557")
    auth = base / "auth"
    assert not auth.exists(), "Existing auth setup: review manually instead of overwriting"
    assert not (base / ".env").exists(), "Existing compose environment: review before installation"
    old = base / "docker-compose.yml"
    state = json.loads(run(["docker", "inspect", "tor-socks-proxy-9557"]))[0]
    expected = [{"HostIp": "127.0.0.1", "HostPort": str(args.local_port)}]
    assert state["HostConfig"]["PortBindings"]["9050/tcp"] == expected, "Tor must already be private"
    tor_id = state["Id"]
    with socket.create_connection(("127.0.0.1", args.local_port), timeout=3) as sock:
        sock.sendall(b"\x05\x01\x00")
        assert receive(sock, 2) == b"\x05\x00", "Local Tor unavailable"
    # Refuse to overwrite an existing listener at the chosen public endpoint.
    with socket.socket() as sock:
        sock.bind((args.bind_ip, 9557))
    auth.mkdir(mode=0o700)
    credential = {"username": "im4", "password": secrets.token_urlsafe(27)}
    private_json(auth / "credentials.json", credential)
    upstream = f"127.0.0.1:{args.local_port}"
    stage = auth / "stage.json"
    private_json(stage, make_config("127.0.0.1:19558", upstream, credential))
    run(["docker", "run", "-d", "--name", "tor-socks-auth-stage", "--network", "host",
         "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
         "--memory", "128m", "--pids-limit", "64", "--log-opt", "max-size=10m",
         "--log-opt", "max-file=3", "-v", f"{stage}:/etc/gost/config.json:ro",
         IMAGE, "-C", "/etc/gost/config.json"])
    try:
        time.sleep(2)
        for mode in ["none", "wrong", "correct"]:
            probe("127.0.0.1", 19558, mode, credential)
            print("STAGED AUTH", mode, "OK", flush=True)
    finally:
        run(["docker", "rm", "-f", "tor-socks-auth-stage"])
        stage.unlink()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = Path(str(old) + ".pre-auth-" + stamp)
    shutil.copy2(old, backup)
    private_json(auth / "config.json", make_config(f"{args.bind_ip}:9557", upstream, credential))
    env = base / ".env"
    env.write_text(f"LOCAL_TOR_PORT={args.local_port}\n")
    env.chmod(0o600)
    shutil.copyfile(Path(__file__).with_name("docker-compose.yml"), old)
    old.chmod(0o644)
    compose = ["docker", "compose", "--project-directory", str(base), "-f", str(old)]
    try:
        run(compose + ["config", "--quiet"])
        run(compose + ["up", "-d", "--no-deps", "--pull", "never", "socks-auth"])
        time.sleep(2)
        for mode in ["none", "wrong", "correct"]:
            probe(args.bind_ip, 9557, mode, credential)
            print("PUBLIC AUTH", mode, "OK", flush=True)
        assert json.loads(run(["docker", "inspect", "tor-socks-proxy-9557"]))[0]["Id"] == tor_id
    except Exception:
        subprocess.run(compose + ["stop", "socks-auth"], capture_output=True)
        old.write_bytes(backup.read_bytes())
        env.unlink(missing_ok=True)
        raise
    link = "tg://socks?" + urlencode({"server": args.server, "port": 9557,
                                    "user": credential["username"], "pass": credential["password"]})
    (auth / "telegram-link.txt").write_text(link + "\n")
    (auth / "telegram-link.txt").chmod(0o600)
    print("COMPLETE: Tor unchanged; secrets in /opt/tor-9557/auth; firewall not modified")


if __name__ == "__main__":
    main()
