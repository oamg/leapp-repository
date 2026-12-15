import functools
import os

import pytest
import pyudev

from leapp import reporting
from leapp.libraries.actor import storagescanner
from leapp.libraries.common.testutils import create_report_mocked, logger_mocked
from leapp.libraries.stdlib import api
from leapp.models import (
    FstabEntry,
    LsblkEntry,
    LvdisplayEntry,
    MountEntry,
    PartitionEntry,
    PvsEntry,
    SystemdMountEntry,
    VgsEntry
)
from leapp.utils.report import is_inhibitor

CUR_DIR = os.path.dirname(os.path.abspath(__file__))


def test_get_partitions_info(monkeypatch):
    def is_file_readable_mocked(path):
        return False

    expected = [
        PartitionEntry(major='252', minor='0', blocks='41943040', name='vda'),
        PartitionEntry(major='252', minor='1', blocks='1048576', name='vda1'),
        PartitionEntry(major='252', minor='2', blocks='40893440', name='vda2'),
        PartitionEntry(major='253', minor='0', blocks='39837696', name='dm-0'),
        PartitionEntry(major='253', minor='1', blocks='1048576', name='dm-1')]
    assert expected == storagescanner._get_partitions_info(os.path.join(CUR_DIR, 'files/partitions'))

    monkeypatch.setattr(storagescanner, '_is_file_readable', is_file_readable_mocked)
    assert [] == storagescanner._get_partitions_info('unreadable_file')


def test_get_fstab_info(monkeypatch):
    expected = [
        FstabEntry(
            fs_spec='/dev/mapper/rhel_ibm--p8--kvm--03--guest--02-root',
            fs_file='/',
            fs_vfstype='xfs',
            fs_mntops='defaults',
            fs_freq='0',
            fs_passno='0'),
        FstabEntry(
            fs_spec='UUID=0a5215ef-1fb4-4b1b-8860-be4baa9e624c',
            fs_file='/boot',
            fs_vfstype='xfs',
            fs_mntops='defaults',
            fs_freq='0',
            fs_passno='1'),
        FstabEntry(
            fs_spec='UUID=acf9f525-3691-429f-96d7-3f8530227062',
            fs_file='/var',
            fs_vfstype='xfs',
            fs_mntops='defaults',
            fs_freq='0',
            fs_passno='0'),
        FstabEntry(
            fs_spec='UUID=d74186c9-21d5-4549-ae26-91ca9ed36f56',
            fs_file='/tmp',
            fs_vfstype='ext4',
            fs_mntops='defaults,nodev,nosuid,noexec',
            fs_freq='1',
            fs_passno='0'),
        FstabEntry(
            fs_spec='/dev/mapper/rhel_ibm--p8--kvm--03--guest--02-swap',
            fs_file='swap',
            fs_vfstype='swap',
            fs_mntops='defaults',
            fs_freq='0',
            fs_passno='0')]
    assert expected == storagescanner._get_fstab_info(os.path.join(CUR_DIR, 'files/fstab'))
    monkeypatch.setattr(storagescanner, '_is_file_readable', lambda dummy: False)
    assert [] == storagescanner._get_fstab_info('unreadable_file')


def test_invalid_fstab_info(monkeypatch):
    monkeypatch.setattr(reporting, "create_report", create_report_mocked())
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    storagescanner._get_fstab_info(os.path.join(CUR_DIR, 'files/invalid_fstab'))
    assert reporting.create_report.called == 1
    assert reporting.create_report.report_fields['severity'] == 'high'
    assert 'Problems with parsing data in /etc/fstab' in reporting.create_report.report_fields['title']
    assert is_inhibitor(reporting.create_report.report_fields)
    assert any("The fstab configuration file seems to be invalid" in msg for msg in api.current_logger.errmsg)


