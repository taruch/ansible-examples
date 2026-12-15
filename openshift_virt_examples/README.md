# OpenShift Virtualization Provisioning and Day-2 Operations with AAP

Survey-driven AAP content that shows OpenShift Virtualization + AAP can meet these requirements:
standard naming, VM tagging, Windows domain join, Linux post-deployment, and day-2 operations.
It's a proof of capability with placeholder standards, not a finished implementation.
Builds on the CNV content in [ansible/product-demos](https://github.com/ansible/product-demos/tree/main/openshift).

All VM operations run on `localhost` and talk to the OpenShift API.

## Provisioning workflow (requirements 4–7)

`OCP Virt | Build | Provision VM` is a workflow with one survey (agency, role, environment, location,
billing, OS, size). It runs these nodes:

1. **Create VM** (`vm_provision.yml`):
   - **Naming (4).** Builds the name from the survey answers using `ocpv_name_pattern` in
     `vars/standards.yml` (e.g. `{AGENCY}{ROLE}{ENV}{SEQ}` → `dotwebp003`). `{SEQ}` is one more than
     the highest number already used for that prefix in the agency's namespace, so numbers
     freed by deleting a VM aren't reused. Windows names are checked against the
     15-character NetBIOS limit.
   - **Tagging (5).** Applies agency, role, environment, location and billing as OpenShift labels
     on the VM, its pod template (so cost management can report by tag), and its root disk. The
     original billing text is kept in an annotation, because label values can't contain spaces.
   - **Tenancy.** Each agency maps to its own namespace.
   - **Manifest.** The VirtualMachine definition is `templates/vm_provision.yml.j2`, a plain
     manifest with the standards values filled in.
2. **Post-Deploy Windows (6)** (`post_deploy_windows.yml`): renames the computer to the standard
   name and joins the agency's AD domain. The join account comes from one *AD Domain Join Accounts*
   credential that holds a YAML map of all domains, so 17 domains need one AAP credential.
3. **Post-Deploy Linux (7)** (`post_deploy_linux.yml`): registers with Satellite using the
   environment's activation key, installs the role's packages, and writes the tags as Ansible
   local facts.

Both post-deploy nodes always run. Each exits immediately when the VM is the other OS family,
because AAP workflows can't branch on a variable.

All standards live in `vars/standards.yml`: agencies, roles, environments, locations, OS images,
domains, networks and activation keys. To change the convention, edit that file and keep the
survey choices in `setup.yml` (`_build_survey`) matching its keys.

**Other ways to launch a build.** The workflow, `Create VM` and the portal launcher below all use
the same survey (`_build_survey` in `setup.yml`).
- **Self-service automation portal.** The portal syncs job templates only, not workflows, so the
  workflow doesn't appear there. Use `OCP Virt | Build | Provision VM (Portal)`
  (`vm_provision_launch.yml`) instead. It launches the workflow with the survey answers and waits
  for it, failing if the workflow fails. The workflow runs as the user in the AAP credential, so
  anyone who can run the launcher can run a build.
- **Create VM on its own.** `OCP Virt | Build | Create VM` can be launched directly. It builds the
  VM but skips post-deploy (domain join or Satellite registration). It also prompts for extra
  vars, which override anything, including `vars/standards.yml`.

**Inventory.** The templates use the *OCP Virt VMs* inventory, synced from
`inventory.kubevirt.yml`. That source covers the agency namespaces and creates a group per tag
value (`agency_dot`, `role_web`, `environment_d`, `billing_...`). It syncs whenever a template
using it launches, so a VM appears in AAP as soon as the workflow's post-deploy nodes start. If you
add an agency or change `ocpv_label_prefix`, update `inventory.kubevirt.yml` too. Stopped VMs
(like an unstarted clone) are listed as hosts. The tag groups and the connection address come from
the running instance, so a stopped VM only gets them after it starts and the inventory syncs again.

**Networking and reachability.** Post-deploy needs AAP to connect to the VM over SSH or WinRM.
- **Bridged VLAN** (set an environment's `network` to a NetworkAttachmentDefinition like
  `default/vlan-prod`): the VM gets an address on the data-center network, VMware-style, and
  post-deploy runs.
- **Pod network** (`network: pod`, the default here): AAP can only reach the VM if AAP runs inside
  the same cluster (`ocpv_aap_can_reach_pod_network: true`). Otherwise both post-deploy nodes skip
  connecting to the VM and the workflow still succeeds. Post-Deploy Windows prints a **preview**
  instead: the agency's AD domain, DC and OU, the computer name, and which join account it picked
  from the credential. The password is never shown. This shows the domain is chosen correctly
  without needing an AD domain or a reachable VM.

The demo cluster has no bridged VLANs and AAP runs outside it. So the live demo shows naming,
tagging and the per-agency namespace, and post-deploy is shown as code.

Windows builds also need a sysprepped golden image registered as the `win2k22` DataSource, with
WinRM enabled and virtio-win guest tools installed.

## Requirement map (day-2, requirement 8)

| # | Requirement | Job template | Playbook |
|---|-------------|--------------|----------|
| a | Add storage (new or existing disk) | `OCP Virt \| Day 2 \| Add Disk` | `vm_storage.yml` |
| b | Add CPU / memory | `OCP Virt \| Day 2 \| CPU / Memory` | `vm_resources.yml` |
| c | Remote console access | `OCP Virt \| Day 2 \| Remote Console Access` | `vm_console.yml` |
| d | Snapshots: create / revert / delete | `OCP Virt \| Day 2 \| Snapshots` | `vm_snapshot.yml` |
| e | Power on / off / restart | `OCP Virt \| Day 2 \| Power` | `vm_power.yml` |
| f | Add / remove NIC | `OCP Virt \| Day 2 \| Network Interface` | `vm_nic.yml` (placeholder: needs a secondary network) |
| g | Clone VM | `OCP Virt \| Day 2 \| Clone VM` | `vm_clone.yml` |
| h | Mount / dismount ISO | `OCP Virt \| Day 2 \| ISO Mount / Dismount` | `vm_iso.yml` |
| i | Schedule CPU / memory increase | `OCP Virt \| Day 2 \| Schedule CPU / Memory` | `vm_schedule_resources.yml` |
| – | Delete VM (decommission) | `OCP Virt \| Day 2 \| Delete VM` | `vm_delete.yml` |

## Behavior

**Live change vs. restart (b, h).** These playbooks patch the VM spec and then read KubeVirt's
`RestartRequired` condition:
- If the cluster applied the change live (hot-plug), you're done.
- If it couldn't, the change is saved and the survey's *Restart the VM...?* answer decides whether
  the VM restarts now (`yes`) or at its next restart (`no`, the default).

The playbooks don't hard-code which changes can hot-plug, so they keep working as KubeVirt's
hot-plug support grows.

| Action | Running VM | Notes |
|--------|------------|-------|
| Add disk | Hot-plugged (`addvolume`, SCSI bus) and persisted to the VM spec | Stopped VMs get a virtio disk |
| CPU | Hot-plug when LiveUpdate is enabled | Scales `sockets`; vCPU count must be a multiple of cores × threads |
| Memory | Hot-plug only if the VM uses `domain.memory.guest` | VMs using `resources.requests.memory` need a restart |
| InstanceType VMs | Switches `spec.instancetype` (e.g. `u1.medium` → `u1.large`) | CPU/memory can't be set directly on these VMs |
| ISO | Usually needs a restart | Mounting into an existing CD-ROM slot swaps the disc |
| Snapshot create | Online (no downtime) | Guest agent recommended for consistency |
| Snapshot revert | VM is stopped, restored, and restarted if it was running | Blank name = newest snapshot for that VM |
| Clone | Same namespace only | New MAC addresses and SMBIOS serial are generated; the guest OS identity is copied |

**Remote console (c).** An AAP job can't host an interactive VNC session. Instead, the template
grants the user `vnc`/`console` access to **that one VM** through a namespaced Role/RoleBinding,
then prints the web console URL and the `virtctl vnc` / `virtctl console` commands. Run it again
with `revoke` to remove access.

**Delete VM.** You type the VM name a second time to confirm. The root disk goes with the VM.
The playbook also deletes the VM's other DataVolume disks, including blank disks from *Add Disk*
(named `<vm>-disk-*`) that a snapshot revert detached. It also deletes the VM's snapshots and the
console Role/RoleBindings. Disks still used by another VM, and existing PVCs attached through
*Add Disk*, are always kept. The next inventory sync removes the host.

**Scheduling (i).** Creates a one-time AAP schedule on the *CPU / Memory* template and passes the
survey answers through as `extra_data`. If the time is in the past, the schedule is deleted and
the job fails. Manage pending changes under *Templates → CPU / Memory → Schedules*.

## Prerequisites

Cluster:
- OpenShift Virtualization 4.18+ (`snapshot.kubevirt.io/v1beta1`, per the 4.18 docs). The clone
  template defaults to `clone.kubevirt.io/v1beta1` (upstream KubeVirt). If the job reports the kind
  isn't found, set `clone_api_version: clone.kubevirt.io/v1alpha1` (and `snapshot_api_version`
  likewise on older clusters).
