import itertools
import os
import re
import shutil

from leapp.exceptions import StopActorExecutionError
from leapp.libraries.common.config import architecture, get_env
from leapp.libraries.stdlib import api, CalledProcessError, run
from leapp.models import (
    ArmWorkaroundEFIBootloaderInfo,
    BootContent,
    KernelCmdline,
    KernelCmdlineArg,
    LateTargetKernelCmdlineArgTasks,
    LiveImagePreparationInfo,
    LiveModeArtifacts,
    LiveModeConfig,
    StorageInfo,
    TargetKernelCmdlineArgTasks,
    UpgradeKernelCmdlineArgTasks
)


def collect_upgrade_kernel_args(livemode_enabled):
    args = {
        'enforcing': '0',
        'rd.plymouth': '0',
        'plymouth.enable': '0'
    }

    if get_env('LEAPP_DEBUG', '0') == '1':
        args['debug'] = None

    if get_env('LEAPP_DEVEL_INITRAM_NETWORK') in ('network-manager', 'scripts'):
        args['ip'] = 'dhcp'
        args['rd.neednet'] = '1'

    if livemode_enabled:
        livemode_args = construct_cmdline_args_for_livemode()
        args.update(livemode_args)

    upgrade_kernel_args = collect_set_of_kernel_args_from_msgs(UpgradeKernelCmdlineArgTasks, 'to_add')
    args.update(upgrade_kernel_args)

    return set(args.items())


def collect_undesired_args(livemode_enabled):
    args = {}
    if livemode_enabled:
        args = dict(zip(('ro', 'rhgb', 'quiet'), itertools.repeat(None)))
        args['rd.lvm.lv'] = _get_rdlvm_arg_values()

    undesired = set(args.items())
    undesired |= collect_set_of_kernel_args_from_msgs(UpgradeKernelCmdlineArgTasks, 'to_remove')
    return undesired


def format_grubby_args_from_args_set(args_dict):
    """ Format the given args set in a form required by grubby's --args. """

    def fmt_single_arg(arg_pair):
        key, value = arg_pair
        if not value:
            return str(key)
        return '{key}={value}'.format(key=key, value=value)

    def flatten_arguments(arg_pair):
        """ Expand multi-valued values into an iterable (key, value1), (key, value2) """
        key, value = arg_pair
        if isinstance(value, (tuple, list)):
            # value is multi-valued (a tuple of values)
            for value_elem in value:  # yield from is not available in python2.7
                yield (key, value_elem)
        else:
            yield (key, value)  # Just a single (key, value) pair

    arg_sequence = itertools.chain(*(flatten_arguments(arg_pair) for arg_pair in args_dict))

    # Sorting should be fine as only values can be None, but we cannot have a (key, None) and (key, value) in
    # the dictionary at the same time.
    cmdline_pieces = (fmt_single_arg(arg_pair) for arg_pair in sorted(arg_sequence))
    cmdline = ' '.join(cmdline_pieces)

    return cmdline


def figure_out_commands_needed_to_add_entry(kernel_path, initramfs_path, args_to_add, args_to_remove):
    boot_entry_modification_commands = []

    args_to_add_str = format_grubby_args_from_args_set(args_to_add)

    create_entry_cmd = [
        '/usr/sbin/grubby',
        '--add-kernel', '{0}'.format(kernel_path),
        '--initrd', '{0}'.format(initramfs_path),
        '--title', 'RHEL-Upgrade-Initramfs',
        '--copy-default',
        '--make-default',
        '--args', args_to_add_str
    ]
    boot_entry_modification_commands.append(create_entry_cmd)

    # We need to update root= param separately, since we cannot do it during --add-kernel with --copy-default.
    # This is likely a bug in grubby.
    root_param_value = dict(args_to_add).get('root', None)
    if root_param_value:
        enforce_root_param_for_the_entry_cmd = [
            '/usr/sbin/grubby',
            '--update-kernel', kernel_path,
            '--args', 'root={0}'.format(root_param_value)
        ]
        boot_entry_modification_commands.append(enforce_root_param_for_the_entry_cmd)

    if args_to_remove:
        args_to_remove_str = format_grubby_args_from_args_set(args_to_remove)
        remove_undesired_args_cmd = [
            '/usr/sbin/grubby',
            '--update-kernel', kernel_path,
            '--remove-args', args_to_remove_str
        ]
        boot_entry_modification_commands.append(remove_undesired_args_cmd)
    return boot_entry_modification_commands


