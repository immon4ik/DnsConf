#!/usr/bin/env python3
"""Maintain an isolated nftables guard for a Docker relay bridge.

Run as root, optionally passing the Docker network name. Only this script's
own nftables table is replaced; UFW and Docker tables are never flushed.
"""
import json
import subprocess
import sys

TABLE = "dns_relay_guard"
network_name = sys.argv[1] if len(sys.argv) > 1 else "dns-relay_default"
network = json.loads(subprocess.check_output(["docker", "network", "inspect", network_name]))[0]
if network["Driver"] != "bridge":
    raise SystemExit("Expected a bridge network")
bridge = (network.get("Options") or {}).get("com.docker.network.bridge.name") or "br-" + network["Id"][:12]
if not all(c.isalnum() or c in "_-" for c in bridge):
    raise SystemExit("Unexpected bridge interface name")
exists = subprocess.run(["nft", "list", "table", "inet", TABLE], capture_output=True, text=True)
if exists.returncode == 0 and f'iifname "{bridge}"' in exists.stdout:
    # Rules are owned exclusively by this script; preserve counters on no-op.
    raise SystemExit(0)
rules = (f"delete table inet {TABLE}\n" if exists.returncode == 0 else "") + f"""
table inet {TABLE} {{
    set nonpublic4 {{
        type ipv4_addr; flags interval;
        elements = {{ 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8,
            169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24, 192.168.0.0/16,
            198.18.0.0/15, 224.0.0.0/4, 240.0.0.0/4 }}
    }}
    set nonpublic6 {{
        type ipv6_addr; flags interval;
        elements = {{ ::/128, ::1/128, fc00::/7, fe80::/10, ff00::/8 }}
    }}
    chain input {{
        type filter hook input priority -10; policy accept;
        iifname "{bridge}" ct state new meta l4proto tcp fib daddr type local counter reject with tcp reset
    }}
    chain forward {{
        type filter hook forward priority -10; policy accept;
        iifname "{bridge}" ct state new ip daddr @nonpublic4 meta l4proto tcp counter reject with tcp reset
        iifname "{bridge}" ct state new ip6 daddr @nonpublic6 meta l4proto tcp counter reject with tcp reset
    }}
}}
"""
subprocess.run(["nft", "-c", "-f", "-"], input=rules, text=True, check=True)
subprocess.run(["nft", "-f", "-"], input=rules, text=True, check=True)
print(f"Relay egress guard installed for {network_name} ({bridge})")