- **LiveUpdate** VM rollout strategy, for CPU/memory hot-plug. Without it, those changes just
  report `RestartRequired`.
- Storage class with CSI snapshot support, for snapshots and clones.
- A service account token with permission to manage VirtualMachines, VirtualMachineInstances,
  DataVolumes, PVCs, snapshots, restores, clones, and
  Roles/RoleBindings in the target namespaces. Read access to `consoles.config.openshift.io` is
  optional; it's only used to print the console URL.

AAP:
- Credential of type **OpenShift or Kubernetes API Bearer Token**.
- Credential of type **Red Hat Ansible Automation Platform** (scheduling template only).
- An execution environment containing `kubernetes.core`, `redhat.openshift_virtualization` 2.3.0 or
  later, `ansible.controller`, and the Python
  `kubernetes` library. See `collections/requirements.yml`. Bake these into the EE rather than
  installing them at project sync.

## Deploy the job templates

1. Edit the **Tunables** block at the top of `setup.yml` (organization, credential names, EE,
   SCM URL, default namespace).
2. Make sure these already exist in AAP under the names set in the tunables: the OpenShift API
   credential, the AAP credential, the Linux and Windows machine credentials, and the execution
   environment. `setup.yml` creates everything else, including the *OCP Virt VMs* inventory and
   the *AD Domain Join Accounts* credential with placeholder accounts.
