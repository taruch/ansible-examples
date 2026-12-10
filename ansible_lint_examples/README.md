# ansible-lint Examples

Worked examples of configuring and extending [`ansible-lint`](https://ansible.readthedocs.io/projects/lint/) to
enforce the practices described in:

- [Ansible Automation Good Practices (redhat-cop)](https://redhat-cop.github.io/automation-good-practices/)
- [Ansible Tips and Tricks](https://docs.ansible.com/projects/ansible/latest/tips_tricks/ansible_tips_tricks.html)

Every example here was run against `ansible-lint 6.22.2` / `ansible-core 2.14.18` (what's currently installed in
this environment) to confirm it actually fires or passes as described. Newer ansible-lint releases add rules and
config keys this version doesn't have — called out inline where it matters.

## Layout

```
ansible_lint_examples/
├── .ansible-lint              # strict (profile: production) config + custom rule wiring
├── bad_examples/playbook.yml  # one violation per ansible-lint rule, annotated
├── good_examples/playbook.yml # the same playbook, fixed
├── roles/
│   ├── bad_role_example/      # var-naming + loop-var collisions
│   └── good_role_example/     # namespaced vars, loop_var, handler, meta/main.yml
└── custom_rules/
    └── no_hosts_all.py        # a hand-written rule for something ansible-lint doesn't check
```

## Quick start

```bash
cd ansible_lint_examples

# Clean examples pass the strict config:
ansible-lint -c .ansible-lint good_examples/ roles/good_role_example/

# bad_examples/ and roles/bad_role_example/ are listed in exclude_paths (like a real
# project excludes a known-bad fixture). exclude_paths only blocks a *directory*
# argument -- name a file inside it explicitly to lint it anyway:
ansible-lint -c .ansible-lint bad_examples/playbook.yml            # 36 findings
ansible-lint -c .ansible-lint roles/bad_role_example/defaults/main.yml roles/bad_role_example/tasks/main.yml
```

## bad_examples → good_examples: rule map

Each task in `bad_examples/playbook.yml` is commented with the rule it trips. Short version:

| Smell | Rule | Fix (see `good_examples/playbook.yml`) |
|---|---|---|
| `hosts: all` | `no-hosts-all` (custom, see below) | Require the target explicitly, no silent "everywhere" default |
| Bare module names (`yum:`, `copy:`...) | `fqcn[action-core]` | `ansible.builtin.yum`, etc. — unambiguous even with 3rd-party collections installed |
| `state: latest` | `package-latest` | `state: present`, pin a version if you need reproducibility |
| `template`/`copy` with no `mode:` | `risky-file-permissions` | Always set `mode:` explicitly — don't depend on the executing user's umask |
| `{{foo}}` | `jinja[spacing]` | `{{ foo }}` |
| `command: chdir=/x ./y.sh` | `no-free-form` | `args: {chdir: /x}` — free-form `k=v` strings aren't validated |
| `ignore_errors: true` | `ignore-errors` | `failed_when:` naming the specific acceptable failure |
| `shell: "a \| b"` | `risky-shell-pipe` / `no-changed-when` | `set -o pipefail`, explicit `changed_when` |
| Standalone `command: systemctl restart ...` gated by `when:` | `no-handler` | `notify:` + a handler, triggered only when the preceding task actually changed something |
| `when: var == True` | `literal-compare` | `when: var` / `when: var \| bool` |
| `local_action: command ...` | `deprecated-local-action` | The real module with `delegate_to: localhost`, or just the module directly |
| `with_items: a_list` | `deprecated-bare-vars` | `with_items: "{{ a_list }}"` |
| `myPackageName`, `Deploy_Env` | `var-naming[pattern]` | `snake_case` everywhere |
| Role var `package_names` | `var-naming[no-role-prefix]` | `bad_role_example_package_names` — can't collide with another role's variable of the same name |
| `loop:` with no `loop_control.loop_var` inside a role | `loop-var-prefix[missing]` | `loop_var: good_role_example_item` — an unprefixed `item` can be clobbered by an outer loop in the calling playbook |

## Custom rule: `no-hosts-all`

ansible-lint has no rule against `hosts: all`, because it's syntactically fine and sometimes genuinely what you
want. This repo's own convention is that playbooks should fail safe: an accidental run against every host in
inventory (especially for anything destructive — cleanup, log rotation, deletions) is a worse outcome than a run
that does nothing because the target wasn't passed. `custom_rules/no_hosts_all.py` flags:

- a literal `hosts: all` or `hosts: "*"`
- a parameterized `hosts: "{{ some_var | default('all') }}"` — same failure mode, just one step removed

Three non-obvious things we hit wiring this in, all worth knowing before you write your own rule:

1. **`rulesdir:` replaces the built-in rules unless you also set `use_default_rules: true`.** Without it,
   ansible-lint silently runs *only* your custom rules — every `fqcn`, `name`, `no-changed-when`, etc. finding
   just disappears, with no warning that anything was disabled.
2. **`profile: <name>` unloads any rule not in that profile's built-in list**, including custom ones — there's no
   config key to add a custom rule to a profile. The escape hatch is the `unloadable = True` class attribute (the
   same one core uses for `syntax-check`/`schema`/etc.), which exempts a rule from profile-based unloading. Without
   it, `no-hosts-all` would silently stop firing the moment `profile: production` is set. This also means some
   opt-in built-in rules (`loop-var-prefix` is one) simply **cannot** run under a profile at all in this version —
   you have to drop `profile:` to see them, which is why the rule map above tests that one separately.
3. **The project root is wherever the config file lives**, and `rulesdir` paths resolve relative to it — not to
   your current directory. Keep `.ansible-lint` next to the directories it references, or use absolute paths.

## Gotchas discovered while building this

- **`exclude_paths` only blocks directory arguments, not files named explicitly inside them.** Passing
  `bad_examples/` as an argument is a no-op under this config; passing `bad_examples/playbook.yml` lints it fully.
  Useful for keeping a known-bad fixture out of routine `ansible-lint .` runs while still being able to test it.
- **ansible-lint's `syntax-check` evaluates Jinja templates with no runtime variables defined.** A deliberately
  fail-safe pattern like `hosts: "{{ target_hosts | default('') }}"` gets flagged as a hard, unskippable error
  ("the field 'hosts' is required, and cannot have empty values") — because at lint time `target_hosts` really is
  undefined and the default really does render to `''`. `ansible-playbook` enforces the exact same rule at runtime,
  which is actually the point (it refuses to run rather than silently matching nothing or everything) — but it
  means this pattern can never be made lint-clean. `good_examples/playbook.yml` uses
  `hosts: "{{ target_hosts }}"` instead: no default, so a missing target is an "undefined variable" error both at
  lint time (fixable with the `extra_vars:` key below) and at runtime.
- `extra_vars:` in `.ansible-lint` can hand static analysis a throwaway value for a variable your playbook
  requires via `-e`, without changing runtime behavior — see how it's used for `target_hosts` in `.ansible-lint`.

## Beyond ansible-lint

Linting catches syntax and idiom. It can't catch intent, design, or anything that requires actually running the
code. These are straight from the redhat-cop guide and the Ansible tips/tricks page — ansible-lint has no rule for
any of them, and in most cases can't, even in principle:

- **True idempotency.** `no-changed-when` only checks that you *set* `changed_when`/`creates`/`removes` on
  `command`/`shell` — it has no way to verify the condition you wrote is actually correct, or that a custom module
  is idempotent. That requires running the playbook twice and diffing, which is what
  [Molecule](https://ansible.readthedocs.io/projects/molecule/) convergence/idempotence tests are for.
- **Check-mode (`--check`) correctness.** Nothing statically verifies your custom modules/tasks behave sanely
  under `--check` — only running them in check mode does.
- **Role scope and single responsibility.** redhat-cop's guidance that a role should do one thing (and that
  cross-cutting concerns belong in their own role rather than bolted onto an existing one) is a design review
  question, not a parseable property.
- **Meaningful task names.** `name[missing]`/`name[casing]` only check that a name exists and is capitalized —
  not that `name: Fix the thing` is a useless name next to `name: Restart nginx after config change`.
- **Variable precedence surprises.** Ansible's [22-level precedence
  order](https://docs.ansible.com/ansible/latest/playbook_guide/playbooks_variables.html#variable-precedence-where-should-i-put-a-variable)
  is a frequent source of "why did my `group_vars` setting get silently overridden" bugs. No lint rule inspects
  precedence across files.
- **Secrets hygiene.** ansible-lint's `no-log-password` rule (opt-in; enabled in `.ansible-lint` here) only checks
  that tasks referencing a `password`-like key set `no_log: true` — it does not scan for hardcoded credentials,
  and it has no opinion on whether you're actually using `ansible-vault` for `group_vars`/`host_vars` secrets. A
  dedicated secrets scanner (`gitleaks`, `detect-secrets`) covers what lint doesn't.
- **Performance choices** — baking `collections/requirements.yml` into a custom execution environment instead of
  resolving at runtime, `serial:`/`forks` tuning, fact caching, SCM cache timeouts on AAP Projects (see the root
  `CLAUDE.md` "Performance Optimization" section). All operational decisions, none lintable.
- **Host-targeting safety beyond the literal patterns `no-hosts-all` catches.** E.g. a `limit:` that's too broad,
  or a workflow template chaining a destructive job to the wrong inventory — these require reviewing intent, not
  syntax.
- **Testing strategy.** ansible-lint is static analysis; it never executes a task. [Molecule](https://ansible.readthedocs.io/projects/molecule/)
  (or a real AAP job against a scratch environment) is what actually proves a playbook/role works.
- **Code review for correctness.** Nothing here replaces a human reading the diff and asking "is this the right
  fix," same as any other language.

The practical takeaway: wire up what ansible-lint *can* check (this directory gives you a working strict config
plus one worked custom-rule example), and keep a short checklist — or a PR template, or a reviewer habit — for
everything in this section that it structurally can't.
