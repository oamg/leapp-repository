import builtins
import io
import os
import shutil
from collections import namedtuple

import pytest

from leapp.exceptions import StopActorExecutionError
from leapp.libraries.actor import addupgradebootentry
from leapp.libraries.common.config.architecture import ARCH_S390X, ARCH_X86_64
from leapp.libraries.common.testutils import CurrentActorMocked, logger_mocked, produce_mocked
from leapp.libraries.stdlib import api, CalledProcessError
from leapp.models import (
    ArmWorkaroundEFIBootloaderInfo,
    BootContent,
    EFIBootEntry,
    KernelCmdline,
    KernelCmdlineArg,
    LateTargetKernelCmdlineArgTasks,
    LiveModeArtifacts,
    LiveModeConfig,
    LsblkEntry,
    StorageInfo,
    TargetKernelCmdlineArgTasks,
    UpgradeKernelCmdlineArgTasks
)

CUR_DIR = os.path.dirname(os.path.abspath(__file__))


_UPGRADE_ENTRY_ID = '4a9c76478b98444fb5e0fbf533950edf-upgrade.x86_64'
_UPGRADE_ENTRY_INFO = [
    'index=3',
    'kernel="/abc"',
    'args="ro enforcing=0"',
    'root="/dev/mapper/rhel-root"',
    'initrd="/def"',
    'title="RHEL-Upgrade-Initramfs"',
    'id="{}"'.format(_UPGRADE_ENTRY_ID),
]


class run_mocked:
    def __init__(self, entry_info=None, failing_cmds=()):
        self.args = []
        self.entry_info = _UPGRADE_ENTRY_INFO if entry_info is None else entry_info
        self.failing_cmds = failing_cmds

    def __call__(self, args, split=False):
        self.args.append(args)
        if args[0] in self.failing_cmds:
            raise CalledProcessError(
                message='A Leapp Command Error occurred.',
                command=args,
                result={'signal': None, 'exit_code': 1, 'pid': 0, 'stdout': '', 'stderr': 'fake'}
            )
        if args[:2] == ['/usr/sbin/grubby', '--info']:
            return {'stdout': self.entry_info}
        return {'stdout': []}


class write_to_file_mocked:
    def __init__(self):
        self.content = None

    def __call__(self, filename, content):
        self.content = content


CONFIGS = ['/boot/grub2/grub.cfg', '/boot/efi/EFI/redhat/grub.cfg']

RunArgs = namedtuple('RunArgs', 'args_remove args_add args_zipl args_len')

run_args_remove = [
    '/usr/sbin/grubby',
    '--remove-kernel', '/abc'
]

run_args_add = [
    '/usr/sbin/grubby',
    '--add-kernel', '/abc',
    '--initrd', '/def',
    '--title', 'RHEL-Upgrade-Initramfs',
    '--copy-default',
    '--make-default',
    '--args',
    'debug enforcing=0 plymouth.enable=0 rd.plymouth=0'
    ]

run_args_zipl = ['/usr/sbin/zipl']

run_args_info = ['/usr/sbin/grubby', '--info', '/abc']

run_args_next_entry = ['grub2-editenv', '-', 'set', 'next_entry={}'.format(_UPGRADE_ENTRY_ID)]


