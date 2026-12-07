# ServiceNow CMDB Demo Playbooks

End-to-end demo that registers a VM and its application service in the ServiceNow CMDB, then uses incident enrichment to automatically report failed services.

## Prerequisites

- ServiceNow instance with ITSM plugin
- `servicenow.itsm` collection installed (`ansible-galaxy collection install servicenow.itsm`)
- `ansible.windows` collection installed
- ServiceNow connectivity, provided either way:
  - **Local/CLI testing** — environment variables:
    - `SN_HOST` — ServiceNow instance URL (e.g., `https://instance.service-now.com`)
    - `SN_USERNAME` — ServiceNow username
    - `SN_PASSWORD` — ServiceNow password
  - **Running as an AAP job template** — a `ServiceNow` credential attached to the
    job template (see [AAP Credential Type Setup](#aap-credential-type-setup) below)
- Windows target host with WinRM configured
- WAR file at `../certificate_renewal_examples/tomcat_windows/files/hello.war` (built by the `demo_prep` role)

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

## Demo Story Flow

### Step 1: Register the VM in the CMDB

```bash
ansible-playbook itsm_ci_create.yml -e _hosts=aws_win1
```

Gathers facts from the target host and creates (or updates) a VM Configuration Item in the `cmdb_ci_vm_instance` table.

### Step 2: Install Tomcat and register the service in the CMDB

```bash
ansible-playbook itsm_service_setup.yml -e _hosts=aws_win1
```

- Installs Java (Temurin JDK 21) and Apache Tomcat 10 via the `tomcat_windows_install` role
- Deploys a sample web application
- Sets the Tomcat service to auto-start
- Creates a `cmdb_ci_service` CI for Tomcat in ServiceNow
- Creates a "Runs on" relationship between the service CI and the VM CI

### Step 3: Simulate a service failure

```bash
ansible-playbook simulate_failure.yml -e _hosts=aws_win1
```

Stops the Tomcat10 Windows service, simulating an outage.

### Step 4: Create an incident in ServiceNow

Manually create an incident in the ServiceNow UI, referencing the Tomcat service. Note the incident number (e.g., `INC0010042`).

### Step 5: Enrich the incident with failed service details

```bash
ansible-playbook incident_enrichment.yml -e _hosts=aws_win1 -e req_number=INC0010042
```

Detects services that are set to auto-start but are not running, then updates the incident's work notes with the findings.

## Playbook Reference

| Playbook | Purpose |
|----------|---------|
| `setup_aap_credential.yml` | One-time: register the "ServiceNow" AAP credential type and credential |
| `itsm_ci_create.yml` | Register a VM as a CI in the CMDB |
| `itsm_ci_get.yml` | Query and display a CI from the CMDB |
| `itsm_service_setup.yml` | Install Tomcat, register as a service CI, link to VM |
| `simulate_failure.yml` | Stop Tomcat to simulate an outage |
| `incident_enrichment.yml` | Detect failed services and enrich a ServiceNow incident |
| `schedule_create.yml` | Create Ansible Controller schedules for Change Requests |
