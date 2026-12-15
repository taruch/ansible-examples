# Certbot CA Migration

Moves Certbot certificates issued by eMudhra (emSign) to a new ACME CA, and reissues them
**now** instead of at each certificate's next renewal. Written for the 2026 eMudhra key
compromise, where certificates chaining to the old CA have to be replaced on a deadline.

Certbot renews well on its own, but it has no way to change CA across hundreds of hosts in
controlled batches and prove the result. That's what this playbook adds.

## What it does

For each host, in batches (default 25%; the rollout stops if any host fails):

1. Reads every Certbot certificate and shows who issued it and when it expires.
2. Picks the ones issued by `old_ca_name` (default `emSign`).
3. Registers an account with the new CA, including external account binding
   (`eab_kid` / `eab_hmac_key`), which most commercial ACME CAs require.
4. Backs up Certbot's renewal configs to `/etc/letsencrypt/renewal-backup-<date>/`.
5. Runs `certbot renew --server <new CA> --force-renewal` for each one. This keeps each
   certificate's existing validation method and runs its deploy hook, so the service reloads
   just as on a normal renewal. Certbot also saves the new CA in its config, so future
   automatic renewals go there without further changes.
6. Confirms each new certificate is from the new CA, and that the local service is actually
   **serving** it. A certificate whose deploy hook doesn't reload the service fails here
   instead of looking successful.

Running it again is safe: certificates already on the new CA are left alone.

## Run it

```bash
# Preview: which certificates would move, on which hosts (in AAP: job type "Check")
ansible-playbook -i inventory/hosts.yml migrate_certbot_ca.yml --check \
  -e target_hosts=certbot_hosts \
  -e new_acme_server=https://acme.newca.example/directory

# Move one host first
ansible-playbook -i inventory/hosts.yml migrate_certbot_ca.yml \
  -e target_hosts=web01.example.com \
  -e new_acme_server=https://acme.newca.example/directory \
  -e acme_email=pki-team@example.com -e eab_kid=... -e eab_hmac_key=...

# Then the rest, 10% at a time
ansible-playbook ... -e target_hosts=certbot_hosts -e batch_size=10%
```

Example output:

```
www.example.com: issued by emSign SSL CA - G1, expires 20261221193614Z
api.example.com: issued by New CA R1, expires 20270315193646Z
Moving to https://acme.newca.example/directory: www.example.com
www.example.com is now issued by New CA R1.
www.example.com: the service is serving the new certificate.
```

## Variables

| Variable | Default | Notes |
|---|---|---|
| `target_hosts` | `''` (no hosts) | Host or group to run against |
| `new_acme_server` | required | ACME directory URL of the new CA |
| `old_ca_name` | `emSign` | Certificates whose issuer matches this are moved |
| `acme_email` | `''` | Contact for the new ACME account |
| `eab_kid`, `eab_hmac_key` | `''` | External account binding; keep them in an AAP credential |
| `acme_ca_bundle` | `''` | Only for a private ACME server: CA file on the host to trust its TLS certificate |
| `batch_size` | `25%` | Hosts per batch |
| `verify_live` | `true` | Check the local service serves the new certificate |
| `verify_host`, `verify_port` | `127.0.0.1`, `443` | Where that check connects; set per host in inventory |

## In AAP

- A job template on `migrate_certbot_ca.yml` with a survey for `target_hosts` and
  `new_acme_server`. Use job type "Check" for the preview.
- Put `eab_kid` and `eab_hmac_key` in a custom credential type that injects them as extra
  vars, so they never appear in the survey or the job output.

## Rollback

The previous certificates stay in `/etc/letsencrypt/archive/<name>/`, and the old renewal
configs are in `/etc/letsencrypt/renewal-backup-<date>/`. For eMudhra, though, going back
isn't an option: the old CA no longer issues.

## What this doesn't cover

- **Trust stores.** Removing the eMudhra CAs from what hosts trust: see
  `../ca_trust_remediation/remove_ca_trust.yml`.
- **Endpoints that can't run Certbot** (network devices, load balancers, Windows): see
  `../network/`, `../f5/` and `../iis_windows/`.
- **Certificates not managed by Certbot**: find them with `../discovery/`, and check what
  endpoints serve with `../ca_trust_remediation/check_tls_endpoints.yml`.

## Requirements

- Certbot on the target hosts, and the Python `cryptography` library (a Certbot dependency).
- `ansible-galaxy collection install -r requirements.yml` (`community.crypto`).
- Tested with Certbot 3.1 against two [Pebble](https://github.com/letsencrypt/pebble) ACME
  servers standing in for the old and new CA (with external account binding on the new one),
  using nginx with a `nginx -s reload` deploy hook.