@pytest.mark.parametrize('run_args, arch', [
    # non s390x
    (RunArgs(run_args_remove, run_args_add, None, 4), ARCH_X86_64),
    # s390x
    (RunArgs(run_args_remove, run_args_add, run_args_zipl, 3), ARCH_S390X),
    # config file specified
    (RunArgs(run_args_remove, run_args_add, None, 4), ARCH_X86_64),
])
def test_add_boot_entry(monkeypatch, run_args, arch):
    def get_boot_file_paths_mocked():
        return '/abc', '/def'

    monkeypatch.setattr(addupgradebootentry, 'get_boot_file_paths', get_boot_file_paths_mocked)
    monkeypatch.setattr(api, 'produce', produce_mocked())
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked())
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(arch, envars={'LEAPP_DEBUG': '1'}))

    addupgradebootentry.add_boot_entry()

    assert len(addupgradebootentry.run.args) == run_args.args_len
    assert addupgradebootentry.run.args[0] == run_args.args_remove
    assert addupgradebootentry.run.args[1] == run_args.args_add
    assert api.produce.model_instances == [
        LateTargetKernelCmdlineArgTasks(to_remove=[KernelCmdlineArg(key='debug'),
                                                   KernelCmdlineArg(key='enforcing', value='0'),
                                                   KernelCmdlineArg(key='plymouth.enable', value='0'),
                                                   KernelCmdlineArg(key='rd.plymouth', value='0')])
    ]

    if run_args.args_zipl:
        assert addupgradebootentry.run.args[2] == run_args.args_zipl
    else:
        # the upgrade boot entry is set to be booted on the next boot (GRUB only)
        assert addupgradebootentry.run.args[2] == run_args_info
        assert addupgradebootentry.run.args[3] == run_args_next_entry


@pytest.mark.parametrize('is_leapp_invoked_with_debug', [True, False])
def test_debug_kernelopt_removal_task_production(monkeypatch, is_leapp_invoked_with_debug):
    def get_boot_file_paths_mocked():
        return '/abc', '/def'

    monkeypatch.setattr(addupgradebootentry, 'get_boot_file_paths', get_boot_file_paths_mocked)
    monkeypatch.setattr(api, 'produce', produce_mocked())
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked())

    monkeypatch.setattr(api, 'current_actor',
                        CurrentActorMocked(envars={'LEAPP_DEBUG': str(int(is_leapp_invoked_with_debug))}))

    addupgradebootentry.add_boot_entry()
    assert len(api.produce.model_instances) == 1

    produced_msg = api.produce.model_instances[0]
    assert isinstance(produced_msg, LateTargetKernelCmdlineArgTasks)

    debug_kernel_cmline_arg = KernelCmdlineArg(key='debug')
    if is_leapp_invoked_with_debug:
        assert debug_kernel_cmline_arg in produced_msg.to_remove
    else:
        assert debug_kernel_cmline_arg not in produced_msg.to_remove


def test_add_boot_entry_configs(monkeypatch):
    def get_boot_file_paths_mocked():
        return '/abc', '/def'

    monkeypatch.setattr(addupgradebootentry, 'get_boot_file_paths', get_boot_file_paths_mocked)
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked())
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(envars={'LEAPP_DEBUG': '1'}))
    monkeypatch.setattr(api, 'produce', produce_mocked())

    addupgradebootentry.add_boot_entry(CONFIGS)

    assert len(addupgradebootentry.run.args) == 6
    assert addupgradebootentry.run.args[0] == run_args_remove + ['-c', CONFIGS[0]]
    assert addupgradebootentry.run.args[1] == run_args_remove + ['-c', CONFIGS[1]]
    assert addupgradebootentry.run.args[2] == run_args_add + ['-c', CONFIGS[0]]
    assert addupgradebootentry.run.args[3] == run_args_add + ['-c', CONFIGS[1]]
    assert addupgradebootentry.run.args[4] == run_args_info
    assert addupgradebootentry.run.args[5] == run_args_next_entry
    assert api.produce.model_instances == [
        LateTargetKernelCmdlineArgTasks(to_remove=[KernelCmdlineArg(key='debug'),
                                                   KernelCmdlineArg(key='enforcing', value='0'),
                                                   KernelCmdlineArg(key='plymouth.enable', value='0'),
                                                   KernelCmdlineArg(key='rd.plymouth', value='0')])
    ]


def test_set_upgrade_boot_entry_for_next_boot(monkeypatch):
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked())
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked())
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    addupgradebootentry.set_upgrade_boot_entry_for_next_boot('/abc')

    assert addupgradebootentry.run.args == [run_args_info, run_args_next_entry]
    assert not api.current_logger.warnmsg


def test_set_upgrade_boot_entry_for_next_boot_skipped_on_s390x(monkeypatch):
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked())
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(ARCH_S390X))

    addupgradebootentry.set_upgrade_boot_entry_for_next_boot('/abc')

    assert not addupgradebootentry.run.args


