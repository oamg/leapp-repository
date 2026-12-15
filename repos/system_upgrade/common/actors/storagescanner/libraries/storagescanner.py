import functools
import json
import os
import subprocess
from collections import defaultdict

import pyudev

from leapp import reporting
from leapp.libraries.stdlib import api, CalledProcessError, run
from leapp.models import (
    FstabEntry,
    LsblkEntry,
    LvdisplayEntry,
    MountEntry,
    PartitionEntry,
    PvsEntry,
    StorageInfo,
    SystemdMountEntry,
    VgsEntry
)


def aslist(f):
    """ Decorator used to convert generator to list """
    @functools.wraps(f)
    def inner(*args, **kwargs):
        return list(f(*args, **kwargs))
    return inner


def _is_file_readable(path):
    """ Verify if file exists and is readable """
    return os.path.isfile(path) and os.access(path, os.R_OK)


def _get_cmd_output(cmd, delim, expected_len):
    """ Verify if command exists and return output """
    if not any(os.access(os.path.join(path, cmd[0]), os.X_OK) for path in os.environ['PATH'].split(os.pathsep)):
        api.current_logger().warning("'%s': command not found", cmd[0])
        return

    try:
        # FIXME: Will keep call to subprocess until our stdlib supports "env" parameter
        # when there is any fd except 0,1,2 open, lvm closes the fd and prints a warning.
        # In our case /dev/urandom has other fd opened, probably for caching purposes.
        output = subprocess.check_output(cmd, env={'LVM_SUPPRESS_FD_WARNINGS': '1', 'PATH': os.environ['PATH']})

    except subprocess.CalledProcessError as e:
        api.current_logger().debug(
            "Command '%s' returned non-zero exit status: %s",
            " ".join(cmd),
            e.returncode
        )
        return

    if bytes is not str:
        output = output.decode('utf-8')

    for entry in output.split('\n'):
        entry = entry.strip()
        if not entry:
            continue

        data = entry.split(delim)
        data.extend([''] * (expected_len - len(data)))

        yield data


@aslist
def _get_partitions_info(partitions_path):
    """ Collect storage info from /proc/partitions file """
    if _is_file_readable(partitions_path):
        with open(partitions_path, 'r') as partitions:
            skipped_header = False
            for entry in partitions:
                if entry.startswith('#'):
                    continue

                if not skipped_header:
                    skipped_header = True
                    continue

                entry = entry.strip()
                if not entry:
                    continue

                major, minor, blocks, name = entry.split()
                yield PartitionEntry(
                    major=major,
                    minor=minor,
                    blocks=blocks,
                    name=name)


@aslist
def _get_fstab_info(fstab_path):
    """ Collect storage info from /etc/fstab file """
    if _is_file_readable(fstab_path):
        with open(fstab_path, 'r') as fstab:
            for line, entry in enumerate(fstab, 1):
                if entry.startswith('#'):
                    continue

                entry = entry.strip()
                if not entry:
                    continue

                entries = entry.split()

                if len(entries) == 4:
                    entries.append('0')

                if len(entries) == 5:
                    entries.append('0')

                if len(entries) != 6:
                    if any(value.startswith('#') for value in entries):
                        remediation = (
                            'Comments in the /etc/fstab file must be at the beginning of the line, your file has a'
                            ' comment at the end of the line at line {}, please edit and fix this, for further'
                            ' information read fstab man page (man 5 fstab).'.format(line)
                        )
                    else:
                        remediation = (
                            'The /etc/fstab file must have at least 4 values and at most 6 per line, your file on the'
                            ' line: {} have {} values, please edit and fix this, for further information read'
                            ' fstab man page (man 5 fstab). '.format(line, len(entries))
                        )
                    summary = (
                        'The fstab configuration file seems to be invalid. You need to fix it to be able to proceed'
                        ' with the upgrade process.'
                    )
                    reporting.create_report([
                        reporting.Title('Problems with parsing data in /etc/fstab'),
                        reporting.Summary(summary),
                        reporting.Severity(reporting.Severity.HIGH),
                        reporting.Groups([reporting.Groups.FILESYSTEM]),
                        reporting.Groups([reporting.Groups.INHIBITOR]),
                        reporting.Remediation(hint=remediation),
                        reporting.RelatedResource('file', '/etc/fstab')
                    ])

                    api.current_logger().error(summary)
                    break

                # NOTE: fstab entries are yielded in the same order as in the /etc/fstab
                fs_spec, fs_file, fs_vfstype, fs_mntops, fs_freq, fs_passno = entries
                yield FstabEntry(
                    fs_spec=fs_spec,
                    fs_file=fs_file,
                    fs_vfstype=fs_vfstype,
                    fs_mntops=fs_mntops,
                    fs_freq=fs_freq,
                    fs_passno=fs_passno)


