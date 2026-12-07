# ServiceNow ITSM Examples

Playbooks demonstrating three separate ServiceNow ITSM integrations:
**CMDB** configuration item management, **Incident** enrichment, and
**Change Request** scheduling in AAP. They share a common connection pattern
(`SN_HOST`/`SN_USERNAME`/`SN_PASSWORD`, via the `servicenow.itsm` collection)
but are otherwise independent — use whichever playbooks match the ITSM
process you're integrating with.

## Prerequisites

- ServiceNow instance with ITSM plugin
- `servicenow.itsm` collection installed (`ansible-galaxy collection install servicenow.itsm`)
- `ansible.windows` collection installed (only needed for the Windows-targeted playbooks)
- ServiceNow connectivity, provided either way:
  - **Local/CLI testing** — environment variables:
    - `SN_HOST` — ServiceNow instance URL (e.g., `https://instance.service-now.com`)
    - `SN_USERNAME` — ServiceNow username
    - `SN_PASSWORD` — ServiceNow password
  - **Running as an AAP job template** — a `ServiceNow` credential attached to the
    job template (see [AAP Credential Type Setup](#aap-credential-type-setup) below)
- `hosts` in this directory is a sample static inventory for local testing —
  point `-i hosts` at your own targets or replace `_hosts` with a group/host
  from your own inventory

## AAP Credential Type Setup

AAP has no built-in ServiceNow credential type — `servicenow.itsm` modules and the
ServiceNow inventory plugin (`../inventory_dynamic_examples/servicenow/`) both just
read `SN_HOST` / `SN_USERNAME` / `SN_PASSWORD` from the environment, so one custom
credential type covers both uses.

Run once against the controller:

```bash
ansible-playbook setup_aap_credential.yml \
  -e controller_host=https://aap.example.com \
  -e controller_username=admin \
  -e controller_password=secret \
  -e sn_host=https://instance.service-now.com \
  -e sn_username=svc-ansible \
  -e sn_password=secret
```

This registers:

- A **"ServiceNow" custom credential type** (`kind: cloud`) with three input
  fields — `SN_USERNAME`, `SN_PASSWORD` (secret), `SN_HOST` — all required.
  It injects them as both `env` and `extra_vars` so the same credential works
  whether a job template calls `servicenow.itsm` modules directly or syncs a
  "Sourced from a Project" ServiceNow inventory.
- A **"ServiceNow" credential** of that type, populated with the values passed
  in via `-e`.

Attach the resulting "ServiceNow" credential to any job template that runs
these playbooks, instead of setting `SN_HOST`/`SN_USERNAME`/`SN_PASSWORD` as
plain-text extra vars on the template.

Requires the `ansible.controller` collection (`awx.awx` on older AAP/Tower).

### Doing it manually in the AAP UI

If you'd rather not run the playbook, create the same credential type by hand:

**Controller → Credential Types → Add**

| Field | Value |
|-------|-------|
| Name | `ServiceNow` |
| Kind | Cloud |

Input configuration:

```yaml
fields:
  - id: SN_USERNAME
    type: string
    label: Username
  - id: SN_PASSWORD
    type: string
    label: Password
    secret: true
  - id: SN_HOST
    type: string
    label: Snow Host
required:
  - SN_USERNAME
  - SN_PASSWORD
  - SN_HOST
```

Injector configuration:

```yaml
env:
  SN_HOST: '{{ SN_HOST }}'
  SN_PASSWORD: '{{ SN_PASSWORD }}'
  SN_USERNAME: '{{ SN_USERNAME }}'
extra_vars:
  SN_HOST: '{{ SN_HOST }}'
  SN_PASSWORD: '{{ SN_PASSWORD }}'
  SN_USERNAME: '{{ SN_USERNAME }}'
```

Then **Controller → Credentials → Add**, pick credential type `ServiceNow`,
and fill in your instance's `SN_HOST` / `SN_USERNAME` / `SN_PASSWORD`.

This is the same credential type documented in
`../inventory_dynamic_examples/servicenow/README.txt` for the ServiceNow
inventory source — create it once and reuse it for both.

## Required Permissions

The credential above only covers *authentication*. The account it
authenticates as also needs *authorization* on each side — least privilege,
not an admin account on either platform.

### AAP → ServiceNow (playbooks in this directory)

The ServiceNow account behind `SN_USERNAME`/`SN_PASSWORD` (or an OAuth 2.0
app endpoint, if you authenticate that way instead) needs:

- **CMDB** (`itsm_ci_create*.yml`, `itsm_ci_get.yml`, `itsm_service_setup.yml`):
  `cmdb_read` for inventory/lookup use, plus read/write ACLs on the CI tables
  being written — `cmdb_ci`, `cmdb_rel_ci`, and the specific CI type tables
  used here (`cmdb_ci_vmware_instance`, `cmdb_ci_service`).
- **Incidents** (`incident_enrichment*.yml`): `sn_incident_read` /
  `sn_incident_write` / `sn_incident_create`, or the broader `itil` role if
  granular roles aren't set up in your instance.
- **Change Requests** (`schedule_create.yml`): `sn_change_read` (this
  playbook only reads the Change Request's start date via
  `change_request_info`; add `sn_change_write`/`sn_change_create` if you
  extend it to also update the CR).
- **Table API access** for whichever tables the above touch — either the
  `rest_api_explorer` role or explicit per-table ACLs for the `GET`/`POST`/
  `PUT` operations the modules perform.
- If you use the `servicenow.itsm.problem` module, the "API for Red Hat
  Ansible Certified Content Collection" app from the ServiceNow Store may be
  required for full Problem API support, and may define its own role.

### ServiceNow → AAP (not used by this directory, but common in the same integration)

If ServiceNow instead launches AAP job templates (e.g. via the Ansible Spoke
in IntegrationHub, or Event-Driven Ansible), the account/token ServiceNow
authenticates with needs AAP-side RBAC permissions:

- **Execute** on the specific job template(s) ServiceNow is allowed to
  launch (not a blanket admin role).
- **Use** on the inventory, if ServiceNow selects or overrides inventory at
  launch time.
- Read access to job status/output if ServiceNow polls or reports on run
  results.
- Authenticate via an AAP **OAuth 2.0 Application** (Client ID/Secret) rather
  than a personal username/password — this is the recommended method. A
  `write` scope is needed to launch jobs; `read` is enough for status-only
  polling.

### Key considerations

- **Principle of least privilege** — scope roles/ACLs/RBAC to exactly the
  tables and job templates this integration touches, not `itil`/admin by
  default.
- **Dedicated integration accounts** — create a service account on each side
  specifically for this integration, separate from any human user, for
  auditability.
- **Test with the real (restricted) account**, not an admin account, so
  permission gaps surface before production use.

## 1. CMDB: Configuration Item Management

Register hosts and the services running on them as Configuration Items (CIs)
in the CMDB, and keep them updated.

- `itsm_ci_create.yml` — gathers facts inline (facts + packages + services +
  an example custom fact), checks whether a `cmdb_ci_vmware_instance` CI
  already exists for the host (by `ansible_fqdn`), and creates or updates it.
  This is the current/maintained version.
- `itsm_ci_create_orig.yml` — an earlier, VMware-hypervisor-facts-based
  version of the same playbook (keys off a `vm_name` var and `new_vm_info`
  hypervisor facts instead of guest-gathered `ansible_facts`). Kept for
  reference; prefer `itsm_ci_create.yml` for new work.
- `itsm_ci_create_facts_linux.yml` / `itsm_ci_create_facts_windows.yml` —
  standalone fact-gathering playbooks covering the same data
  `itsm_ci_create.yml` gathers inline (including the installed-software list
  on Windows). Useful as a separate AAP job template with **Use Fact Cache**
  enabled if you want fact gathering decoupled from CI creation/update.
- `itsm_ci_get.yml` — looks up and debug-prints an existing CI by name; handy
  for checking what a previous create/update actually wrote.
- `itsm_service_setup.yml` — installs Tomcat (via the
  `tomcat_windows_install` role), registers it as a `cmdb_ci_service` CI, and
  creates a "Runs on" relationship to the VM CI.

## 2. Incident Enrichment

Automatically add diagnostic detail to an existing ServiceNow incident.

- `incident_enrichment.yml` — detects services that are set to auto-start but
  aren't running (Linux via `service_facts`, Windows via
  `win_service_info`) and appends the findings to the incident's work notes.
  Assumes the failure already happened and an incident already exists.
- `incident_enrichment_w_install.yml` — a self-contained variant that also
  *causes* the failure first (installs and kills `httpd` on Linux, installs
  and stops IIS on Windows) before enriching, useful for a demo where you
  don't want to pre-stage a broken service.
- `simulate_failure.yml` — stops the `Tomcat10` Windows service only, to pair
  with `incident_enrichment.yml` in the Tomcat-specific demo flow below.

## 3. Change Request Scheduling

- `schedule_create.yml` — looks up a Change Request's approved start date via
  `servicenow.itsm.change_request_info`, then creates (or deletes) an AAP
  schedule for a named job template (default: `Mark ServiceNow Change
  Request as Implementing`) to fire at that time, via
  `ansible.controller.schedule`. Requires the `ansible.controller` collection
  and `-e change_number=CHG0000015 -e _change_number=CHG0000015` (or edit the
  `vars:` block) when run.

## Demo Story Flow (CMDB + Incident, Tomcat-specific)

One concrete, end-to-end walkthrough combining use cases 1 and 2 above,
targeting a Windows host running Tomcat:

### Step 1: Register the VM in the CMDB

```bash
ansible-playbook itsm_ci_create.yml -e _hosts=aws_win1
```

### Step 2: Install Tomcat and register the service in the CMDB

```bash
ansible-playbook itsm_service_setup.yml -e _hosts=aws_win1
```

Requires the WAR file at
`../certificate_renewal_examples/tomcat_windows/files/hello.war` (built by
the `demo_prep` role) and a Windows target host with WinRM configured.

### Step 3: Simulate a service failure

```bash
ansible-playbook simulate_failure.yml -e _hosts=aws_win1
```

### Step 4: Create an incident in ServiceNow

Manually create an incident in the ServiceNow UI, referencing the Tomcat
service. Note the incident number (e.g., `INC0010042`).

### Step 5: Enrich the incident with failed service details

```bash
ansible-playbook incident_enrichment.yml -e _hosts=aws_win1 -e req_number=INC0010042
```

## Playbook Reference

| Playbook | Use Case | Purpose |
|----------|----------|---------|
| `setup_aap_credential.yml` | Shared | One-time: register the "ServiceNow" AAP credential type and credential |
| `itsm_ci_create.yml` | CMDB | Create/update a VM CI (current version) |
| `itsm_ci_create_orig.yml` | CMDB | Earlier VMware-facts-based version, kept for reference |
| `itsm_ci_create_facts_linux.yml` | CMDB | Standalone Linux fact-gathering, decoupled from CI create/update |
| `itsm_ci_create_facts_windows.yml` | CMDB | Standalone Windows fact-gathering, decoupled from CI create/update |
| `itsm_ci_get.yml` | CMDB | Query and display a CI from the CMDB |
| `itsm_service_setup.yml` | CMDB | Install Tomcat, register as a service CI, link to VM |
| `incident_enrichment.yml` | Incident | Detect failed services and enrich an existing ServiceNow incident |
| `incident_enrichment_w_install.yml` | Incident | Self-contained: causes a service failure, then enriches |
| `simulate_failure.yml` | Incident | Stop the Tomcat10 Windows service to simulate an outage |
| `schedule_create.yml` | Change | Create/delete an AAP schedule tied to a Change Request's start date |
| `ansible-navigator.yml` | Supporting | `ansible-navigator` execution-environment settings for this directory |
| `hosts` | Supporting | Sample static inventory for local testing |
