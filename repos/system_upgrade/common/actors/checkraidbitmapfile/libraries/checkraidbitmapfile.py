from leapp import reporting
from leapp.libraries.common.config.version import (
    get_major_version,
    get_source_version,
    get_target_version,
    matches_version
)
from leapp.libraries.stdlib import api, format_list
from leapp.models import RAIDInfo


def _supports_bitmap_file(version):
    # mdadm >= 4.4 (RHEL 9.7+, RHEL 10.1+) does not support write-intent bitmap files
    if get_major_version(version) == '10':
        return matches_version(['< 10.1'], version)
    return matches_version(['< 9.7'], version)


def _format_active_array(md_array):
    if md_array.device:
        return 'active array {} (UUID {}): {}'.format(md_array.device, md_array.uuid, md_array.bitmap_file)
    return 'active array {}: {}'.format(md_array.uuid, md_array.bitmap_file)


def _report_bitmap_files(active, configured):
    lines = [_format_active_array(md_array) for md_array in active]
    lines.extend('mdadm configuration {}: {}'.format(entry.config_file, entry.bitmap_file) for entry in configured)

    summary = (
        'The following write-intent bitmap files are used by mdadm software RAID on this system:{files}\n\n'
        'mdadm on the target system does not support write-intent bitmap files.'
        ' The bitmap= option with a file path on ARRAY lines in the mdadm configuration is silently ignored'
        ' and the arrays are assembled without any write-intent bitmap. Assembling an array manually with'
        ' "mdadm --assemble --bitmap=<file>" fails.'
        'The arrays remain functional. However, after a disk is replaced or re-added, the whole array is'
        ' resynchronized instead of only the regions changed in the meantime, which can take a long time'
        ' and degrade performance.'
    ).format(files=format_list(lines))

    hint = (
        'Before the upgrade, switch each affected array to an internal write-intent bitmap.'
        ' First, remove the bitmap= option with a file path from ARRAY lines in the mdadm configuration.'
        ' If the array is assembled in the initramfs (e.g. it holds the root'
        ' file system), also regenerate the initramfs ("dracut -f").'
        ' Then run "mdadm --grow --bitmap=none <md device>"'
        ' followed by "mdadm --grow --bitmap=internal <md device>". Also update any scripts which pass'
        ' "--bitmap=<file>" to mdadm. The bitmap file can be removed afterwards.'
    )

    reporting.create_report([
        reporting.Title('MD RAID write-intent bitmap files are not supported on the target system'),
        reporting.Summary(summary),
        reporting.Severity(reporting.Severity.MEDIUM),
        reporting.Groups([reporting.Groups.FILESYSTEM]),
        reporting.Remediation(hint=hint),
        reporting.RelatedResource('package', 'mdadm'),
    ])


def process():
    raid_info = next(api.consume(RAIDInfo), None)
    if not raid_info:
        return

    active = [md_array for md_array in raid_info.md_arrays if md_array.bitmap_file]
    configured = raid_info.config_bitmap_files
    if not active and not configured:
        return

    source_version = get_source_version()
    target_version = get_target_version()
    if not _supports_bitmap_file(source_version) or _supports_bitmap_file(target_version):
        api.current_logger().debug(
            'Write-intent bitmap files are in use, but the upgrade from %s to %s does not remove their support.',
            source_version, target_version
        )
        return

    _report_bitmap_files(active, configured)
