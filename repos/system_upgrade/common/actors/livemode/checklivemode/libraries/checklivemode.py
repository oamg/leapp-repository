from leapp import reporting
from leapp.exceptions import StopActorExecutionError
from leapp.libraries.stdlib import api
from leapp.models import LiveModeConfig


def check_live_mode_config(livemode):
    """
    Check the livemode configuration for conflicting options.

    :raises StopActorExecutionError: The livemode configuration contains conflicting options.
    """
    if livemode.setup_passwordless_root and livemode.root_password_hash_file:
        raise StopActorExecutionError(
            'The LiveMode configuration contains conflicting options.',
            details={
                'details': (
                    'The setup_passwordless_root and root_password_hash_file options'
                    ' cannot be used together.'
                ),
                'hint': (
                    "Disable the 'setup_passwordless_root' option or unset the"
                    " 'root_password_hash_file' option. Use 'setup_passwordless_root'"
                    " only after carefully considering the security implications."
                ),
            },
        )


def report_live_mode_requirements(livemode):
    storage_part = (
        'The Live Upgrade Mode requires at least 2 GB of additional space '
        'in the partition that hosts /var/lib/leapp in order to create '
        'the squashfs image.'
    )
    memory_part = (
        'During the "reboot phase", the squashfs image will be pulled over '
        'the network into memory. The recommended memory for this mode is '
        'at least 4 GB.'
    )

    summary = storage_part
    if livemode.url_to_load_squashfs_from:
        summary = f'{storage_part} {memory_part}'
    reporting.create_report([
        reporting.Title('Live Upgrade Mode enabled'),
        reporting.Summary(summary),
        reporting.Severity(reporting.Severity.HIGH),
        reporting.Groups([reporting.Groups.BOOT]),
        reporting.RelatedResource('file', '/etc/leapp/files/devel-livemode.ini')
    ])


def check_live_mode():
    livemode = next(api.consume(LiveModeConfig), None)
    if not livemode or not livemode.is_enabled:
        return

    # produce the main report informing that livemode is enabled regardless of problems in
    # the config
    report_live_mode_requirements(livemode)
    check_live_mode_config(livemode)
