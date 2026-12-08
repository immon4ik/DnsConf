# Authenticated public SOCKS in front of private Tor

Do not expose Tor directly: SOCKS credentials sent directly to Tor provide
stream isolation, not password-based access control. GOST validates credentials
before forwarding to the existing private Tor listener.

Current installations:

| Host | Authenticated public endpoint | Private Tor endpoint |
| --- | --- | --- |
| ams | `:9557` | `127.0.0.1:19557` |
| pms | `2.26.102.115:9557` | `127.0.0.1:9557` |

pms deliberately binds GOST to the specific public IPv4, not a wildcard, so
the existing unauthenticated localhost port remains compatible. No public
IPv6 listener is added there. Preserve the bind address in generated GOST
configuration. If the public IP changes, update the config before recreating
the auth service. The ams deployment predates this reusable installer; do not
run it over the existing installation.

For a **new** installation with Tor already bound only to localhost:

1. Copy `install.py` and `docker-compose.yml` into a staging directory on the
   host. Review existing compose, Tor consumers, firewall, and free ports.
2. Pull the digest-pinned GOST image from this compose. Do not update Tor.
3. Run `sudo python3 install.py --bind-ip PUBLIC_IPV4 --server PUBLIC_IPV4`
   (use `--local-port 19557` if that is the existing private Tor port).
4. It tests a temporary localhost frontend, generates a unique random password
   on the server, backs up compose, and starts **only** `socks-auth`. It refuses
   an existing auth directory or compose `.env` to avoid overwriting user work.
5. Explicitly allow public TCP 9557 in the host/cloud firewall if required.
   Do not add a forwarding allowance to the Tor container. Confirm no-auth and
   incorrect credentials are rejected from another machine, then test correct
   credentials and end-to-end traffic. A successful handshake is not evidence
   that a Telegram client can reach every Telegram datacenter.

Root-only generated files (never commit these):

- `/opt/tor-9557/auth/credentials.json`
- `/opt/tor-9557/auth/config.json`
- `/opt/tor-9557/auth/telegram-link.txt`

Retrieve the link only for the owner using `sudo cat` on the last file. The
link contains the password; do not put it in logs, issue reports, or memory.
SOCKS username/password authentication does **not** encrypt the connection
between the client and GOST. Use a protected network/tunnel if this matters.

GOST has read-only rootfs, dropped capabilities, no-new-privileges, 128 MiB / 64
PID limits, and Docker logs capped at 10 MiB x 3. Tor keeps its original data,
bridges, and limits (512 MiB / 128 PIDs, logs 50 MiB x 3).

Rollback: block the public firewall port, stop `socks-auth`, and restore the
`.pre-auth-TIMESTAMP` compose backup. Keep private Tor running. Do not restore
an older wildcard Tor publication, delete Tor data, or remove unrelated rules.