def test_get_mount_info(monkeypatch):
    expected = [
        MountEntry(
            name='sysfs', mount='/sys', tp='sysfs',
            options='rw,seclabel,nosuid,nodev,noexec,relatime'
        ),
        MountEntry(
            name='proc', mount='/proc', tp='proc',
            options='rw,nosuid,nodev,noexec,relatime'
        ),
        MountEntry(
            name='devtmpfs', mount='/dev', tp='devtmpfs',
            options='rw,seclabel,nosuid,size=16131092k,nr_inodes=4032773,mode=755'
        ),
        MountEntry(
            name='securityfs', mount='/sys/kernel/security', tp='securityfs',
            options='rw,nosuid,nodev,noexec,relatime'
        ),
        MountEntry(
            name='tmpfs', mount='/dev/shm', tp='tmpfs',
            options='rw,seclabel,nosuid,nodev'
        ),
        MountEntry(
            name='devpts', mount='/dev/pts', tp='devpts',
            options='rw,seclabel,nosuid,noexec,relatime,gid=5,mode=620,ptmxmode=000'
        ),
        MountEntry(
            name='tmpfs', mount='/run', tp='tmpfs',
            options='rw,seclabel,nosuid,nodev,mode=755'
        ),
        MountEntry(
            name='tmpfs', mount='/sys/fs/cgroup', tp='tmpfs',
            options='ro,seclabel,nosuid,nodev,noexec,mode=755'
        ),
        MountEntry(
            name='cgroup2', mount='/sys/fs/cgroup/unified', tp='cgroup2',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,nsdelegate'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/systemd', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,xattr,name=systemd'
        ),
        MountEntry(
            name='pstore', mount='/sys/fs/pstore', tp='pstore',
            options='rw,seclabel,nosuid,nodev,noexec,relatime'
        ),
        MountEntry(
            name='bpf', mount='/sys/fs/bpf', tp='bpf',
            options='rw,nosuid,nodev,noexec,relatime,mode=700'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/cpuset', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,cpuset'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/net_cls,net_prio', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,net_cls,net_prio'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/hugetlb', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,hugetlb'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/pids', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,pids'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/freezer', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,freezer'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/blkio', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,blkio'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/devices', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,devices'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/cpu,cpuacct', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,cpu,cpuacct'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/memory', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,memory'
        ),
        MountEntry(
            name='cgroup', mount='/sys/fs/cgroup/perf_event', tp='cgroup',
            options='rw,seclabel,nosuid,nodev,noexec,relatime,perf_event'
        ),
        MountEntry(
            name='configfs', mount='/sys/kernel/config', tp='configfs',
            options='rw,relatime'
        ),
        MountEntry(
            name='/dev/mapper/fedora-root', mount='/', tp='ext4',
            options='rw,seclabel,relatime'
        ),
        MountEntry(
            name='selinuxfs', mount='/sys/fs/selinux', tp='selinuxfs',
            options='rw,relatime'
        ),
        MountEntry(
            name='debugfs', mount='/sys/kernel/debug', tp='debugfs',
            options='rw,seclabel,relatime'
        ),
        MountEntry(
            name='hugetlbfs', mount='/dev/hugepages', tp='hugetlbfs',
            options='rw,seclabel,relatime,pagesize=2M'
        ),
        MountEntry(
            name='systemd-1', mount='/proc/sys/fs/binfmt_misc', tp='autofs',
            options='rw,relatime,fd=38,pgrp=1,timeout=0,minproto=5,maxproto=5,direct,pipe_ino=14019'
        ),
        MountEntry(
            name='mqueue', mount='/dev/mqueue', tp='mqueue',
            options='rw,seclabel,relatime'
        ),
        MountEntry(
            name='fusectl', mount='/sys/fs/fuse/connections', tp='fusectl',
            options='rw,relatime'
        ),
        MountEntry(
            name='tmpfs', mount='/tmp', tp='tmpfs',
            options='rw,seclabel,nosuid,nodev'
        ),
        MountEntry(
            name='/dev/nvme0n1p1', mount='/boot', tp='ext4',
            options='rw,seclabel,relatime'
        ),
        MountEntry(
            name='/dev/mapper/fedora-home', mount='/home', tp='ext4',
            options='rw,seclabel,relatime'
        ),
        MountEntry(
            name='sunrpc', mount='/var/lib/nfs/rpc_pipefs', tp='rpc_pipefs',
            options='rw,relatime'
        ),
        MountEntry(
            name='tmpfs', mount='/run/user/1000', tp='tmpfs',
            options='rw,seclabel,nosuid,nodev,relatime,size=3229704k,mode=700,uid=1000,gid=1000'
        ),
        MountEntry(
            name='tmpfs', mount='/run/user/42', tp='tmpfs',
            options='rw,seclabel,nosuid,nodev,relatime,size=3229704k,mode=700,uid=42,gid=42'
        ),
        MountEntry(
            name='gvfsd-fuse', mount='/run/user/1000/gvfs',
            tp='fuse.gvfsd-fuse', options='rw,nosuid,nodev,relatime,user_id=1000,group_id=1000'
        ),
        MountEntry(
            name='/dev/loop2p1', mount='/mnt/foo\\040bar', tp='iso9660',
            options='ro,nosuid,nodev,relatime,nojoliet,check=s,map=n,blocksize=2048'
        )
    ]

    assert expected == storagescanner._get_mount_info(os.path.join(CUR_DIR, 'files/mounts'))