def test_set_upgrade_boot_entry_for_next_boot_skipped_with_separate_efi_entry(monkeypatch):
    some_efi_entry = EFIBootEntry(boot_number='0001', label='entry', active=True, efi_bin_source='')
    workaround_info = ArmWorkaroundEFIBootloaderInfo(
        original_entry=some_efi_entry,
        upgrade_entry=some_efi_entry,
        upgrade_bls_dir='/boot/upgrade-loader/entries',
        upgrade_entry_efi_path='/boot/efi/EFI/leapp/'
    )
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked())
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=[workaround_info]))
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    addupgradebootentry.set_upgrade_boot_entry_for_next_boot('/abc')

    assert not addupgradebootentry.run.args


@pytest.mark.parametrize('entry_info, failing_cmds, expected_cmds', [
    # the output of grubby does not contain the ID of the boot entry
    (['index=3', 'kernel="/abc"', 'title="RHEL-Upgrade-Initramfs"'], (), [run_args_info]),
    (['id=""'], (), [run_args_info]),
    ([], (), [run_args_info]),
    # grubby fails
    (None, ('/usr/sbin/grubby',), [run_args_info]),
    # grub2-editenv fails
    (None, ('grub2-editenv',), [run_args_info, run_args_next_entry]),
])
def test_set_upgrade_boot_entry_for_next_boot_failures_not_fatal(monkeypatch, entry_info, failing_cmds,
                                                                 expected_cmds):
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked(entry_info=entry_info, failing_cmds=failing_cmds))
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked())
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    addupgradebootentry.set_upgrade_boot_entry_for_next_boot('/abc')

    assert addupgradebootentry.run.args == expected_cmds
    assert api.current_logger.warnmsg


def test_get_boot_file_paths(monkeypatch):
    # BootContent message available
    def consume_message_mocked(*models):
        yield BootContent(kernel_path='/ghi', initram_path='/jkl', kernel_hmac_path='/path')

    monkeypatch.setattr('leapp.libraries.stdlib.api.consume', consume_message_mocked)

    kernel_path, initram_path = addupgradebootentry.get_boot_file_paths()

    assert kernel_path == '/ghi' and initram_path == '/jkl'

    # No BootContent message available
    def consume_no_message_mocked(*models):
        yield None

    monkeypatch.setattr('leapp.libraries.stdlib.api.consume', consume_no_message_mocked)

    with pytest.raises(StopActorExecutionError):
        addupgradebootentry.get_boot_file_paths()


@pytest.mark.parametrize(
    ('error_type', 'test_file_name'),
    [
        ('GRUB_CMDLINE_LINUX syntax', 'grub_test'),
        ('missing newline', 'grub_test_newline')
    ]
)
def test_fix_grub_config_error(monkeypatch, error_type, test_file_name):
    monkeypatch.setattr(addupgradebootentry, 'write_to_file', write_to_file_mocked())
    addupgradebootentry.fix_grub_config_error(os.path.join(CUR_DIR, 'files/{}.wrong'.format(test_file_name)),
                                              error_type)

    with open(os.path.join(CUR_DIR, 'files/{}.fixed'.format(test_file_name))) as f:
        assert addupgradebootentry.write_to_file.content == f.read()


@pytest.mark.parametrize(
    ('is_debug_enabled', 'network_enablement_type'),
    (
        (True, 'network-manager'),
        (True, 'scripts'),
        (True, False),
        (False, False),
    )
)
def test_collect_upgrade_kernel_args(monkeypatch, is_debug_enabled, network_enablement_type):
    env_vars = {'LEAPP_DEBUG': str(int(is_debug_enabled))}
    if network_enablement_type:
        env_vars['LEAPP_DEVEL_INITRAM_NETWORK'] = network_enablement_type

    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(envars=env_vars))
    monkeypatch.setattr(addupgradebootentry, 'construct_cmdline_args_for_livemode',
                        lambda *args: {'livemodearg': 'value'})

    arg_set = addupgradebootentry.collect_upgrade_kernel_args(livemode_enabled=True)
    args = dict(arg_set)

    assert args['enforcing'] == '0'
    assert args['rd.plymouth'] == '0'
    assert args['plymouth.enable'] == '0'
    assert args['livemodearg'] == 'value'

    if is_debug_enabled:
        assert args['debug'] is None

    if network_enablement_type:
        assert args['ip'] == 'dhcp'
        assert args['rd.neednet'] == '1'