@aslist
def _get_mount_info(path):
    """ Collect storage info """
    with open(path, 'r') as fp:
        for line in [l.strip() for l in fp.readlines()]:
            device, mount, tp, options, _, _ = line.split(' ')
            yield MountEntry(
                name=device,
                mount=mount,
                tp=tp,
                options=options
            )


def _normalize_lsblk_value(device, column):
    """
    Read the value of the given lsblk column, normalized to a string.

    Different versions of lsblk report the values with slight differences: columns without
    any value are printed as null and booleans are printed either as JSON booleans or as
    '0'/'1' strings. The value is therefore normalized, so that it is always returned as
    a string ('' when the column has no value, '1'/'0' for booleans).

    :param device: Block device as reported by lsblk (one item of the "blockdevices" list).
    :type device: Dict
    :param column: Name of the lsblk column to read (e.g. "mountpoint").
    :type column: str
    :returns: Normalized value of the column, or an empty string when the column has no value.
    :rtype: str
    """
    value = device.get(column)
    if value is None:
        # lsblk prints columns without any value (e.g. MOUNTPOINT of an unmounted device) as null
        return ''
    if isinstance(value, bool):
        # Depending on the version of the installed util-linux package, boolean columns (RM, RO)
        # are printed either as JSON booleans or as '0'/'1' strings
        return '1' if value else '0'
    return str(value)


def _get_lsblk_devices(cmd):
    """
    Run the given lsblk command and return the block devices it reports.

    :param cmd: lsblk command to run, including its arguments.
    :type cmd: List[str]
    :returns: Block devices reported under the "blockdevices" key, or None when the command
              failed or its output could not be parsed as JSON.
    :rtype: Optional[List[Dict]]
    """
    try:
        output = run(cmd)['stdout']
    except (OSError, CalledProcessError):
        api.current_logger().debug("Executing '%s' failed", ' '.join(cmd), exc_info=True)
        return None

    try:
        return json.loads(output)['blockdevices']
    except (ValueError, KeyError, TypeError):
        api.current_logger().error("Could not parse the JSON output of the '%s' command.", ' '.join(cmd))
        return None


def _iter_lsblk_devices(devices):
    """
    Iterate over the given lsblk devices and their children in the order lsblk reports them.

    :param devices: Block devices as reported by lsblk, or None.
    :type devices: Optional[List[Dict]]
    :returns: Devices and their children in the order lsblk reports them.
    :rtype: Iterator[Dict]
    """
    for device in devices or []:
        yield device
        # Without the --raw option, lsblk reports nested devices (e.g. partitions) under the 'children' key
        children = device.get('children')
        yield from _iter_lsblk_devices(children)


def _iter_lsblk_devices_with_parent_disk(devices, parent_disk=None):
    """
    Iterate over the given lsblk devices and their children along with the disk they are located on.

    The disk a device is located on is the closest ancestor of the device (or the device itself)
    whose type is 'disk', as encoded in the tree lsblk reports. Devices that are not located on
    any disk (e.g. standalone LVM volumes) are reported with None.

    :param devices: Block devices as reported by lsblk, or None.
    :type devices: Optional[List[Dict]]
    :param parent_disk: Path of the disk the parent device is located on, or None.
    :type parent_disk: Optional[str]
    :returns: Devices and their children in the order lsblk reports them, along with the path of
              the disk they are located on (or None).
    :rtype: Iterator[Tuple[Dict, Optional[str]]]
    """
    for device in devices or []:
        disk = (_normalize_lsblk_value(device, 'name')
                if _normalize_lsblk_value(device, 'type') == 'disk' else parent_disk)
        yield device, disk
        # Without the --raw option, lsblk reports nested devices (e.g. partitions) under the 'children' key
        children = device.get('children')
        yield from _iter_lsblk_devices_with_parent_disk(children, disk)