def test_get_lsblk_info(monkeypatch):
    bytes_per_gb = 1 << 30

    def get_lsblk_devices_mocked(cmd):
        if cmd == ['lsblk', '-pb', '--json', '--output', 'NAME,MAJ:MIN,RM,SIZE,RO,TYPE,MOUNTPOINT,PKNAME,UUID']:
            # The output corresponds to the lsblk command above: device sizes are printed in bytes and
            # device names are printed as full device paths. Without the --raw option, lsblk reports
            # nested devices (e.g. partitions) under the 'children' key of their parent device.
            return [
                {
                    'name': '/dev/vda',
                    'maj:min': '252:0',
                    'rm': False,
                    'size': 40 * bytes_per_gb,
                    'ro': False,
                    'type': 'disk',
                    'mountpoint': None,
                    'pkname': None,
                    'uuid': None,
                    'children': [
                        {
                            'name': '/dev/vda1',
                            'maj:min': '252:1',
                            'rm': False,
                            'size': 1 * bytes_per_gb,
                            'ro': False,
                            'type': 'part',
                            'mountpoint': '/boot',
                            'pkname': '/dev/vda',
                            'uuid': 'uuid-vda1'
                        },
                        {
                            'name': '/dev/vda2',
                            'maj:min': '252:2',
                            'rm': False,
                            'size': 39 * bytes_per_gb,
                            'ro': False,
                            'type': 'part',
                            'mountpoint': None,
                            'pkname': '/dev/vda',
                            'uuid': 'uuid-vda2'
                        }
                    ]
                },
                {
                    'name': '/dev/mapper/rhel_ibm--p8--kvm--03--guest--02-root',
                    'maj:min': '253:0',
                    'rm': False,
                    'size': 38 * bytes_per_gb,
                    'ro': False,
                    'type': 'lvm',
                    'mountpoint': '/',
                    'pkname': None,
                    'uuid': 'uuid-root'
                },
                {
                    'name': '/dev/mapper/rhel_ibm--p8--kvm--03--guest--02-swap',
                    'maj:min': '253:1',
                    'rm': False,
                    'size': 1 * bytes_per_gb,
                    'ro': False,
                    'type': 'lvm',
                    'mountpoint': '[SWAP]',
                    'pkname': None,
                    'uuid': 'uuid-swap'
                },
                {
                    'name': '/dev/mapper/luks-01b60fff-a2a8-4c03-893f-056bfc3f06f6',
                    'maj:min': '254:0',
                    'rm': False,
                    'size': 38 * bytes_per_gb,
                    'ro': False,
                    'type': 'crypt',
                    'mountpoint': None,
                    'pkname': '/dev/nvme0n1p1',
                    'uuid': 'uuid-luks'
                },
                {
                    'name': '/dev/nvme0n1p1',
                    'maj:min': '259:1',
                    'rm': False,
                    'size': 39 * bytes_per_gb,
                    'ro': False,
                    'type': 'part',
                    'mountpoint': None,
                    'pkname': '/dev/nvme0n1',
                    'uuid': None
                },
                {
                    'name': '/dev/sdb',
                    'maj:min': '8:16',
                    'rm': False,
                    'size': 20 * bytes_per_gb,
                    'ro': False,
                    'type': 'disk',
                    'mountpoint': None,
                    'pkname': None,
                    'uuid': None,
                    'children': [
                        {
                            'name': '/dev/sdb1',
                            'maj:min': '8:17',
                            'rm': False,
                            'size': 10 * bytes_per_gb,
                            'ro': False,
                            'type': 'part',
                            # mount points can contain whitespaces, which the JSON output keeps intact
                            'mountpoint': '/mnt/directory with whitespaces',
                            'pkname': '/dev/sdb',
                            'uuid': 'uuid-sdb1'
                        }
                    ]
                },
                # /dev/sdb and /dev/sdc are two paths to the same physical disk: the filesystem
                # on their first partitions exposes the same UUID on both paths
                {
                    'name': '/dev/sdc',
                    'maj:min': '8:32',
                    'rm': False,
                    'size': 20 * bytes_per_gb,
                    'ro': False,
                    'type': 'disk',
                    'mountpoint': None,
                    'pkname': None,
                    'uuid': None,
                    'children': [
                        {
                            'name': '/dev/sdc1',
                            'maj:min': '8:33',
                            'rm': False,
                            'size': 10 * bytes_per_gb,
                            'ro': False,
                            'type': 'part',
                            'mountpoint': None,
                            'pkname': '/dev/sdc',
                            'uuid': 'uuid-sdb1'
                        }
                    ]
                }
            ]
        if cmd[:4] == ['lsblk', '--json', '--output', 'NAME,KNAME,SIZE']:
            # We cannot have the output in a single mapping, since the command is called per device.
            # Therefore, we have to map each device path to its output.
            devices_per_dev_path = {
                '/dev/vda': {'name': 'vda', 'kname': 'vda', 'size': '40G'},
                '/dev/vda1': {'name': 'vda1', 'kname': 'vda1', 'size': '1G'},
                '/dev/vda2': {'name': 'vda2', 'kname': 'vda2', 'size': '39G'},
                '/dev/mapper/rhel_ibm--p8--kvm--03--guest--02-root':
                    {'name': 'rhel_ibm--p8--kvm--03--guest--02-root', 'kname': 'kname1', 'size': '38G'},
                '/dev/mapper/rhel_ibm--p8--kvm--03--guest--02-swap':
                    {'name': 'rhel_ibm--p8--kvm--03--guest--02-swap', 'kname': 'kname2', 'size': '1G'},
                '/dev/mapper/luks-01b60fff-a2a8-4c03-893f-056bfc3f06f6':
                    {'name': 'luks-01b60fff-a2a8-4c03-893f-056bfc3f06f6', 'kname': 'dm-0', 'size': '38G'},
                '/dev/nvme0n1p1': {'name': 'nvme0n1p1', 'kname': 'nvme0n1p1', 'size': '39G'},
                '/dev/nvme0n1': {'name': 'nvme0n1', 'kname': 'nvme0n1', 'size': '40G'},
                '/dev/sdb': {'name': 'sdb', 'kname': 'sdb', 'size': '20G'},
                '/dev/sdb1': {'name': 'sdb1', 'kname': 'sdb1', 'size': '10G'},
                '/dev/sdc': {'name': 'sdc', 'kname': 'sdc', 'size': '20G'},
                '/dev/sdc1': {'name': 'sdc1', 'kname': 'sdc1', 'size': '10G'},
            }
            dev_path = cmd[4]
            if dev_path not in devices_per_dev_path:
                raise ValueError('Attempting to call lsblk on an unexpected device: {}'.format(dev_path))
            return [devices_per_dev_path[dev_path]]

        raise ValueError('Attempting to call unexpected command: {}'.format(cmd))

    monkeypatch.setattr(storagescanner, '_get_lsblk_devices', get_lsblk_devices_mocked)
    expected = [
        LsblkEntry(
            name='vda',
            kname='vda',
            maj_min='252:0',
            rm='0',
            size='40G',
            bsize=40 * bytes_per_gb,
            ro='0',
            tp='disk',
            mountpoint='',
            parent_name='',
            parent_path='',
            uuid=''),
        LsblkEntry(
            name='vda1',
            kname='vda1',
            maj_min='252:1',
            rm='0',
            size='1G',
            bsize=1 * bytes_per_gb,
            ro='0',
            tp='part',
            mountpoint='/boot',
            parent_name='vda',
            parent_path='/dev/vda',
            uuid='uuid-vda1'),
        LsblkEntry(
            name='vda2',
            kname='vda2',
            maj_min='252:2',
            rm='0',
            size='39G',
            bsize=39 * bytes_per_gb,
            ro='0',
            tp='part',
            mountpoint='',
            parent_name='vda',
            parent_path='/dev/vda',
            uuid='uuid-vda2'),
        LsblkEntry(
            name='rhel_ibm--p8--kvm--03--guest--02-root',
            kname='kname1',
            maj_min='253:0',
            rm='0',
            size='38G',
            bsize=38 * bytes_per_gb,
            ro='0',
            tp='lvm',
            mountpoint='/',
            parent_name='',
            parent_path='',
            uuid='uuid-root'),
        LsblkEntry(
            name='rhel_ibm--p8--kvm--03--guest--02-swap',
            kname='kname2',
            maj_min='253:1',
            rm='0',
            size='1G',
            bsize=1 * bytes_per_gb,
            ro='0',
            tp='lvm',
            mountpoint='[SWAP]',
            parent_name='',
            parent_path='',
            uuid='uuid-swap'),
        LsblkEntry(
            name='luks-01b60fff-a2a8-4c03-893f-056bfc3f06f6',
            kname='dm-0',
            maj_min='254:0',
            rm='0',
            size='38G',
            bsize=38 * bytes_per_gb,
            ro='0',
            tp='crypt',
            mountpoint='',
            parent_name='nvme0n1p1',
            parent_path='/dev/nvme0n1p1',
            uuid='uuid-luks'),
        LsblkEntry(
            name='nvme0n1p1',
            kname='nvme0n1p1',
            maj_min='259:1',
            rm='0',
            size='39G',
            bsize=39 * bytes_per_gb,
            ro='0',
            tp='part',
            mountpoint='',
            parent_name='nvme0n1',
            parent_path='/dev/nvme0n1',
            uuid=''),
        LsblkEntry(
            name='sdb',
            kname='sdb',
            maj_min='8:16',
            rm='0',
            size='20G',
            bsize=20 * bytes_per_gb,
            ro='0',
            tp='disk',
            mountpoint='',
            parent_name='',
            parent_path='',
            uuid='',
            multipath_paths=['/dev/sdb', '/dev/sdc']),
        LsblkEntry(
            name='sdb1',
            kname='sdb1',
            maj_min='8:17',
            rm='0',
            size='10G',
            bsize=10 * bytes_per_gb,
            ro='0',
            tp='part',
            mountpoint='/mnt/directory with whitespaces',
            parent_name='sdb',
            parent_path='/dev/sdb',
            uuid='uuid-sdb1',
            multipath_paths=['/dev/sdb', '/dev/sdc']),
        LsblkEntry(
            name='sdc',
            kname='sdc',
            maj_min='8:32',
            rm='0',
            size='20G',
            bsize=20 * bytes_per_gb,
            ro='0',
            tp='disk',
            mountpoint='',
            parent_name='',
            parent_path='',
            uuid='',
            multipath_paths=['/dev/sdb', '/dev/sdc']),
        LsblkEntry(
            name='sdc1',
            kname='sdc1',
            maj_min='8:33',
            rm='0',
            size='10G',
            bsize=10 * bytes_per_gb,
            ro='0',
            tp='part',
            mountpoint='',
            parent_name='sdc',
            parent_path='/dev/sdc',
            uuid='uuid-sdb1',
            multipath_paths=['/dev/sdb', '/dev/sdc']),
        ]

    actual = storagescanner._get_lsblk_info()
    assert expected == actual