def collect_set_of_kernel_args_from_msgs(msg_type, arg_list_field_name):
    cmdline_modification_msgs = api.consume(msg_type)
    lists_of_args_to_add = (getattr(msg, arg_list_field_name, []) for msg in cmdline_modification_msgs)
    args = itertools.chain(*lists_of_args_to_add)
    return set((arg.key, arg.value) for arg in args)


def emit_removal_of_args_meant_only_for_upgrade_kernel(added_upgrade_kernel_args):
    """
    Emit message requesting removal of upgrade kernel args that should not be on the target kernel.

    Target kernel args are created by copying the args of the booted (upgrade) kernel. Therefore,
    we need to explicitly modify the target kernel cmdline, removing what should not have been copied.
    """
    target_args_to_add = collect_set_of_kernel_args_from_msgs(TargetKernelCmdlineArgTasks, 'to_add')
    actual_kernel_args = collect_set_of_kernel_args_from_msgs(KernelCmdline, 'parameters')

    # actual_kernel_args should not be changed during upgrade, unless explicitly removed by
    # TargetKernelCmdlineArgTasks.to_remove, but that is handled by some other upgrade component. We just want
    # to make sure we remove what was not on the source system and that we don't overwrite args to be added to target.
    args_not_present_on_target_kernel = added_upgrade_kernel_args - actual_kernel_args - target_args_to_add

    # We remove only what we've added and what will not be already removed by someone else.
    args_to_remove = [KernelCmdlineArg(key=arg[0], value=arg[1]) for arg in args_not_present_on_target_kernel]

    if args_to_remove:
        msg = ('Following upgrade kernel args were added, but they should not be present '
               'on target cmdline: `%s`, requesting removal.')
        api.current_logger().info(msg, args_not_present_on_target_kernel)
        args_sorted = sorted(args_to_remove, key=lambda arg: arg.key)
        api.produce(LateTargetKernelCmdlineArgTasks(to_remove=args_sorted))


def add_boot_entry(configs=None):
    kernel_dst_path, initram_dst_path = get_boot_file_paths()

    _remove_old_upgrade_boot_entry(kernel_dst_path, configs=configs)

    livemode_enabled = next(api.consume(LiveImagePreparationInfo), None) is not None

    # We have to keep the desired and unwanted args separate and modify cmline in two separate grubby calls. Merging
    # these sets and trying to execute only a single command would leave the unwanted cmdline args present  if they
    # are present on the original system.
    added_cmdline_args = collect_upgrade_kernel_args(livemode_enabled)
    undesired_cmdline_args = collect_undesired_args(livemode_enabled)

    commands_to_run = figure_out_commands_needed_to_add_entry(kernel_dst_path,
                                                              initram_dst_path,
                                                              args_to_add=added_cmdline_args,
                                                              args_to_remove=undesired_cmdline_args)

    def run_commands_adding_entry(extra_command_suffix=None):
        if not extra_command_suffix:
            extra_command_suffix = []
        for command in commands_to_run:
            run(command + extra_command_suffix)

    try:
        if configs:
            for config in configs:
                run_commands_adding_entry(extra_command_suffix=['-c', config])
        else:
            run_commands_adding_entry(extra_command_suffix=None)

        if architecture.matches_architecture(architecture.ARCH_S390X):
            # on s390x we need to call zipl explicitly because of issue in grubby,
            # otherwise the new boot entry will not be set as default
            # See https://bugzilla.redhat.com/show_bug.cgi?id=1764306
            run(['/usr/sbin/zipl'])

        effective_upgrade_kernel_args = added_cmdline_args - undesired_cmdline_args
        emit_removal_of_args_meant_only_for_upgrade_kernel(effective_upgrade_kernel_args)

    except CalledProcessError as e:
        raise StopActorExecutionError(
           'Cannot configure bootloader.',
           details={'details': '{}: {}'.format(str(e), e.stderr)}
        )

    apply_arm_specific_modifications()