@pytest.mark.parametrize(
    'livemode_config',
    (
        LiveModeConfig(is_enabled=True,
                       squashfs_fullpath='/dir/squashfs.img',
                       url_to_load_squashfs_from='my-url'),
        LiveModeConfig(is_enabled=True,
                       squashfs_fullpath='/dir/squashfs.img',
                       dracut_network="ip=192.168.122.146::192.168.122.1:255.255.255.0:foo::none"),
        LiveModeConfig(is_enabled=True,
                       squashfs_fullpath='/dir/squashfs.img',
                       autostart_upgrade_after_reboot=False),
        LiveModeConfig(is_enabled=True,
                       squashfs_fullpath='/dir/squashfs.img',
                       autostart_upgrade_after_reboot=True),
        LiveModeConfig(is_enabled=True,
                       squashfs_fullpath='/dir/squashfs.img',
                       capture_upgrade_strace_into='/var/strace.out'),
    ),
)
def test_construct_cmdline_for_livemode(monkeypatch, livemode_config):
    artifacts = LiveModeArtifacts(squashfs_path=livemode_config.squashfs_fullpath)
    messages = [livemode_config, artifacts, StorageInfo(lsblk=[])]
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=messages))

    monkeypatch.setattr(addupgradebootentry, '_get_root_arg_value',
                        lambda *args: '/dev/disk/by-id/dm-uuid-part2-mpath-MY_WWID')

    args = addupgradebootentry.construct_cmdline_args_for_livemode()

    assert 'rw' in args

    if livemode_config.url_to_load_squashfs_from:
        assert args['root'] == 'live:my-url'
    else:
        assert args['root'] == 'live:/dev/disk/by-id/dm-uuid-part2-mpath-MY_WWID'
        assert args['rd.live.dir'] == '/dir'
        assert args['rd.live.squashimg'] == 'squashfs.img'

    if livemode_config.dracut_network:
        assert args['ip'] == '192.168.122.146::192.168.122.1:255.255.255.0:foo::none'
        assert args['rd.needsnet'] == '1'

    assert args['upgrade.autostart'] == str(int(livemode_config.autostart_upgrade_after_reboot))

    if livemode_config.capture_upgrade_strace_into:
        assert args['upgrade.strace'] == livemode_config.capture_upgrade_strace_into


def test_get_rdlvm_arg_values(monkeypatch):
    cmdline = [
        KernelCmdlineArg(key='debug', value=None),
        KernelCmdlineArg(key='rd.lvm.lv', value='A'),
        KernelCmdlineArg(key='other', value='A'),
        KernelCmdlineArg(key='rd.lvm.lv', value='B')
    ]
    messages = [KernelCmdline(parameters=cmdline)]
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=messages))

    args = addupgradebootentry._get_rdlvm_arg_values()

    assert args == ('A', 'B')


@pytest.mark.parametrize(
    ('path', 'mount_point', 'suffix'),
    [
        ('/', '/', '/'),
        ('/dir', '/', '/dir'),
        ('/dir/squashfs', '/', '/dir/squashfs'),
        ('/dir/squashfs', '/dir', '/squashfs'),
    ]
)
def test_split_path_on_mount_point(monkeypatch, path, mount_point, suffix):
    def is_mount_mock(_path):
        return _path == mount_point

    monkeypatch.setattr(os.path, 'ismount', is_mount_mock)

    ret_mount_point, ret_suffix = addupgradebootentry._split_path_on_mount_point(path)
    assert ret_mount_point == mount_point
    assert ret_suffix == suffix


def _lsblk_entry(name='', tp='', mountpoint='', uuid='', parent_name='', kname='', multipath_paths=None):
    return LsblkEntry(name=name, kname=kname or name, maj_min='', rm='', size='', bsize=0, ro='', tp=tp,
                      mountpoint=mountpoint, parent_name=parent_name, parent_path='', uuid=uuid,
                      multipath_paths=multipath_paths or [])


