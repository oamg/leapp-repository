from leapp import reporting
from leapp.exceptions import StopActorExecutionError
from leapp.libraries.stdlib import api
from leapp.models import LiveModeConfig


def check_password_options(livemode):
    """
    Check that the livemode configuration specifies a root login method for the upgrade image.

    :raises StopActorExecutionError: The password-related livemode options conflict.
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

    if not livemode.setup_passwordless_root and not livemode.root_password_hash_file:
        reporting.create_report([
            reporting.Title('No root login method configured for LiveMode'),
            reporting.Summary(
                'The root account of the live upgrade image has a locked password by default.'
                ' A login method must be configured to ensure the image can be logged into.'
            ),
            reporting.Severity(reporting.Severity.HIGH),
            reporting.Groups([reporting.Groups.INHIBITOR]),
            reporting.Remediation(
                hint=(
                    "Set the 'root_password_hash_file' option to a file containing the password"
                    ' hash to use for the root account of the live upgrade image. Alternatively,'
                    " enable the 'setup_passwordless_root' option after carefully considering"
                    ' the security implications.'
                )
            ),
        ])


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
        reporting.Groups([reporting.Groups.BOOT, reporting.Groups.UPGRADE_PROCESS]),
    ])


def check_live_mode():
    livemode = next(api.consume(LiveModeConfig), None)
    if not livemode or not livemode.is_enabled:
        return

    # produce the main report informing that livemode is enabled regardless of problems in
    # the config
    report_live_mode_requirements(livemode)
    check_password_options(livemode)
