from __future__ import (absolute_import, division, print_function)
__metaclass__ = type

DOCUMENTATION = r'''
    name: custom_rest_api
    plugin_type: inventory
    short_description: Inventory source for a non-standard, in-house REST CMDB
    description:
        - Queries a generic internal REST API (no official Ansible collection exists for it)
          and turns the JSON host list it returns into an Ansible inventory.
        - Use this as a starting template whenever the system you need to pull hosts from
          has no collection-provided inventory plugin (home-grown CMDB, niche SaaS, an
          internal asset database, a legacy ticketing/config system, etc).
    options:
        plugin:
            description: Token that ensures this is a source file for this plugin.
            required: true
            choices: ['custom_rest_api']
        api_endpoint:
            description: Base URL of the REST API, e.g. https://cmdb.example.com/api/v1
            required: true
            type: str
            env:
                - name: CUSTOM_REST_API_ENDPOINT
        api_token:
            description: Bearer token used to authenticate to the API.
            required: true
            type: str
            env:
                - name: CUSTOM_REST_API_TOKEN
        hosts_path:
            description: Path (relative to api_endpoint) that returns the list of hosts.
            type: str
            default: /hosts
        validate_certs:
            description: Verify SSL certificates on the API endpoint.
            type: bool
            default: true
        timeout:
            description: Socket timeout, in seconds, for API requests.
            type: int
            default: 30
    extends_documentation_fragment:
        - constructed
        - inventory_cache
'''

EXAMPLES = r'''
# custom_rest_api.yml
plugin: custom_rest_api
api_endpoint: https://cmdb.example.com/api/v1
api_token: "{{ lookup('env', 'CUSTOM_REST_API_TOKEN') }}"
validate_certs: true

compose:
  ansible_host: primary_ip

keyed_groups:
  - key: environment
    prefix: env
  - key: role
    prefix: role

groups:
  production: environment == 'production'

cache: true
cache_plugin: jsonfile
cache_timeout: 300
cache_connection: /tmp/custom_rest_api_cache
'''

import json

from ansible.errors import AnsibleError, AnsibleParserError
from ansible.module_utils.urls import open_url
from ansible.module_utils.common.text.converters import to_native
from ansible.plugins.inventory import BaseInventoryPlugin, Constructable, Cacheable


class InventoryModule(BaseInventoryPlugin, Constructable, Cacheable):
    """
    Minimal, self-contained inventory plugin for a non-standard REST source.

    This lives in ./inventory_plugins/ next to the inventory config file rather
    than in a collection. Ansible auto-discovers plugins there (or anywhere on
    ANSIBLE_INVENTORY_PLUGINS / inventory_plugins paths) -- no collection install
    or Galaxy publish is required to use it.
    """

    NAME = 'custom_rest_api'

    def verify_file(self, path):
        # Only claim YAML files that opt in with `plugin: custom_rest_api`
        if not super(InventoryModule, self).verify_file(path):
            return False
        return path.endswith(('custom_rest_api.yml', 'custom_rest_api.yaml'))

    def parse(self, inventory, loader, path, cache=True):
        super(InventoryModule, self).parse(inventory, loader, path)
        self._read_config_data(path)

        self.api_endpoint = self.get_option('api_endpoint').rstrip('/')
        self.api_token = self.get_option('api_token')
        self.hosts_path = self.get_option('hosts_path')
        self.validate_certs = self.get_option('validate_certs')
        self.timeout = self.get_option('timeout')

        cache_key = self.get_cache_key(path)
        use_cache = cache and self.get_option('cache')

        hosts = None
        if use_cache:
            try:
                hosts = self._cache[cache_key]
            except KeyError:
                pass

        if hosts is None:
            hosts = self._query_hosts()
            if cache:
                self._cache[cache_key] = hosts

        self._populate(hosts)

    def _query_hosts(self):
        """Call the external, non-standard API and return a list of host dicts."""
        url = '{0}{1}'.format(self.api_endpoint, self.hosts_path)
        headers = {
            'Authorization': 'Bearer {0}'.format(self.api_token),
            'Accept': 'application/json',
        }

        try:
            response = open_url(
                url,
                headers=headers,
                validate_certs=self.validate_certs,
                timeout=self.timeout,
            )
            data = json.loads(to_native(response.read()))
        except ValueError as e:
            raise AnsibleParserError('Could not parse JSON response from %s: %s' % (url, to_native(e)))
        except Exception as e:
            raise AnsibleError('Error contacting %s: %s' % (url, to_native(e)))

        # Adapt this to whatever envelope your API actually returns.
        return data.get('hosts', data if isinstance(data, list) else [])

    def _populate(self, hosts):
        strict = self.get_option('strict')

        for host in hosts:
            hostname = host.get('name') or host.get('hostname')
            if not hostname:
                continue

            self.inventory.add_host(hostname)

            for key, value in host.items():
                self.inventory.set_variable(hostname, key, value)

            # Supports the standard compose/groups/keyed_groups options
            # (the `constructed` doc fragment) just like the collection-provided
            # plugins used elsewhere in this directory.
            variables = self.inventory.get_host(hostname).get_vars()
            self._set_composite_vars(self.get_option('compose'), variables, hostname, strict=strict)
            self._add_host_to_composed_groups(self.get_option('groups'), variables, hostname, strict=strict)
            self._add_host_to_keyed_groups(self.get_option('keyed_groups'), variables, hostname, strict=strict)