def _remove_old_upgrade_boot_entry(kernel_dst_path, configs=None):
    """
    Remove entry referring to the upgrade kernel.

    We have to ensure there are no duplicit boot entries. Main reason is crash
    of zipl when duplicit entries exist.
    """
    cmd = [
        '/usr/sbin/grubby',
        '--remove-kernel', '{0}'.format(kernel_dst_path)
    ]
    try:
        if configs:
            for config in configs:
                run(cmd + ['-c', config])
        else:
            run(cmd)
    except CalledProcessError:
        # TODO(pstodulk): instead of this, check whether the entry exists or not
        # so no warning of problem is reported (info log could be present if the
        # entry is missing.
        api.current_logger().warning(
            'Could not remove {} entry. May be ignored if the entry did not exist.'.format(kernel_dst_path)
        )


def get_boot_file_paths():
    boot_content_msgs = api.consume(BootContent)
    boot_content = next(boot_content_msgs, None)
    if list(boot_content_msgs):
        api.current_logger().warning('Unexpectedly received more than one BootContent message.')
    if not boot_content:
        raise StopActorExecutionError('Could not create a GRUB boot entry for the upgrade initramfs',
                                      details={'details': 'Did not receive a message about the leapp-provided'
                                                          'kernel and initramfs'})
    # Returning information about kernel hmac file path is needless as it is not used when adding boot entry
    return boot_content.kernel_path, boot_content.initram_path


def write_to_file(filename, content):
    with open(filename, 'w') as f:
        f.write(content)


def fix_grub_config_error(conf_file, error_type):
    with open(conf_file, 'r') as f:
        config = f.read()

    if error_type == 'GRUB_CMDLINE_LINUX syntax':
        # move misplaced '"' to the end
        pattern = r'GRUB_CMDLINE_LINUX=.+?(?=GRUB|\Z)'
        original_value = re.search(pattern, config, re.DOTALL).group()
        parsed_value = original_value.split('"')
        new_value = '{KEY}"{VALUE}"{END}'.format(KEY=parsed_value[0], VALUE=''.join(parsed_value[1:]).rstrip(),
                                                 END=original_value[-1])

        config = config.replace(original_value, new_value)
        write_to_file(conf_file, config)

    elif error_type == 'missing newline':
        write_to_file(conf_file, config + '\n')


def _split_path_on_mount_point(path):
    """ Split a given path into a prefix where a device is mounted and suffix relative to the device root. """
    mount_point = path
    while not os.path.ismount(mount_point):
        mount_point = os.path.dirname(mount_point)

    relative_suffix = path[len(mount_point):]
    if len(relative_suffix) == 0 or relative_suffix[0] != '/':
        # relative_suffix is '' if the squashfs dir is set to root (/)
        # relative_suffix does not start with '/' if the dir is located in /, i.e., /mydir
        relative_suffix = '/{}'.format(relative_suffix)

    return (mount_point, relative_suffix)


def _find_block_device(lsblk_entries, mount_point):
    """ Find the block device mounted at a given mount point (as reported by lsblk). """
    for blk_dev in lsblk_entries:
        if blk_dev.mountpoint == mount_point:
            return blk_dev

    return None