3. Apply it:

   ```bash
   ansible-navigator run -mstdout openshift_virt_examples/configure_aap.yml \
     -e aap_hostname=... -e aap_username=... -e aap_password=... -e aap_validate_certs=false
   ```

## Run without AAP

The playbooks pick up the same `K8S_AUTH_*` environment variables that the AAP credential injects:

```bash
export K8S_AUTH_HOST=https://api.cluster.example.com:6443
export K8S_AUTH_API_KEY=$(oc whoami -t)
export K8S_AUTH_VERIFY_SSL=false
ansible-playbook openshift_virt_examples/vm_power.yml \
  -e vm_name=rhel9 -e vm_namespace=vms -e power_action=restart
```

## Differences from product-demos

- product-demos' *Restore Latest VM Snapshots* sorts snapshots by `creationTimestamp` ascending
  and takes the first one, so it actually restores the **oldest** snapshot. `vm_snapshot.yml`
  restores a named snapshot, or the newest one if the name is blank.
- product-demos uses the deprecated `snapshot.kubevirt.io/v1alpha1` API and the `spec.running` field,
  and it stops the VM to take a snapshot. These playbooks use `v1beta1`, start/stop/restart VMs with
  `redhat.openshift_virtualization.kubevirt_vm` (which handles both `running` and `runStrategy`), and
  take snapshots online.
