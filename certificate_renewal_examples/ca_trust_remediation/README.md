# CA Trust Remediation

Written for the 2026 eMudhra (emSign) key compromise: eMudhra's signing keys were exposed,
so anyone could forge a certificate that appears to be signed by eMudhra.

## Background: two sides of every TLS connection

1. **The server presents a certificate**, like an ID card: "I'm www.example.com, and eMudhra
   vouches for me."
2. **The client decides whether to believe it** by checking the signer against its **trust
   store**, the list of CAs it trusts. Every RHEL host has one, and many Java apps carry
   their own.

That creates one job on each side, and one playbook for each:

| Playbook | Side | Question it answers |
|---|---|---|
| `check_tls_endpoints.yml` | Server | Which devices, appliances and APIs still present an eMudhra certificate? |
| `remove_ca_trust.yml` | Client | Will my RHEL hosts still believe a certificate signed by eMudhra? |

## Order of work

1. **Find** every certificate issued by eMudhra:
   - RHEL hosts: `../discovery/`, which reads each host's service configs and flags
     certificates issued by eMudhra (`-e cert_discovery_flag_issuer=emSign`).
   - Network devices, appliances, APIs: `check_tls_endpoints.yml`.
2. **Replace** them with certificates from the new CA: `../certbot_ca_migration/`, `../f5/`,
   `../network/`, `../iis_windows/`, ...
3. **Check again** with `check_tls_endpoints.yml` until nothing presents an eMudhra certificate.
4. **Remove trust** with `remove_ca_trust.yml`.

Remove trust last: if clients stop trusting eMudhra while servers still present eMudhra
certificates, those connections break.

## check_tls_endpoints.yml (server side)

Connects to each address in `tls_endpoints`, the same way a browser would, reads the
certificate it presents, and reports who signed it. It changes nothing. The job fails if any
endpoint presents an eMudhra certificate; unreachable endpoints are reported, not fatal.

```
core-sw01.example.com:443    - issuer emSign SSL CA - G1, expires 20270114193125Z
lb-vip01.example.com:443     - issuer New Trusted CA, expires 20270301120000Z
partner-api.example.com:443  - UNREACHABLE: Failed to get cert ... Connection refused
Still using an emSign certificate: core-sw01.example.com
```

**Use it for what you can't log into:** network device admin interfaces, appliances, load
balancer addresses, and APIs. Nothing is installed on the endpoints, and their addresses
usually come from an existing list: the device inventory, the CMDB, or the certificate
management tool.

**For RHEL hosts, start with `../discovery/` instead.** A list of hosts doesn't tell you which
ports present a certificate; discovery works that out from what's installed and configured
on each host.

It's also useful as the **final outside check** after replacing certificates: discovery shows
what a config file says, while this shows what clients actually receive. That catches a
service that wasn't reloaded, or a load balancer still presenting the old certificate.
Scheduled in AAP, it keeps checking that nothing goes back to the old CA.

## remove_ca_trust.yml (client side)

Takes eMudhra off the list of CAs each RHEL host trusts:

1. **System trust store:** copies the six eMudhra CA certificates in `files/distrust/` into
   RHEL's "never trust these" folder, `/etc/pki/ca-trust/source/blocklist/`, and runs
   `update-ca-trust`. Everything that uses the system store stops trusting eMudhra: curl,
   Python, OpenSSL and, on RHEL, the system Java. The blocklist entry also survives
   `ca-certificates` package updates.
2. **Java truststores RHEL doesn't manage** (a Java runtime bundled with an application, or an
   application's own truststore): removes the eMudhra entries you list, after backing up the
   file to `<path>.bak`.
3. **Checks** the host no longer trusts any CA named `emSign`.

`files/distrust/` holds the six eMudhra roots shipped in RHEL/Fedora `ca-certificates`. Add the
compromised intermediate CAs there and to `distrust_certs` too, so they're distrusted even if
a server sends them.

```bash
# See what would change first (in AAP: job type "Check")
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

Find them with `find / -name cacerts -type f`, and their eMudhra entries with
`keytool -list -keystore <path> -storepass <password> | grep -i emsign`. (On RHEL the system
`/etc/pki/java/cacerts` is a link into the system store and is already covered by step 1.)

## Requirements

`ansible-galaxy collection install -r requirements.yml` (`community.general`,
`community.crypto`), and the Python `cryptography` library in the execution environment.

Tested on Fedora 41 with the stock `ca-certificates` (which still contained all six emSign
roots), a copied Java truststore, and nginx endpoints with certificates from a fake "emSign"
CA and a fake new CA.