def _scsi_id_mock(wwid, calls=None):
    def _run(args, split=False):
        if calls is not None:
            calls.append(args)
        return {'stdout': '{}\n'.format(wwid)}

    return _run


def _partition_sysfs_mock(partition_map):
    """
    Return a fake ``open`` that serves ``/sys/class/block/<dev>/partition``.

    :param partition_map: Mapping ``{kernel device name: partition_number_or_None}``. A value of
        ``None`` means the file does not exist (whole-disk device).
    """
    orig_open = builtins.open

    def _fake_open(path, *args, **kwargs):
        if str(path).startswith('/sys/class/block/') and str(path).endswith('/partition'):
            # path is /sys/class/block/<dev>/partition
            dev = str(path).split('/')[4]
            if dev in partition_map:
                content = partition_map[dev]
                if content is None:
                    raise IOError('No such file or directory: {}'.format(path))
                # content is e.g. '2'; return it as the kernel does (with newline)
                return io.StringIO('{}\n'.format(content))
            raise IOError('No such file or directory: {}'.format(path))
        return orig_open(path, *args, **kwargs)

    return _fake_open


@pytest.mark.parametrize(
    ('name', 'sysfs_content', 'expected_partition_number'),
    [
        ('sda2', '2', '2'),
        ('nvme0n1p2', '2', '2'),
        ('mmcblk0p2', '2', '2'),
        ('sda', None, None),
    ]
)
def test_get_partition_number(monkeypatch, name, sysfs_content, expected_partition_number):
    partition_map = {name: sysfs_content}
    monkeypatch.setattr(builtins, 'open', _partition_sysfs_mock(partition_map))

    assert addupgradebootentry._get_partition_number(name) == expected_partition_number


def test_get_partition_number_missing_file(monkeypatch):
    # Whole-disk devices have no /sys/class/block/<dev>/partition file
    monkeypatch.setattr(builtins, 'open', _partition_sysfs_mock({}))

    assert addupgradebootentry._get_partition_number('sda') is None


@pytest.mark.parametrize(
    ('disk_name', 'disk_kname', 'other_disk_name', 'partition_name', 'partition_kname',
     'other_partition_name'),
    [
        # for plain devices the user friendly name matches the kernel name
        ('sda', 'sda', 'sdb', 'sda2', 'sda2', 'sdb2'),
        ('nvme0n1', 'nvme0n1', 'nvme1n1', 'nvme0n1p2', 'nvme0n1p2', 'nvme1n1p2'),
        # for device mapper devices the user friendly name differs from the kernel name;
        # the device nodes are addressed by the kernel name
        ('mpatha', 'dm-1', 'mpathb', 'mpatha-part1', 'dm-3', 'mpathb-part1'),
    ]
)
def test_get_root_arg_value_device_on_multiple_paths(monkeypatch, disk_name, disk_kname, other_disk_name,
                                                     partition_name, partition_kname, other_partition_name):
    """
    The partition mounted at /var is exposed through two paths with the same UUID.
    The disk is assembled into a multipath device during the upgrade boot, so the
    root= argument points to the multipath partition device.
    """
    multipath_paths = sorted(['/dev/{}'.format(disk_kname), '/dev/{}'.format(other_disk_name)])
    lsblk = [
        _lsblk_entry(name=disk_name, kname=disk_kname, tp='disk', multipath_paths=multipath_paths),
        _lsblk_entry(name=partition_name, kname=partition_kname, tp='part', mountpoint='/var',
                     uuid='SHARED_UUID', parent_name=disk_name, multipath_paths=multipath_paths),
        _lsblk_entry(name=other_disk_name, tp='disk', multipath_paths=multipath_paths),
        _lsblk_entry(name=other_partition_name, tp='part', mountpoint='', uuid='SHARED_UUID',
                     parent_name=other_disk_name, multipath_paths=multipath_paths),
    ]
    storage_info = StorageInfo(lsblk=lsblk)
    monkeypatch.setattr(builtins, 'open', _partition_sysfs_mock({partition_kname: '2'}))
    calls = []
    monkeypatch.setattr(addupgradebootentry, 'run', _scsi_id_mock('3600WWID', calls))

    assert addupgradebootentry._get_root_arg_value(storage_info, '/var') == \
        '/dev/disk/by-id/dm-uuid-part2-mpath-3600WWID'
    assert calls == [['/usr/lib/udev/scsi_id', '-g', '-u', '-d', '/dev/{}'.format(disk_kname)]]


