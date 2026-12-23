import os
import re

from leapp.libraries.stdlib import api

# NetworkManager merges drop-ins from these locations (see NetworkManager.conf(5)).
# Progressive upgrades from RHEL 7 often leave dhcp=dhclient only under /usr/lib,
# so remediations that mention only /etc/NetworkManager are incomplete (RHEL-85022).
NM_CONF_FILES = (
    '/etc/NetworkManager/NetworkManager.conf',
)
NM_CONF_DIRS = (
    '/etc/NetworkManager/conf.d',
    '/usr/lib/NetworkManager/conf.d',
    '/run/NetworkManager/conf.d',
)

_DHCP_DHCLIENT_RE = re.compile(
    r'^\s*dhcp\s*=\s*dhclient\s*(?:[#;].*)?$',
    re.IGNORECASE | re.MULTILINE,
)


def _file_sets_dhcp_dhclient(path):
    try:
        with open(path, 'r') as conf_file:
            content = conf_file.read()
    except (IOError, OSError) as err:
        api.current_logger().debug('Could not read {}: {}'.format(path, err))
        return False
    return bool(_DHCP_DHCLIENT_RE.search(content))


def find_dhclient_config_files():
    """
    Return paths that actively set dhcp=dhclient in NetworkManager configuration.

    Commented-out assignments are ignored. Results are sorted for stable reports.
    """
    found = []

    for path in NM_CONF_FILES:
        if os.path.isfile(path) and _file_sets_dhcp_dhclient(path):
            found.append(path)

    for conf_dir in NM_CONF_DIRS:
        if not os.path.isdir(conf_dir):
            continue
        try:
            names = os.listdir(conf_dir)
        except OSError as err:
            api.current_logger().debug('Could not list {}: {}'.format(conf_dir, err))
            continue
        for name in sorted(names):
            if not name.endswith('.conf'):
                continue
            path = os.path.join(conf_dir, name)
            if os.path.isfile(path) and _file_sets_dhcp_dhclient(path):
                found.append(path)

    return found