def _is_on_disk_with_multiple_paths(blk_dev, lsblk_entries):
    """
    Check whether the device is backed by a disk reachable through multiple paths.

    Multiple paths to the same disk expose the same filesystem UUID on several
    block devices. Such disks are assembled into a multipath device during the
    upgrade boot (see the upgradeinitramfsgenerator actor library).
    """
    if not blk_dev.uuid:
        api.current_logger().debug(
            'Device /dev/%s has no filesystem UUID, cannot be on a disk with multiple paths.',
            blk_dev.name
        )
        return False

    devices_with_same_uuid = [entry for entry in lsblk_entries if entry.uuid == blk_dev.uuid]
    count = len(devices_with_same_uuid)
    if count > 1:
        names = ', '.join('/dev/{}'.format(e.name) for e in devices_with_same_uuid)
        api.current_logger().info(
            'Device /dev/%s with UUID %s is reachable through multiple paths '
            '(%d devices share the same UUID: %s).',
            blk_dev.name, blk_dev.uuid, count, names
        )
        return True

    api.current_logger().debug(
        'Device /dev/%s with UUID %s is not on a disk with multiple paths '
        '(only one device with this UUID).',
        blk_dev.name, blk_dev.uuid
    )
    return False


def _find_parent_disk(blk_dev, lsblk_entries):
    """ Walk up the block device hierarchy to find the disk containing the given device. """
    entries_by_name = {entry.name: entry for entry in lsblk_entries}
    current = blk_dev
    visited = set()
    while current and current.name not in visited:
        visited.add(current.name)
        if current.tp == 'disk':
            api.current_logger().debug(
                'Parent disk of /dev/%s is /dev/%s.', blk_dev.name, current.name
            )
            return current
        current = entries_by_name.get(current.parent_name)

    api.current_logger().debug('Could not find parent disk of /dev/%s.', blk_dev.name)
    return None


def _get_partition_number(device_name):
    """
    Get the partition number of a partition device.

    The partition number is determined by reading
    ``/sys/class/block/<device_name>/partition``, where ``device_name`` is the
    kernel device name (e.g. ``sda2``). The file contains the partition number
    as exposed by the kernel (for whole-disk devices the file does not exist
    and ``None`` is returned).
    """
    sysfs_path = '/sys/class/block/{}/partition'.format(device_name)
    try:
        with open(sysfs_path, 'r') as f:
            content = f.read().strip()
            if content:
                api.current_logger().debug(
                    'Partition number of /dev/%s is %s (from %s).',
                    device_name, content, sysfs_path
                )
                return content
            api.current_logger().debug(
                'Partition file %s for /dev/%s is empty.', sysfs_path, device_name
            )
            return None
    except (IOError, OSError) as err:
        api.current_logger().debug(
            'Device /dev/%s has no partition file %s (%s); not a partition.',
            device_name, sysfs_path, err
        )
        return None


def _get_disk_wwid(disk_path):
    """ Get the WWID of a disk as used by multipath (the value reported by scsi_id -g -u). """
    api.current_logger().debug(
        'Getting WWID (serial) of disk %s via /usr/lib/udev/scsi_id -g -u -d %s.',
        disk_path, disk_path
    )
    result = run(['/usr/lib/udev/scsi_id', '-g', '-u', '-d', disk_path])
    wwid = result['stdout'].strip()
    api.current_logger().info('WWID (serial) of disk %s is %s.', disk_path, wwid)
    return wwid


