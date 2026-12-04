import os
import re

from leapp.libraries.common.mdraid import MDADM_CONFIG_PATHS
from leapp.libraries.common.rpms import has_package
from leapp.libraries.stdlib import api, CalledProcessError, run
from leapp.models import DistributionSignedRPM, MDArray, MDConfigBitmapFile, RAIDInfo

MDADM_SCAN_CMD = ['mdadm', '--detail', '--scan', '--verbose']
UUID_PATTERN = re.compile(r'UUID=([0-9a-fA-F:]+)')
BITMAP_PATTERN = re.compile(r'\bbitmap=(\S+)', re.IGNORECASE)
# Values of bitmap= which denote a bitmap type rather than a bitmap file path
BITMAP_KEYWORDS = ('internal', 'none', 'clustered')


def _bitmap_file(value):
    if not value or value.lower() in BITMAP_KEYWORDS:
        return None
    return value


def _scan_md_arrays():
    try:
        result = run(MDADM_SCAN_CMD)
    except CalledProcessError as err:
        api.current_logger().warning('Failed to scan mdadm arrays: %s', err)
        return []

    md_arrays = []
    for device, uuid, bitmap_file in _parse_arrays(result['stdout'].splitlines()):
        if uuid:
            md_arrays.append(MDArray(uuid=uuid, device=device, bitmap_file=bitmap_file))
    return md_arrays


def _mdadm_config_files():
    """
    Yield paths of existing mdadm configuration files.

    Directories are expanded to the ``*.conf`` files they contain, in lexical
    order, as described in mdadm.conf(5).
    """
    for path in MDADM_CONFIG_PATHS:
        if os.path.isfile(path):
            yield path
        elif os.path.isdir(path):
            try:
                names = sorted(os.listdir(path))
            except OSError as err:
                api.current_logger().warning('Failed to list mdadm configuration directory %s: %s', path, err)
                continue
            for name in names:
                file_path = os.path.join(path, name)
                if name.endswith('.conf') and os.path.isfile(file_path):
                    yield file_path


def _read_config_lines(path):
    try:
        with open(path) as config_file:
            return config_file.read().splitlines()
    except (IOError, OSError) as err:
        api.current_logger().warning('Failed to read mdadm configuration %s: %s', path, err)
        return []


def _config_entries(lines):
    """
    Yield mdadm configuration entries as lists of words.

    Comments are dropped and lines starting with whitespace are joined
    to the previous entry, as described in mdadm.conf(5).
    """
    entry = []
    for line in lines:
        words = []
        for word in line.split():
            if word.startswith('#'):
                break
            words.append(word)
        if line[:1].isspace():
            entry.extend(words)
            continue
        if entry:
            yield entry
        entry = words
    if entry:
        yield entry


def _parse_arrays(lines):
    """
    Yield ``(device, uuid, bitmap_file)`` for each ARRAY entry in mdadm configuration format.

    Both mdadm.conf and the output of ``mdadm --detail --scan`` use this format.
    Any value is None if the entry does not specify it.
    """
    for entry in _config_entries(lines):
        if entry[0].upper() != 'ARRAY':
            continue
        line = ' '.join(entry)
        uuid_match = UUID_PATTERN.search(line)
        bitmap_match = BITMAP_PATTERN.search(line)
        yield (
            entry[1] if len(entry) > 1 and '=' not in entry[1] else None,
            uuid_match.group(1) if uuid_match else None,
            _bitmap_file(bitmap_match.group(1)) if bitmap_match else None,
        )


def _scan_config_bitmap_files():
    bitmap_files = []
    for path in _mdadm_config_files():
        for _, _, bitmap_file in _parse_arrays(_read_config_lines(path)):
            if bitmap_file:
                bitmap_files.append(MDConfigBitmapFile(config_file=path, bitmap_file=bitmap_file))
    return bitmap_files


def process():
    if not has_package(DistributionSignedRPM, 'mdadm'):
        api.current_logger().debug('The mdadm package is not installed. Skipping.')
        return

    md_arrays = _scan_md_arrays()
    config_bitmap_files = _scan_config_bitmap_files()
    if not md_arrays and not config_bitmap_files:
        api.current_logger().debug('No active mdadm software RAID arrays or bitmap files in mdadm config found.')
        return

    if md_arrays:
        api.current_logger().info('Detected active mdadm software RAID arrays.')
    api.produce(RAIDInfo(md_arrays=md_arrays, config_bitmap_files=config_bitmap_files))
