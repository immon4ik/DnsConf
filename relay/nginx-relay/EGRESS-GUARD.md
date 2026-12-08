# Relay loop prevention (ams and pms)

The public stream router must not send unknown SNI names back to a general
SNI relay. `scripts/generate_stream_router_config.py` reads
`config/stream-router-overrides.json`: ams rejects unknown SNI and preserves
`harbor.se.imm4.ru -> 127.0.0.1:9444`. Its existing 518-domain relay allowlist
is unchanged. Missing SNI and numeric IP names are rejected too.

The pms override also rejects unknown SNI, preserving its 544 relay hostnames
and both `anchor.immon4ik.pro` and `harbor.nl.imm4.ru` on `127.0.0.1:9444`.
Its existing address access map is retained as `access_gate`, including its
current permissive default of `1` and denied backend `127.0.0.1:65535`.
The plain SNI allowlist is evaluated separately from the composite
`SNI:access-result` map: do not append an access result to ordinary allowlist
keys, or all their lookups will fail. This fix does not tighten the existing
web-proxy access policy or fix Telegram backend connectivity.

The rejection backend listens only on `127.0.0.1:19443` and closes connections
without sending application data. This port must be free on the router host.
The relay container uses a separate listener at the same port in its own
network namespace. Do not combine these listeners in host networking.

DNS answers can change after configuration generation. On both hosts the separate
`inet dns_relay_guard` nftables table therefore rejects **new TCP connections
from the relay's Docker bridge** to host-local or private/reserved targets.
It does not change UFW or Docker tables, or existing established replies.
This assumes the relay has a dedicated bridge (`dns-relay_default`). Do not
attach unrelated applications to that network without reviewing this policy.

Installed files on ams and pms:

- `/usr/local/sbin/dns-relay-egress-guard` (from `install-egress-guard.py`)
- `/etc/systemd/system/dns-relay-egress-guard.service`
- `/etc/systemd/system/dns-relay-egress-guard.timer`

The timer refreshes the bridge selection every minute and at boot. It is not
a restart watchdog. If Docker recreates the network, there can be up to a
minute before the new bridge is protected; run the guard immediately after
network recreation. Do not delete the guard table while the unsafe relay
fallback is enabled. The strict public SNI allowlist is independently active.

Before deploying: check both nginx configs with `nginx -t`, check the nft batch
with `nft -c -f`, and preserve configuration backups. ams and pms were deployed
with their own node policies; do not copy either routing policy to other nodes.

On pms, Tor's separate compose publishes only
`127.0.0.1:9557:9050/tcp`, and the old public UFW forwarding allowance to its
container port was removed. A separate authenticated GOST frontend now listens
on `2.26.102.115:9557`; see `../tor-socks-auth/README.md`. Local SOCKS and HTTPS
via Tor were verified; raw Tor is never published on a public interface.
OmniRoute was not restarted or reconfigured; no configured proxy references
were found in its current deployment/database. Future container consumers
must use a deliberately configured private path, not assume a container's
`127.0.0.1` refers to the host.

Rollback: restore the `.pre-loop-fix-TIMESTAMP` configuration backups and test
before reloading nginx. Normally retain the egress guard even when rolling
back router configuration. To remove it intentionally, disable its timer and
delete **only** the `inet dns_relay_guard` table; never flush the ruleset.

No active remote DnsConf auto-deployer was found on ams; future regeneration
must use the updated source and overrides to retain this policy.

## Regeneration and deployment scope

The current GitHub workflow builds DNS hosts files and submits DNS changes;
it does not deploy nginx stream configuration. Pushing this source does not
apply it to hosts. Generate each node's stream config separately from its full
custom-hosts input (not a NextDNS 500-entry truncated artifact), for example:

```sh
python3 -B scripts/generate_stream_router_config.py \
  --input /path/to/full.custom.hosts --node-name pms --node-ip 2.26.102.115 \
  --default-upstream-name default_relay --default-upstream 127.0.0.1:9443 \
  --output /path/to/pms.default.conf
```

Use the corresponding node name/IP for ams. The checked-in override file is
loaded automatically. Generated `artefacts/` are intentionally gitignored;
commit source and policy, not one-time generated domain lists. Review domain
diffs before deployment; pms had 544 relay entries and ams 518 at this fix.

The host-specific top-level nginx configs are also captured in
`config/stream-router/{ams,pms}.nginx.conf`: ams has 4096 worker connections
and multi_accept; pms retains its existing 1024 setting. Both compose templates
now match the deployed nginx 1.30-alpine image. The relay nginx template matches
both deployments, including access logging off and errors-only logging.

Run the Python tests:

```sh
python3 -B -m unittest discover -s scripts -p 'test_stream_router_config.py' -v
```

Syntax-check both generated nginx configs,
install the bridge guard before reloading, and preserve the host-specific
top-level config. When updating a single-file bind mount, write in place (or
recreate its container) rather than replacing the mounted inode. Never deploy
the generic stream-router top-level file over a node-specific config blindly.