def test_get_root_arg_value_device_on_single_path(monkeypatch):
    """ The device is not reachable through multiple paths, so the UUID is used. """
    lsblk = [
        _lsblk_entry(name='sda', tp='disk'),
        _lsblk_entry(name='sda1', tp='part', mountpoint='/boot', uuid='BOOT_UUID', parent_name='sda'),
        _lsblk_entry(name='sda2', tp='part', mountpoint='/var', uuid='MY_UUID1', parent_name='sda'),
    ]
    storage_info = StorageInfo(lsblk=lsblk)

    def _run(*args, **kwargs):
        raise AssertionError('scsi_id should not be called for single-path devices')

    monkeypatch.setattr(addupgradebootentry, 'run', _run)

    assert addupgradebootentry._get_root_arg_value(storage_info, '/var') == 'UUID=MY_UUID1'


def test_get_root_arg_value_multiple_paths_not_a_partition(monkeypatch):
    """ A whole-disk device has no partition number, fall back to its UUID. """
    multipath_paths = ['/dev/sda', '/dev/sdb']
    lsblk = [
        _lsblk_entry(name='sda', tp='disk', mountpoint='/var', uuid='SHARED_UUID',
                     multipath_paths=multipath_paths),
        _lsblk_entry(name='sdb', tp='disk', mountpoint='', uuid='SHARED_UUID',
                     multipath_paths=multipath_paths),
    ]
    storage_info = StorageInfo(lsblk=lsblk)
    monkeypatch.setattr(builtins, 'open', _partition_sysfs_mock({'sda': None}))
    monkeypatch.setattr(addupgradebootentry, 'run', _scsi_id_mock('3600WWID'))

    assert addupgradebootentry._get_root_arg_value(storage_info, '/var') == 'UUID=SHARED_UUID'


def test_get_root_arg_value_scsi_id_failure(monkeypatch):
    """ When the disk WWID cannot be obtained, fall back to the UUID. """
    multipath_paths = ['/dev/sda', '/dev/sdb']
    lsblk = [
        _lsblk_entry(name='sda', tp='disk', multipath_paths=multipath_paths),
        _lsblk_entry(name='sda2', tp='part', mountpoint='/var', uuid='SHARED_UUID', parent_name='sda',
                     multipath_paths=multipath_paths),
        _lsblk_entry(name='sdb', tp='disk', multipath_paths=multipath_paths),
        _lsblk_entry(name='sdb2', tp='part', mountpoint='', uuid='SHARED_UUID', parent_name='sdb',
                     multipath_paths=multipath_paths),
    ]
    storage_info = StorageInfo(lsblk=lsblk)
    monkeypatch.setattr(builtins, 'open', _partition_sysfs_mock({'sda2': '2'}))
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    def _run(*args, **kwargs):
        raise CalledProcessError('scsi_id failed', ['/usr/lib/udev/scsi_id'], 'result')

    monkeypatch.setattr(addupgradebootentry, 'run', _run)

    assert addupgradebootentry._get_root_arg_value(storage_info, '/var') == 'UUID=SHARED_UUID'


def test_get_root_arg_value_device_not_found():
    """ Stop the actor instead of producing a boot entry with an unusable root argument. """
    storage_info = StorageInfo(lsblk=[
        _lsblk_entry(name='sda1', tp='part', mountpoint='/boot', uuid='BOOT_UUID', parent_name='sda'),
    ])

    with pytest.raises(StopActorExecutionError, match='Could not determine the root argument'):
        addupgradebootentry._get_root_arg_value(storage_info, '/var')


