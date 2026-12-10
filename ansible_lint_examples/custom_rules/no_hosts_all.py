"""Custom ansible-lint rule: disallow unscoped `hosts: all` targeting.

ansible-lint ships no rule for this because `hosts: all` is syntactically
valid and sometimes genuinely intended. This repo's convention (see
../README.md "Beyond ansible-lint") is that playbooks should fail safe:
an accidental run against every host in inventory is a worse outcome than
a run that matches zero hosts and does nothing. This rule encodes that
convention so a reviewer doesn't have to remember to check for it by hand.

Install it by pointing ansible-lint at this directory, e.g. in
.ansible-lint:

    rulesdir:
      - custom_rules/

Flags two patterns:
  - a literal `hosts: all` (or `hosts: "*"`)
  - a parameterized `hosts: "{{ some_var | default('all') }}"`, which fails
    the same way the moment a caller forgets to pass `some_var`
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from ansiblelint.constants import LINE_NUMBER_KEY
from ansiblelint.rules import AnsibleLintRule

if TYPE_CHECKING:
    from ansiblelint.errors import MatchError
    from ansiblelint.file_utils import Lintable

_LITERAL_ALL = {"all", "*"}
_DEFAULT_ALL_RE = re.compile(r"""default\(\s*['"]all['"]\s*\)""")


class NoHostsAllRule(AnsibleLintRule):
    """Playbooks should not target `hosts: all` (literally or as a default)."""

    id = "no-hosts-all"
    description = (
        "Avoid `hosts: all`. Target a specific group, or if the group is "
        "parameterized, default it to an empty string so the play matches "
        "zero hosts (and errors/no-ops) when the caller forgets to pass a "
        "target -- rather than silently running everywhere."
    )
    severity = "HIGH"
    tags = ["idiom", "unpredictability"]
    version_added = "local"

    # ansible-lint's `profile:` setting (e.g. "production" in ../.ansible-lint)
    # unloads any rule whose ID isn't in its own built-in profile definition
    # (ansiblelint/data/profiles.yml) -- which obviously can't know about a
    # rule that lives outside the package. `unloadable = True` is the escape
    # hatch core uses for its own always-on rules (syntax-check, schema, ...)
    # and is what keeps a custom rule active under a strict profile.
    unloadable = True

    def matchplay(self, file: Lintable, data: dict[str, Any]) -> list[MatchError]:
        if file.kind != "playbook" or not isinstance(data, dict):
            return []

        hosts = data.get("hosts")
        if hosts is None:
            return []

        is_literal_all = isinstance(hosts, str) and hosts.strip() in _LITERAL_ALL
        is_default_all = isinstance(hosts, str) and bool(_DEFAULT_ALL_RE.search(hosts))

        if not (is_literal_all or is_default_all):
            return []

        return [
            self.create_matcherror(
                message=self.description,
                lineno=data.get(LINE_NUMBER_KEY, 1),
                tag=self.id,
                filename=file,
            ),
        ]

# To unit test a custom rule like this one, use ansible-lint's own test
# harness (`ansiblelint.testing.RunFromText` + the `rule_runner` pytest
# fixture from ansible-lint's conftest) rather than hand-rolling fixtures
# here -- see https://ansible.readthedocs.io/projects/lint/contributing/
# for the pattern the built-in rules use.