def test_get_lsblk_info_with_string_json_values(monkeypatch):
    """ Test that lsblk output is parsed correctly also when printed by older util-linux versions.

    Older versions of the util-linux package (e.g. the one available on RHEL 8) print all lsblk
    values as JSON strings instead of using JSON booleans and numbers.
    """
    def get_lsblk_devices_mocked(cmd):
        if cmd == ['lsblk', '-pb', '--json', '--output', 'NAME,MAJ:MIN,RM,SIZE,RO,TYPE,MOUNTPOINT,PKNAME,UUID']:
            return [
                {
                    'name': '/dev/vda',
                    'maj:min': '252:0',
                    'rm': '0',
                    'size': '107374182400',
                    'ro': '0',
                    'type': 'disk',
                    'mountpoint': None,
                    'pkname': None,
                    'uuid': None,
                    'children': [
                        {
                            'name': '/dev/vda1',
                            'maj:min': '252:1',
                            'rm': '0',
                            'size': '1073741824',
                            'ro': '0',
                            'type': 'part',
                            'mountpoint': '/boot',
                            'pkname': '/dev/vda',
                            'uuid': 'uuid-vda1'
                        }
                    ]
                }
            ]
        if cmd[:4] == ['lsblk', '--json', '--output', 'NAME,KNAME,SIZE']:
            return [
                {
                    '/dev/vda': {'name': 'vda', 'kname': 'vda', 'size': '100G'},
                    '/dev/vda1': {'name': 'vda1', 'kname': 'vda1', 'size': '1G'},
                }[cmd[4]]
            ]

        raise ValueError('Attempting to call unexpected command: {}'.format(cmd))
    monkeypatch.setattr(storagescanner, '_get_lsblk_devices', get_lsblk_devices_mocked)
    expected = [
        LsblkEntry(
            name='vda',
            kname='vda',
            maj_min='252:0',
            rm='0',
            size='100G',
            bsize=107374182400,
            ro='0',
            tp='disk',
            mountpoint='',
            parent_name='',
            parent_path='',
            uuid=''),
        LsblkEntry(
            name='vda1',
            kname='vda1',
            maj_min='252:1',
            rm='0',
            size='1G',
            bsize=1073741824,
            ro='0',
            tp='part',
            mountpoint='/boot',
            parent_name='vda',
            parent_path='/dev/vda',
            uuid='uuid-vda1'),
        ]

    actual = storagescanner._get_lsblk_info()
    assert expected == actual