def _get_multipath_partition_path(blk_dev, lsblk_entries):
    """
    Get the path to the multipath partition device backing the given block device.

    The multipath partition device is created only when the disk is assembled into
    a multipath device during the upgrade boot. Its path has the form
    /dev/disk/by-id/dm-uuid-part<partition number>-mpath-<disk wwid>.

    :returns: The path to the multipath partition device, or None if it cannot be determined.
    """
    api.current_logger().debug(
        'Resolving multipath partition path for device /dev/%s (UUID %s).',
        blk_dev.name, blk_dev.uuid
    )
    disk = _find_parent_disk(blk_dev, lsblk_entries)
    if not disk:
        api.current_logger().info(
            'Cannot determine parent disk of /dev/%s; falling back to UUID for Live Mode root.',
            blk_dev.name
        )
        return None

    partition_number = _get_partition_number(blk_dev.name)
    if not partition_number:
        api.current_logger().info(
            'Cannot determine partition number of /dev/%s (device is not a partition); '
            'falling back to UUID for Live Mode root.',
            blk_dev.name
        )
        return None

    api.current_logger().info(
        'Device /dev/%s is partition %s on disk /dev/%s; will use multipath partition device.',
        blk_dev.name, partition_number, disk.name
    )

    disk_path = '/dev/{}'.format(disk.name)
    try:
        wwid = _get_disk_wwid(disk_path)
    except (CalledProcessError, OSError) as err:
        api.current_logger().warning(
            'Failed to get the WWID (serial) of %s via scsi_id: %s; falling back to UUID for Live Mode root.',
            disk_path, str(err)
        )
        return None

    if not wwid:
        api.current_logger().warning(
            'Failed to get the WWID (serial) of %s (empty output from scsi_id); '
            'falling back to UUID for Live Mode root.',
            disk_path
        )
        return None

    multipath_path = '/dev/disk/by-id/dm-uuid-part{}-mpath-{}'.format(partition_number, wwid)
    api.current_logger().info(
        'Resolved multipath partition device for /dev/%s (partition %s, disk WWID %s) to %s.',
        blk_dev.name, partition_number, wwid, multipath_path
    )
    return multipath_path


def _get_root_arg_value(mount_point):
    """
    Get the value of the root= cmdline argument for the device mounted at a given mount point.

    Devices on disks reachable through multiple paths are assembled into a multipath
    device during the upgrade boot. The filesystem UUID is then exposed by multiple
    devices, which makes referring to the device by UUID ambiguous. In such a case,
    refer to the multipath partition device directly. Otherwise, keep using the UUID.
    """
    storage_info = next(api.consume(StorageInfo), None)
    if not storage_info:
        raise StopActorExecutionError('Did not receive any StorageInfo message.')

    blk_dev = _find_block_device(storage_info.lsblk, mount_point)
    if not blk_dev:
        api.current_logger().warning(
            'No block device mounted at %s found in StorageInfo; falling back to UUID=None for Live Mode root.',
            mount_point
        )
        return 'UUID=None'

    api.current_logger().info(
        'Squashfs image is on device /dev/%s (mountpoint %s, type %s, UUID %s).',
        blk_dev.name, mount_point, blk_dev.tp, blk_dev.uuid
    )

    if _is_on_disk_with_multiple_paths(blk_dev, storage_info.lsblk):
        multipath_path = _get_multipath_partition_path(blk_dev, storage_info.lsblk)
        if multipath_path:
            api.current_logger().info(
                'Using multipath partition device %s for Live Mode root (original device /dev/%s, UUID %s).',
                multipath_path, blk_dev.name, blk_dev.uuid
            )
            return multipath_path
        api.current_logger().info(
            'Device /dev/%s is on a disk with multiple paths but multipath partition path could not be '
            'resolved; falling back to UUID for Live Mode root.',
            blk_dev.name
        )
    else:
        api.current_logger().info(
            'Device /dev/%s is not on a disk with multiple paths; using UUID for Live Mode root.',
            blk_dev.name
        )

    fallback = 'UUID={}'.format(blk_dev.uuid)
    api.current_logger().info('Using %s for Live Mode root (device /dev/%s).', fallback, blk_dev.name)
    return fallback


def _get_rdlvm_arg_values():
    # should we not check args returned by grubby instead?
    cmdline_msg = next(api.consume(KernelCmdline), None)

    if not cmdline_msg:
        raise StopActorExecutionError('Did not receive any KernelCmdline arguments.')

    rd_lvm_values = sorted(arg.value for arg in cmdline_msg.parameters if arg.key == 'rd.lvm.lv')
    api.current_logger().debug('Collected the following rd.lvm.lv args that are undesired for the squashfs: %s',
                               rd_lvm_values)

    return tuple(rd_lvm_values)