def _get_lsblk_info_for_devpath(dev_path):
    """
    Collect the lsblk info (name, kname, size) of the device accessible under the given path.

    :param dev_path: Path of the device to inspect (e.g. /dev/sda1).
    :type dev_path: str
    :returns: Info of the device as reported by lsblk, or None when it cannot be collected.
    :rtype: Optional[Dict]
    """
    lsblk_cmd = ['lsblk', '--json', '--output', 'NAME,KNAME,SIZE', dev_path]
    devices = _get_lsblk_devices(lsblk_cmd)
    return devices[0] if devices else None


def _get_disk_node_path(disk_path):
    """
    Get the path of the device node of the disk accessible under the given path.

    Device nodes are addressed by the kernel name (e.g. /dev/dm-1), which is more stable than
    the user friendly name lsblk reports (e.g. /dev/mapper/mpatha).

    :param disk_path: Path of the disk as reported by lsblk (e.g. /dev/sda).
    :type disk_path: str
    :returns: Path of the device node addressed by the kernel name, falling back to the given
              path when the kernel name cannot be determined.
    :rtype: str
    """
    dev_info = _get_lsblk_info_for_devpath(disk_path)
    kname = _normalize_lsblk_value(dev_info, 'kname') if dev_info else ''
    return '/dev/{}'.format(kname) if kname else disk_path


def _get_multipath_paths(devices):
    """
    Map block devices to the paths of disks that are reachable through multiple paths.

    When a disk is reachable through multiple paths (without multipath being set up), the same
    filesystem UUID is exposed by block devices located on several disks (e.g. /dev/sda1 and
    /dev/sdb1 share a UUID because /dev/sda and /dev/sdb are two paths to the same disk). Such
    disks have to be assembled into a multipath device during the upgrade boot, otherwise
    mounting the storage fails due to multiple block devices exposing the same UUID.

    :param devices: Block devices as reported by lsblk (the "blockdevices" list), or None.
    :type devices: Optional[List[Dict]]
    :returns: Mapping of device paths (e.g. /dev/sda1) to the sorted paths of all disks leading
              to the same physical disk as the device. Devices that are not located on a disk
              reachable through multiple paths are not present in the mapping.
    :rtype: Dict[str, List[str]]
    """
    disks_of_device = {}  # Maps a device (/dev/sda2) to its disk (/dev/sda)
    disks_exposing_uuid = defaultdict(set)  # Maps a filesystem UUID to the disks exposing it
    for device, disk in _iter_lsblk_devices_with_parent_disk(devices):
        dev_path = _normalize_lsblk_value(device, 'name')
        disks_of_device[dev_path] = disk

        uuid = _normalize_lsblk_value(device, 'uuid')
        if uuid and disk:
            disks_exposing_uuid[uuid].add(disk)

    # Disks exposing the same filesystem UUID are paths leading to the same physical disk:
    # maps a disk (/dev/sda) to all disks that are paths to the same physical disk (/dev/sda, /dev/sdb)
    paths_of_disk = defaultdict(set)
    for disks in disks_exposing_uuid.values():
        if len(disks) > 1:
            for disk in disks:
                paths_of_disk[disk].update(disks)

    if not paths_of_disk:
        return {}

    # Maps a disk as lsblk reports it (/dev/mapper/mpatha) to its device node (/dev/dm-1)
    node_paths = {disk: _get_disk_node_path(disk) for disk in paths_of_disk}

    # Maps a device (/dev/sda2) to the sorted paths to its physical disk
    multipath_paths = {}
    for dev_path, disk in disks_of_device.items():
        if disk in paths_of_disk:
            multipath_paths[dev_path] = sorted(node_paths[path] for path in paths_of_disk[disk])
    return multipath_paths