def _lsblk_device(name, tp, uuid='', children=None):
    """ Create a minimal block device as reported by lsblk in its JSON output. """
    device = {'name': name, 'type': tp, 'uuid': uuid or None}
    if children is not None:
        device['children'] = children
    return device


def _mock_kname_lookups(monkeypatch, knames=None):
    """ Mock the per-device lsblk calls resolving the kernel names of the given devices. """
    knames = knames or {}

    def get_lsblk_devices_mocked(cmd):
        if cmd[:4] != ['lsblk', '--json', '--output', 'NAME,KNAME,SIZE']:
            raise ValueError('Attempting to call unexpected command: {}'.format(cmd))
        kname = knames.get(cmd[4], os.path.basename(cmd[4]))
        return [{'name': kname, 'kname': kname, 'size': '42G'}]

    monkeypatch.setattr(storagescanner, '_get_lsblk_devices', get_lsblk_devices_mocked)


_KNAMES_OF_DM_DEVICES = {
    '/dev/mapper/mpatha': 'dm-1',
    '/dev/mapper/mpathb': 'dm-2',
}


@pytest.mark.parametrize('devices,expected_multipath_paths', [
    # No block devices at all
    ([], {}),
    # Single disk with unique partition UUIDs -> nothing to do
    (
        [
            _lsblk_device('/dev/sda', 'disk', children=[
                _lsblk_device('/dev/sda1', 'part', uuid='uuid-1'),
                _lsblk_device('/dev/sda2', 'part', uuid='uuid-2'),
            ]),
        ],
        {},
    ),
    # Two paths to the same disk: sda1 and sdb1 share a UUID -> every device located on
    # one of the paths reports the paths of both disks
    (
        [
            _lsblk_device('/dev/sda', 'disk', children=[
                _lsblk_device('/dev/sda1', 'part', uuid='shared-uuid'),
            ]),
            _lsblk_device('/dev/sdb', 'disk', children=[
                _lsblk_device('/dev/sdb1', 'part', uuid='shared-uuid'),
            ]),
        ],
        {
            '/dev/sda': ['/dev/sda', '/dev/sdb'],
            '/dev/sda1': ['/dev/sda', '/dev/sdb'],
            '/dev/sdb': ['/dev/sda', '/dev/sdb'],
            '/dev/sdb1': ['/dev/sda', '/dev/sdb'],
        },
    ),
    # Empty UUIDs must never be treated as duplicates
    (
        [
            _lsblk_device('/dev/sda', 'disk', children=[
                _lsblk_device('/dev/sda1', 'part', uuid=''),
            ]),
            _lsblk_device('/dev/sdb', 'disk', children=[
                _lsblk_device('/dev/sdb1', 'part', uuid=''),
            ]),
        ],
        {},
    ),
    # Whole-disk filesystem shared across two paths
    (
        [
            _lsblk_device('/dev/sda', 'disk', uuid='shared-uuid'),
            _lsblk_device('/dev/sdb', 'disk', uuid='shared-uuid'),
        ],
        {
            '/dev/sda': ['/dev/sda', '/dev/sdb'],
            '/dev/sdb': ['/dev/sda', '/dev/sdb'],
        },
    ),
    # Device mapper disks: the device nodes are addressed by the kernel name (kname), which
    # is the stable device node, and not by the user friendly name
    (
        [
            _lsblk_device('/dev/mapper/mpatha', 'disk', uuid='shared-uuid'),
            _lsblk_device('/dev/mapper/mpathb', 'disk', uuid='shared-uuid'),
        ],
        {
            '/dev/mapper/mpatha': ['/dev/dm-1', '/dev/dm-2'],
            '/dev/mapper/mpathb': ['/dev/dm-1', '/dev/dm-2'],
        },
    ),
    # Three paths to the same disk
    (
        [
            _lsblk_device('/dev/sda', 'disk', children=[
                _lsblk_device('/dev/sda1', 'part', uuid='shared-uuid'),
            ]),
            _lsblk_device('/dev/sdb', 'disk', children=[
                _lsblk_device('/dev/sdb1', 'part', uuid='shared-uuid'),
            ]),
            _lsblk_device('/dev/sdc', 'disk', children=[
                _lsblk_device('/dev/sdc1', 'part', uuid='shared-uuid'),
            ]),
        ],
        {
            '/dev/sda': ['/dev/sda', '/dev/sdb', '/dev/sdc'],
            '/dev/sda1': ['/dev/sda', '/dev/sdb', '/dev/sdc'],
            '/dev/sdb': ['/dev/sda', '/dev/sdb', '/dev/sdc'],
            '/dev/sdb1': ['/dev/sda', '/dev/sdb', '/dev/sdc'],
            '/dev/sdc': ['/dev/sda', '/dev/sdb', '/dev/sdc'],
            '/dev/sdc1': ['/dev/sda', '/dev/sdb', '/dev/sdc'],
        },
    ),
    # A device that is not located on any disk (e.g. a standalone LVM volume) cannot be
    # attributed to a disk, so the UUID it shares with a device on another disk does not
    # make that disk reachable through multiple paths
    (
        [
            _lsblk_device('/dev/mapper/vg-lv', 'lvm', uuid='shared-uuid'),
            _lsblk_device('/dev/sdb', 'disk', children=[
                _lsblk_device('/dev/sdb1', 'part', uuid='shared-uuid'),
            ]),
        ],
        {},
    ),
    # Already assembled multipath: the paths (sda, sdb) are nested under the multipath
    # device, which is not a disk itself. The devices on the paths share the UUID with the
    # multipath partition, but only the paths are reported.
    (
        [
            _lsblk_device('/dev/mapper/mpatha', 'multipath', children=[
                _lsblk_device('/dev/mapper/mpatha1', 'part', uuid='shared-uuid'),
                _lsblk_device('/dev/sda', 'disk', children=[
                    _lsblk_device('/dev/sda1', 'part', uuid='shared-uuid'),
                ]),
                _lsblk_device('/dev/sdb', 'disk', children=[
                    _lsblk_device('/dev/sdb1', 'part', uuid='shared-uuid'),
                ]),
            ]),
        ],
        {
            '/dev/sda': ['/dev/sda', '/dev/sdb'],
            '/dev/sda1': ['/dev/sda', '/dev/sdb'],
            '/dev/sdb': ['/dev/sda', '/dev/sdb'],
            '/dev/sdb1': ['/dev/sda', '/dev/sdb'],
        },
    ),
])
def test_get_multipath_paths(monkeypatch, devices, expected_multipath_paths):
    _mock_kname_lookups(monkeypatch, _KNAMES_OF_DM_DEVICES)

    assert storagescanner._get_multipath_paths(devices) == expected_multipath_paths