def test_construct_cmdline_for_livemode_no_storage_info(monkeypatch):
    livemode_config = LiveModeConfig(is_enabled=True, squashfs_fullpath='/dir/squashfs.img')
    artifacts = LiveModeArtifacts(squashfs_path=livemode_config.squashfs_fullpath)
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=[livemode_config, artifacts]))

    with pytest.raises(StopActorExecutionError, match='Did not receive any StorageInfo message'):
        addupgradebootentry.construct_cmdline_args_for_livemode()


@pytest.mark.parametrize('has_separate_boot', (True, False))
def test_modify_grubenv_to_have_separate_blsdir(monkeypatch, has_separate_boot):
    efi_info = ArmWorkaroundEFIBootloaderInfo(
        original_entry=EFIBootEntry(
            boot_number='0001',
            label='Redhat',
            active=True,
            efi_bin_source="HD(.*)/File(\\EFI\\redhat\\shimx64.efi)",
        ),
        upgrade_entry=EFIBootEntry(
            boot_number='0002',
            label='Leapp',
            active=True,
            efi_bin_source="HD(.*)/File(\\EFI\\leapp\\shimx64.efi)",
        ),
        upgrade_bls_dir='/boot/upgrade-loader/entries',
        upgrade_entry_efi_path='/boot/efi/EFI/leapp'
    )

    def is_mount_mocked(path):
        assert path.rstrip('/') == '/boot'
        return has_separate_boot

    def list_grubenv_variables_mock():
        blsdir = '/blsdir' if has_separate_boot else '/boot/blsdir'
        return {
            'blsdir': blsdir
        }

    def listdir_mock(dir_path):
        assert dir_path == '/boot/blsdir'
        return [
            '4a9c76478b98444fb5e0fbf533950edf-6.12.5-200.fc41.x86_64.conf',
            '4a9c76478b98444fb5e0fbf533950edf-upgrade.aarch64.conf',
        ]

    def assert_path_correct(path):
        assert path == efi_info.upgrade_bls_dir

    def move_mocked(src, dst):
        assert src == '/boot/blsdir/4a9c76478b98444fb5e0fbf533950edf-upgrade.aarch64.conf'
        assert dst == '/boot/upgrade-loader/entries/4a9c76478b98444fb5e0fbf533950edf-upgrade.aarch64.conf'

    def run_mocked(cmd, *arg, **kwargs):
        blsdir = '/upgrade-loader/entries' if has_separate_boot else '/boot/upgrade-loader/entries'
        assert cmd == ['grub2-editenv', '/boot/efi/EFI/leapp/grubenv', 'set', 'blsdir={}'.format(blsdir)]

    monkeypatch.setattr(addupgradebootentry, '_list_grubenv_variables', list_grubenv_variables_mock)
    monkeypatch.setattr(os, 'listdir', listdir_mock)
    monkeypatch.setattr(os.path, 'exists', assert_path_correct)
    monkeypatch.setattr(os.path, 'ismount', is_mount_mocked)
    monkeypatch.setattr(os, 'makedirs', assert_path_correct)
    monkeypatch.setattr(shutil, 'move', move_mocked)
    monkeypatch.setattr(addupgradebootentry, 'run', run_mocked)

    addupgradebootentry.modify_our_grubenv_to_have_separate_blsdir(efi_info)


def test_collect_undesired_args_includes_upgrade_to_remove(monkeypatch):
    msgs = [
        UpgradeKernelCmdlineArgTasks(to_remove=[
            KernelCmdlineArg(key='rd.luks.uuid', value='luks-aaa'),
            KernelCmdlineArg(key='rd.luks.uuid', value='luks-bbb'),
        ]),
    ]
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=msgs))

    undesired = addupgradebootentry.collect_undesired_args(livemode_enabled=False)

    assert ('rd.luks.uuid', 'luks-aaa') in undesired
    assert ('rd.luks.uuid', 'luks-bbb') in undesired


def test_collect_undesired_args_no_upgrade_to_remove(monkeypatch):
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=[]))

    undesired = addupgradebootentry.collect_undesired_args(livemode_enabled=False)

    assert undesired == set()