@aslist
def _get_lsblk_info():
    """ Collect storage info from lsblk command """
    cmd = ['lsblk', '-pb', '--json', '--output', 'NAME,MAJ:MIN,RM,SIZE,RO,TYPE,MOUNTPOINT,PKNAME,UUID']
    lsblk_devices = _get_lsblk_devices(cmd)
    multipath_paths = _get_multipath_paths(lsblk_devices)
    for device in _iter_lsblk_devices(lsblk_devices):
        dev_path = _normalize_lsblk_value(device, 'name')

        dev_info = _get_lsblk_info_for_devpath(dev_path)
        if not dev_info:
            return

        parent_path = _normalize_lsblk_value(device, 'pkname')
        parent_name = ""
        if parent_path:
            parent_info = _get_lsblk_info_for_devpath(parent_path)
            if parent_info:
                parent_name = _normalize_lsblk_value(parent_info, 'name')

        yield LsblkEntry(
            name=_normalize_lsblk_value(dev_info, 'name'),
            kname=_normalize_lsblk_value(dev_info, 'kname'),
            maj_min=_normalize_lsblk_value(device, 'maj:min'),
            rm=_normalize_lsblk_value(device, 'rm'),
            size=_normalize_lsblk_value(dev_info, 'size'),
            bsize=int(_normalize_lsblk_value(device, 'size')),
            ro=_normalize_lsblk_value(device, 'ro'),
            tp=_normalize_lsblk_value(device, 'type'),
            mountpoint=_normalize_lsblk_value(device, 'mountpoint'),
            parent_name=parent_name,
            parent_path=parent_path,
            uuid=_normalize_lsblk_value(device, 'uuid'),
            multipath_paths=multipath_paths.get(dev_path, []))


@aslist
def _get_pvs_info():
    """ Collect storage info from pvs command """
    for entry in _get_cmd_output(['pvs', '--noheadings', '--separator', r'|'], '|', 6):
        pv, vg, fmt, attr, psize, pfree = entry
        yield PvsEntry(
            pv=pv,
            vg=vg,
            fmt=fmt,
            attr=attr,
            psize=psize,
            pfree=pfree)


@aslist
def _get_vgs_info():
    """ Collect storage info from vgs command """
    for entry in _get_cmd_output(['vgs', '--noheadings', '--separator', r'|'], '|', 7):
        vg, pv, lv, sn, attr, vsize, vfree = entry
        yield VgsEntry(
            vg=vg,
            pv=pv,
            lv=lv,
            sn=sn,
            attr=attr,
            vsize=vsize,
            vfree=vfree)


@aslist
def _get_lvdisplay_info():
    """ Collect storage info from lvdisplay command """
    for entry in _get_cmd_output(['lvdisplay', '-C', '--noheadings', '--separator', r'|'], '|', 12):
        lv, vg, attr, lsize, pool, origin, data, meta, move, log, cpy_sync, convert = entry
        yield LvdisplayEntry(
            lv=lv,
            vg=vg,
            attr=attr,
            lsize=lsize,
            pool=pool,
            origin=origin,
            data=data,
            meta=meta,
            move=move,
            log=log,
            cpy_sync=cpy_sync,
            convert=convert)


@aslist
def _get_systemd_mount_info():
    """
    Collect the same storage info as provided by the systemd-mount command.

    The actual implementation no longer relies on calling the systemd-mount, but rather collects the same information
    from udev directly using pyudev. The systemd-mount output parsing has proved not to be unreliable due to
    its tabular format.
    """
    ctx = pyudev.Context()
    # Filter the devices in the same way `systemd-mount --list` does
    for device in ctx.list_devices(subsystem='block', ID_FS_USAGE='filesystem'):
        # Use 'n/a' to provide the same value for unknown output fields same way the systemd-mount does
        yield SystemdMountEntry(
            node=device.device_node,
            path=device.get('ID_PATH', default='n/a'),
            model=device.get('ID_MODEL', default='n/a'),
            wwn=device.get('ID_WWN', default='n/a'),
            fs_type=device.get('ID_FS_TYPE', default='n/a'),
            label=device.get('ID_FS_LABEL', default='n/a'),
            uuid=device.get('ID_FS_UUID', default='n/a')
        )


def get_storage_info():
    """ Collect multiple info about storage and return it """
    return StorageInfo(
        partitions=_get_partitions_info('/proc/partitions'),
        fstab=_get_fstab_info('/etc/fstab'),
        mount=_get_mount_info('/proc/mounts'),
        lsblk=_get_lsblk_info(),
        pvs=_get_pvs_info(),
        vgs=_get_vgs_info(),
        lvdisplay=_get_lvdisplay_info(),
        systemdmount=_get_systemd_mount_info())