def test_get_multipath_paths_kname_lookup_failure(monkeypatch):
    """ Fall back to the disk paths reported by lsblk when the kernel names cannot be resolved. """

    def get_lsblk_devices_mocked(cmd):
        return []

    monkeypatch.setattr(storagescanner, '_get_lsblk_devices', get_lsblk_devices_mocked)

    devices = [
        _lsblk_device('/dev/sda', 'disk', children=[
            _lsblk_device('/dev/sda1', 'part', uuid='shared-uuid'),
        ]),
        _lsblk_device('/dev/sdb', 'disk', children=[
            _lsblk_device('/dev/sdb1', 'part', uuid='shared-uuid'),
        ]),
    ]
    expected_multipath_paths = {
        '/dev/sda': ['/dev/sda', '/dev/sdb'],
        '/dev/sda1': ['/dev/sda', '/dev/sdb'],
        '/dev/sdb': ['/dev/sda', '/dev/sdb'],
        '/dev/sdb1': ['/dev/sda', '/dev/sdb'],
    }

    assert storagescanner._get_multipath_paths(devices) == expected_multipath_paths


def test_get_pvs_info(monkeypatch):
    def get_cmd_output_mocked(cmd, delim, expected_len):
        return [
            ['/dev/vda2', 'rhel_ibm-p8-kvm-03-guest-02', 'lvm2', 'a--', '<39.00g', '4.00m']]

    monkeypatch.setattr(storagescanner, '_get_cmd_output', get_cmd_output_mocked)
    expected = [
        PvsEntry(
            pv='/dev/vda2',
            vg='rhel_ibm-p8-kvm-03-guest-02',
            fmt='lvm2',
            attr='a--',
            psize='<39.00g',
            pfree='4.00m')]
    assert expected == storagescanner._get_pvs_info()