def construct_cmdline_args_for_livemode():
    """
    Prepare cmdline parameters for the live mode
    """
    # boot locally by default

    livemode_config = next(api.consume(LiveModeConfig), None)
    if not livemode_config:
        raise StopActorExecutionError('Did not receive any livemode configuration message although it is enabled.')

    livemode_artifacts = next(api.consume(LiveModeArtifacts), None)
    if not livemode_artifacts:
        raise StopActorExecutionError('Did not receive any livemode artifacts message although it is enabled.')

    liveimg_filename = os.path.basename(livemode_artifacts.squashfs_path)
    dir_path_containing_liveimg = os.path.dirname(livemode_artifacts.squashfs_path)

    api.current_logger().info(
        'Preparing Live Mode cmdline: squashfs_path=%s (configured fullpath=%s, url=%s).',
        livemode_artifacts.squashfs_path, livemode_config.squashfs_fullpath,
        livemode_config.url_to_load_squashfs_from
    )
    api.current_logger().debug(
        'Live squashfs directory %s, filename %s.', dir_path_containing_liveimg, liveimg_filename
    )

    args = {'rw': None}

    # if an URL is defined, boot over the network (http, nfs, ftp, ...)
    if livemode_config.url_to_load_squashfs_from:
        api.current_logger().info('Live Mode will boot squashfs over network from %s.',
                                  livemode_config.url_to_load_squashfs_from)
        args['root'] = 'live:{}'.format(livemode_config.url_to_load_squashfs_from)
    else:
        dev_mount_point, dir_location_on_dev = _split_path_on_mount_point(dir_path_containing_liveimg)
        api.current_logger().info(
            'Live squashfs is on mountpoint %s (directory %s, file %s); rd.live.dir will be %s.',
            dev_mount_point, dir_path_containing_liveimg, liveimg_filename, dir_location_on_dev
        )
        args['root'] = 'live:{}'.format(_get_root_arg_value(dev_mount_point))
        args['rd.live.dir'] = dir_location_on_dev
        args['rd.live.squashimg'] = liveimg_filename

    if livemode_config.dracut_network:
        network_fragments = livemode_config.dracut_network.split('=', 1)

        # @Todo(mhecko): verify this during config scan
        if len(network_fragments) == 1 or network_fragments[0] != 'ip':
            msg = ('The livemode dracut_network configuration value is incorrect - it does not '
                   'have the form of a key=value cmdline arg: `{0}`.')
            msg = msg.format(livemode_config.dracut_network)

            api.current_logger().error(msg)
            raise StopActorExecutionError('Livemode is not configured correctly.', details={'details': msg})

        args['ip'] = network_fragments[1]
        args['rd.needsnet'] = '1'

    autostart_state = '1' if livemode_config.autostart_upgrade_after_reboot else '0'
    args['upgrade.autostart'] = autostart_state

    if livemode_config.capture_upgrade_strace_into:
        args['upgrade.strace'] = livemode_config.capture_upgrade_strace_into

    api.current_logger().info('The use of live mode image implies the following cmdline args: %s', args)

    return args


def _list_grubenv_variables():
    try:
        output_lines = run(['grub2-editenv', 'list'], split=True)['stdout']
    except CalledProcessError:
        raise StopActorExecutionError('Failed to list grubenv variables used by the system')

    vars_with_values = {}
    for line in output_lines:
        var_with_value = line.split('=', 1)
        if len(var_with_value) <= 1:
            api.current_logger().warning(
                'Skipping \'{}\' in grub2-editenv output, the line does not have the form <var>=<value>'
            )
            continue
        vars_with_values[var_with_value[0]] = var_with_value[1]

    return vars_with_values


def apply_arm_specific_modifications():
    arm_efi_info = next(api.consume(ArmWorkaroundEFIBootloaderInfo), None)
    if not arm_efi_info:
        return

    modify_our_grubenv_to_have_separate_blsdir(arm_efi_info)


