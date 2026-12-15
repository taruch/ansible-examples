# CA Trust Remediation

Two playbooks for removing a distrusted CA from an environment, written for the 2026
eMudhra (emSign) key compromise:

| Playbook | Runs against | What it does |
|---|---|---|
| `remove_ca_trust.yml` | RHEL hosts | Stops the host trusting the eMudhra CAs: system trust store and Java truststores |
| `check_tls_endpoints.yml` | Any TLS endpoint (from AAP) | Reports which servers, APIs and network devices still serve an eMudhra-issued certificate |

They cover the two halves of the problem: **what your systems trust**, and **what your
endpoints present**. Replacing the certificates themselves is covered by the other examples
in this directory (`../certbot_ca_migration/`, `../f5/`, `../network/`, ...).

## remove_ca_trust.yml

1. Copies the eMudhra CA certificates in `files/distrust/` into
   `/etc/pki/ca-trust/source/blocklist/` and runs `update-ca-trust`. This distrusts them for
   everything that uses the system store: OpenSSL, curl, Python, NSS and, on RHEL, the system
   Java `cacerts`. A blocklist entry also survives `ca-certificates` package updates, which
   deleting the certificate wouldn't.
2. Removes them by alias from any Java truststores the system store doesn't manage (a JDK
   bundled with an application, or an application's own truststore), after backing each one
   up to `<path>.bak`.
3. Confirms the host no longer trusts any CA named `emSign`.

`files/distrust/` contains the six eMudhra roots shipped in RHEL/Fedora `ca-certificates`.
Add the compromised intermediate CAs there and to `distrust_certs` as well, so they're
distrusted even if a server sends them.

```bash
# See what would change first
ansible-playbook -i inventory remove_ca_trust.yml -e target_hosts=rhel_servers --check --diff

# Then apply
ansible-playbook -i inventory remove_ca_trust.yml -e target_hosts=rhel_servers
```

Bundled Java truststores are listed in inventory or extra vars:

```yaml
java_truststores:
  - path: /opt/app/jdk/lib/security/cacerts
    password: changeit
    aliases: ["emsignrootcag1 [jdk]", "emsigneccrootcag3 [jdk]"]
```

Find the aliases with `keytool -list -keystore <path> -storepass <password> | grep -i emsign`,
and bundled truststores with `find / -name cacerts -type f`. (On RHEL the system
`/etc/pki/java/cacerts` is a symlink into the system store and is already covered by step 1.)

## check_tls_endpoints.yml

Connects to each endpoint in `tls_endpoints` from AAP, reads the certificate it serves, and
fails if the issuer is an eMudhra CA. Unreachable endpoints are reported, not fatal.

```
www.example.com:443 - issuer emSign SSL CA - G1, expires 20270114193125Z
api.example.com:8443 - issuer New Trusted CA, expires 20270301120000Z
core-sw01.example.com:443 - UNREACHABLE: Failed to get cert ... Connection refused
Still using an emSign certificate: www.example.com
```

Nothing is installed on the endpoints, so it works for network device management
interfaces and appliances as well as servers. Schedule it in AAP after remediation and it
keeps checking that nothing goes back to the old CA.

## Requirements

`ansible-galaxy collection install -r requirements.yml` (`community.general`,
`community.crypto`), and the Python `cryptography` library in the execution environment.

Tested on Fedora 41 with the stock `ca-certificates` (which still contained all six emSign
roots), a copied JDK truststore, and nginx endpoints with certificates from a fake "emSign"
CA and a fake new CA.