def test_get_vgs_info(monkeypatch):
    def get_cmd_output_mocked(cmd, delim, expected_len):
        return [
            ['rhel_ibm-p8-kvm-03-guest-02', '1', '2', '0', 'wz--n-', '<39.00g', '4.00m']]

    monkeypatch.setattr(storagescanner, '_get_cmd_output', get_cmd_output_mocked)
    expected = [
        VgsEntry(
            vg='rhel_ibm-p8-kvm-03-guest-02',
            pv='1',
            lv='2',
            sn='0',
            attr='wz--n-',
            vsize='<39.00g',
            vfree='4.00m')]
    assert expected == storagescanner._get_vgs_info()


def test_get_lvdisplay_info(monkeypatch):
    def get_cmd_output_mocked(cmd, delim, expected_len):
        return [
            ['root', 'rhel_ibm-p8-kvm-03-guest-02', '-wi-ao----', '37.99g', '', '', '', '', '', '', '', ''],
            ['swap', 'rhel_ibm-p8-kvm-03-guest-02', '-wi-ao----', '1.00g', '', '', '', '', '', '', '', '']]

    monkeypatch.setattr(storagescanner, '_get_cmd_output', get_cmd_output_mocked)
    expected = [
        LvdisplayEntry(
            lv='root',
            vg='rhel_ibm-p8-kvm-03-guest-02',
            attr='-wi-ao----',
            lsize='37.99g',
            pool='',
            origin='',
            data='',
            meta='',
            move='',
            log='',
            cpy_sync='',
            convert=''),
        LvdisplayEntry(
            lv='swap',
            vg='rhel_ibm-p8-kvm-03-guest-02',
            attr='-wi-ao----',
            lsize='1.00g',
            pool='',
            origin='',
            data='',
            meta='',
            move='',
            log='',
            cpy_sync='',
            convert='')]
    assert expected == storagescanner._get_lvdisplay_info()


