import os
import tempfile

from leapp.libraries.stdlib import api, CalledProcessError, run

# Pseudo/API filesystem mountpoints managed by systemd/kernel. Remounting these
# with `mount -a` during the upgrade (e.g. a custom tmpfs /run entry in fstab)
# stacks a fresh empty filesystem over the live mount and breaks the upgrade
# environment (systemd-nspawn expects /run/systemd and friends).
# See RHEL-93148.
API_FS_MOUNTPOINTS = frozenset([
    '/dev/shm',
    '/dev/pts',
    '/dev/mqueue',
    '/dev/hugepages',
    '/proc',
    '/sys',
    '/sys/fs/cgroup',
    '/sys/fs/selinux',
    '/sys/kernel/debug',
    '/sys/kernel/security',
    '/run',
    '/run/lock',
])


def normalize_mountpoint(path):
    """Normalize an fstab mountpoint for comparison."""
    if path != '/':
        return path.rstrip('/')
    return path


def filter_fstab_lines(lines, skip_mountpoints=None):
    """
    Yield fstab lines, dropping entries whose mountpoint is in skip_mountpoints.

    Comments and blank lines are preserved. Malformed lines are kept as-is.
    """
    skip = skip_mountpoints if skip_mountpoints is not None else API_FS_MOUNTPOINTS
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            yield line
            continue
        parts = stripped.split()
        if len(parts) < 2:
            yield line
            continue
        if normalize_mountpoint(parts[1]) in skip:
            continue
        yield line


def write_filtered_fstab(src_path, dest_path, skip_mountpoints=None):
    """Write dest_path as src_path with API filesystem mounts removed."""
    with open(src_path, 'r') as src:
        filtered = list(filter_fstab_lines(src, skip_mountpoints=skip_mountpoints))
    with open(dest_path, 'w') as dest:
        for line in filtered:
            if not line.endswith('\n'):
                line = '{}\n'.format(line)
            dest.write(line)


def _mount_supports_fstab_file_option():
    """Return True if mount(8) supports -T/--fstab (util-linux >= 2.25)."""
    try:
        result = run(['/bin/mount', '--help'], checked=False)
    except CalledProcessError:
        return False
    help_text = '{} {}'.format(result.get('stdout', ''), result.get('stderr', ''))
    return '--fstab' in help_text or ' -T,' in help_text or ' -T ' in help_text


def _run_mount_a(mount_args):
    """Execute mount -a (...); log and ignore failures like existing callers."""
    try:
        run(mount_args)
    except CalledProcessError as err:
        # Every mount that is not marked with 'nofail' should already be mounted
        # when this runs, so mount -a can fail only on corrupted nofail devices.
        api.current_logger().warning(
            'Failed to execute `{}` with the following error: {}.'.format(
                ' '.join(mount_args), err
            )
        )


def mount_all_excluding_api_fs(fstab_path='/etc/fstab'):
    """
    Run ``mount -a`` while skipping API/pseudo filesystem mountpoints.

    Uses ``mount -a -T <filtered-fstab>`` when available. Falls back to a
    temporary rewrite of ``fstab_path`` on older util-linux (e.g. RHEL 7)
    that does not support ``-T``/``--fstab``.
    """
    if not os.path.isfile(fstab_path):
        api.current_logger().debug(
            'No fstab at %s; skipping mount -a', fstab_path
        )
        return

    tmp_fd, tmp_path = tempfile.mkstemp(prefix='leapp-fstab-', text=True)
    os.close(tmp_fd)
    backup_path = None
    try:
        write_filtered_fstab(fstab_path, tmp_path)

        if _mount_supports_fstab_file_option():
            _run_mount_a(['/bin/mount', '-a', '-T', tmp_path])
            return

        # Fallback for util-linux without -T: briefly rewrite fstab in place.
        backup_path = '{}.leapp_mounta_backup'.format(fstab_path)
        run(['/bin/cp', '-a', fstab_path, backup_path])
        run(['/bin/cp', '-a', tmp_path, fstab_path])
        _run_mount_a(['/bin/mount', '-a'])
    finally:
        if backup_path and os.path.exists(backup_path):
            try:
                run(['/bin/cp', '-a', backup_path, fstab_path])
                os.unlink(backup_path)
            except (OSError, CalledProcessError) as restore_err:
                api.current_logger().error(
                    'Failed to restore %s from backup: %s', fstab_path, restore_err
                )
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
