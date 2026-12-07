# Credential Examples

Patterns for cases where AAP's "one credential per Job Template" model doesn't
line up with how an external secrets system is actually set up, plus examples
of registering custom credential types for systems AAP has no built-in type
for.

## `setup_servicenow_credential.yml`

The simple case: ServiceNow has no built-in AAP credential type, but also no
per-host complexity -- `servicenow.itsm` modules and the ServiceNow inventory
plugin both just read `SN_HOST` / `SN_USERNAME` / `SN_PASSWORD` from the
environment. This one-time playbook registers a custom "ServiceNow" credential
type with those three fields and injects them as both `env` and `extra_vars`,
then creates a credential of that type. See `../servicenow_examples/README.md`
for this credential attached to a real job template.

Note the injector values are escaped as `"{{ '{{ SN_HOST }}' }}"` rather than
plain `"{{ SN_HOST }}"` -- without the escaping, Ansible's own templating
would try (and fail) to resolve `SN_HOST` as a local variable when this setup
playbook runs. The escaped form renders to the literal string `{{ SN_HOST }}`,
which is what needs to be stored in AAP so *it* can evaluate that template
later, at job-run time, against the credential's actual input values.

For the raw Input/Injector configuration (if you'd rather create the
credential type by hand in the AAP UI instead of running the playbook), see
"Doing it manually in the AAP UI" in `../servicenow_examples/README.md`.

## `per_host_cyberark_credentials.md`

CyberArk is often configured with one vaulted account **per target host**, but an
AAP Job Template only accepts one Machine credential per launch. This doc works
through the options and lands on resolving the secret per host, inside the play,
via a direct call to CyberArk's Central Credential Provider (CCP) REST API — the
same reframe used in `../windows_examples/wsman_mapping_credential_options.md`:
the AAP credential only needs to authenticate to the system that resolves the
real secret, not be the real secret itself.

- `setup_aap_credential.yml` — one-time registration of a custom AAP credential
  type that stores CyberArk CCP connection details (not a host password).
- `get_cyberark_credential.yml` — standalone `localhost` test of CCP connectivity
  and the Safe/Object naming convention, before wiring it into real inventory.
- `set_per_host_credential_tasks.yml` (Option A, recommended default) — resolves
  the per-host secret as the first task of a play, via CyberArk's official
  `cyberark.pas.cyberark_credential` module, before any task needs a real
  connection to the target.
- `group_vars_example/all.yml` (Option B) — resolves `ansible_password` per host
  directly from `group_vars`/`host_vars` via a lookup, no extra collection
  required.

## Requirements

- `ansible.controller` collection (or `awx.awx`) — for `setup_aap_credential.yml`
  and `setup_servicenow_credential.yml`.
- `cyberark.pas` collection — only for Option A
  (`set_per_host_credential_tasks.yml`).
- No extra collection for Option B — it uses `ansible.builtin.url`, which ships
  with `ansible-core`.
- CyberArk CCP reachable over HTTPS from wherever the lookup/module runs.
- `servicenow.itsm` collection — only needed where the resulting ServiceNow
  credential is actually used (see `../servicenow_examples/`), not by
  `setup_servicenow_credential.yml` itself.

## See Also

- `../servicenow_examples/README.md` — the ServiceNow credential type and
  credential from `setup_servicenow_credential.yml` used end-to-end in a job
  template.
- `../windows_examples/wsman_mapping_credential_options.md` — the analogous
  per-host-credential problem for Windows WinRM, and the "indirection, not
  password replacement" insight this directory reuses.
- `../Azure_Key_Vault_examples/` — simpler single-secret lookup pattern this
  directory's standalone test playbook follows.
- `../credentials_by_group/` — the opposite shape of problem: scoping one
  narrow credential per inventory group to reduce blast radius, instead of
  fitting one credential to many per-host secrets.