def test_get_systemd_mount_info(monkeypatch):

    class UdevDeviceMocked:
        def __init__(self, device_node, path, model, wwn, fs_type, label, uuid):
            self.device_node = device_node
            # Simulate udev device attributes that should be queried
            self.device_attributes = {
                'ID_PATH': path,
                'ID_MODEL': model,
                'ID_WWN': wwn,
                'ID_FS_TYPE': fs_type,
                'ID_FS_LABEL': label,
                'ID_FS_UUID': uuid,
            }

        def get(self, attribute, default=None):
            if attribute not in self.device_attributes:
                raise KeyError('Actor tried to query an udev device attribute that is not a part of the mocks.')

            if self.device_attributes[attribute] is None:
                return default

            return self.device_attributes[attribute]

    class UdevContextMocked:
        def __init__(self, mocked_devices):
            self.mocked_devices = mocked_devices

        def list_devices(self, **dummy_kwargs):
            return self.mocked_devices

    mocked_block_devices = [
        UdevDeviceMocked(
            device_node='/dev/dm-1',
            path=None,
            model=None,
            wwn=None,
            fs_type='ext4',
            label=None,
            uuid='bec30ca5-5403-4c23-ae6e-cb2a911bc076'),
        UdevDeviceMocked(
            device_node='/dev/dm-3',
            path=None,
            model=None,
            wwn=None,
            fs_type='ext4',
            label=None,
            uuid='d6eaf17d-e2a9-4e8d-bb54-a89c18923ea2'),
        UdevDeviceMocked(
            device_node='/dev/sda1',
            path='pci-0000:00:17.0-ata-2',
            model='LITEON_LCH-256V2S',
            wwn='0x5002303100d82b06',
            fs_type='ext4',
            label=None,
            uuid='c3890bf3-9273-4877-ad1f-68144e1eb858')]

    # Partially apply mocked_block_devices to the UdevContextMocked, so that it
    # is OK to initialize it with no arguments (same as original Context)
    monkeypatch.setattr(pyudev, 'Context', functools.partial(UdevContextMocked, mocked_block_devices))
    expected = [
        SystemdMountEntry(
            node='/dev/dm-1',
            path='n/a',
            model='n/a',
            wwn='n/a',
            fs_type='ext4',
            label='n/a',
            uuid='bec30ca5-5403-4c23-ae6e-cb2a911bc076'),
        SystemdMountEntry(
            node='/dev/dm-3',
            path='n/a',
            model='n/a',
            wwn='n/a',
            fs_type='ext4',
            label='n/a',
            uuid='d6eaf17d-e2a9-4e8d-bb54-a89c18923ea2'),
        SystemdMountEntry(
            node='/dev/sda1',
            path='pci-0000:00:17.0-ata-2',
            model='LITEON_LCH-256V2S',
            wwn='0x5002303100d82b06',
            fs_type='ext4',
            label='n/a',
            uuid='c3890bf3-9273-4877-ad1f-68144e1eb858')]
    assert expected == storagescanner._get_systemd_mount_info()