def modify_our_grubenv_to_have_separate_blsdir(efi_info):
    """ Create a new blsdir for the upgrade entry if using a separate EFI entry. """
    leapp_efi_grubenv_path = os.path.join(efi_info.upgrade_entry_efi_path, 'grubenv')

    api.current_logger().debug(
        'Setting up separate blsdir for the upgrade using grubenv: {}'.format(leapp_efi_grubenv_path)
    )

    grubenv_vars = _list_grubenv_variables()

    if os.path.ismount('/boot'):
        default_blsdir = '/loader/entries'
        grub_root_device_mountpoint = '/boot'
    else:
        default_blsdir = '/boot/loader/entries'
        grub_root_device_mountpoint = '/'

    system_bls_dir = grubenv_vars.get('blsdir', default_blsdir).lstrip('/')

    # BLS dir is relative to /boot, prepend it so we can list its contents
    system_bls_dir = os.path.join(grub_root_device_mountpoint, system_bls_dir)

    # Find our loader entry
    try:
        bls_entries = os.listdir(system_bls_dir)
    except IOError:  # Technically, we want FileNotFoundError, but that is only Python3.3+, so this is fine
        details = {
            'details': 'Failed to list {}.'.format(system_bls_dir)
        }
        raise StopActorExecutionError('Failed to set up bootloader for the upgrade.', details=details)

    leapp_bls_entry = None
    for bls_entry in bls_entries:
        if bls_entry.endswith('upgrade.aarch64.conf'):
            leapp_bls_entry = bls_entry
            break

    if not leapp_bls_entry:
        details = {
            'details': 'Failed to identify BLS entry that belongs to leapp in {}'.format(system_bls_dir)
        }
        raise StopActorExecutionError('Failed to set up bootloader for the upgrade.')

    # The 'blsdir' grubenv variable specifies location of bls directory relative to /boot
    if os.path.exists(efi_info.upgrade_bls_dir):
        msg = 'The {} directory exists, probably a left-over from previous executions. Removing.'
        api.current_logger().debug(msg.format(efi_info.upgrade_bls_dir))
        shutil.rmtree(efi_info.upgrade_bls_dir)

    os.makedirs(efi_info.upgrade_bls_dir)
    api.current_logger().debug('Successfully created upgrade BLS directory: {}'.format(efi_info.upgrade_bls_dir))

    leapp_bls_entry_fullpath = os.path.join(system_bls_dir, leapp_bls_entry)
    bls_entry_dst = os.path.join(efi_info.upgrade_bls_dir, leapp_bls_entry)
    api.current_logger().debug(
        'Moving leapp\'s BLS entry ({}) into a separate BLS dir located at {}'.format(
            leapp_bls_entry, efi_info.upgrade_bls_dir
        )
    )

    shutil.move(leapp_bls_entry_fullpath, bls_entry_dst)

    # BLSDIR must be relative to grub's root device. Therefore, if /boot is a separate mountpoint
    # we need to convert blsdir=/boot/upgrade-loader into blsdir=/upgrade-loader. If there is no
    # separate root, then root=/, so rstripping('/') produces an empty string.
    # In such a case, the relative paths stays unchanged: blsdir=/boot/upgrade-loader
    grub_root_device_mp_without_trail = grub_root_device_mountpoint.rstrip('/')
    upgrade_bls_dir_rel_to_boot = efi_info.upgrade_bls_dir[len(grub_root_device_mp_without_trail):]

    # Modify leapp's grubenv to define our own BLSDIR
    try:
        run(['grub2-editenv', leapp_efi_grubenv_path, 'set', 'blsdir={}'.format(upgrade_bls_dir_rel_to_boot)])
    except CalledProcessError as error:
        details = {
            'details': 'Failed to modify upgrade grubenv to contain a custom blsdir definition. Error {}'.format(error)
        }
        raise StopActorExecutionError('Failed to set up bootloader for the upgrade.', details=details)
