from leapp.configs.actor import livemode as livemode_config_lib
from leapp.exceptions import StopActorExecutionError
from leapp.libraries.common.config import get_env
from leapp.libraries.common.rpms import has_package
from leapp.libraries.stdlib import api
from leapp.models import InstalledRPM, LiveModeConfig

DEFAULT_SQUASHFS_PATH = '/var/lib/leapp/live-upgrade.img'


def should_scan_config():
    is_unsupported = get_env('LEAPP_UNSUPPORTED', '0') == '1'

    if not is_unsupported:
        api.current_logger().debug('Will not scan livemode config - the upgrade is not unsupported.')
        return False

    if not has_package(InstalledRPM, 'squashfs-tools'):
        # This feature is not to be used by standard users, so stopping the upgrade and providing
        # the developer a speedy feedback is OK.
        raise StopActorExecutionError(
            'The \'squashfs-tools\' is not installed',
            details={'Problem': 'The \'squashfs-tools\' is required for the live mode.'}
        )

    return True


def check_root_password_hash_file(hash_file_path):
    """
    Check that the configured root password hash file path is absolute and the file exists and is readable.

    Does nothing when the option is not set.

    :raises StopActorExecutionError: The root password hash file does not exist or is not readable.
    """
    if not hash_file_path:
        return

    if not hash_file_path.startswith('/'):
        raise StopActorExecutionError(
            'The path to the root password hash file for LiveMode must be absolute.',
            details={
                'details': f'The path {hash_file_path} is not an absolute path.',
                'hint': (
                    "Set the 'root_password_hash_file' option to an absolute path"
                    ' containing the password hash to use for the root account of'
                    ' the live upgrade image.'
                ),
            },
        )

    # TODO: the below checks are also done at the time of use in the modify_userspace_for_livemode
    # actor which occurs much later in the preupgrade stage of the upgrade (after package download),
    # let's also check here to provide early feedback
    err_msg = 'Could not set the root password for the upgrade environment.'
    try:
        with open(hash_file_path) as f:
            pwd_hash = f.read().strip()
    except OSError as err:
        raise StopActorExecutionError(
            err_msg,
            details={
                'details': f'Failed to read the password hash file {hash_file_path}: {err}'
            },
        )

    # TODO(mmatuska): This is a very basic check, but there is no straightforward way to
    # check the format
    if not pwd_hash or any(char in pwd_hash for char in (':', '\n')):
        raise StopActorExecutionError(
            err_msg,
            details={
                'details': f'The password hash file {hash_file_path} does not'
                           ' contain a single valid hash.'
            },
        )


def scan_config_and_emit_message():
    if not should_scan_config():
        return

    api.current_logger().info('Loading the livemode configuration.')
    config = api.current_actor().config[livemode_config_lib.LIVEMODE_CONFIG_SECTION]

    # Mapping from model field names to configuration fields - because we might have
    # changed some configuration field names for configuration to be more
    # comprehensible for our users.
    model_fields_to_config_options_map = {
        'url_to_load_squashfs_from': livemode_config_lib.URLToLoadSquashfsImageFrom,
        'squashfs_fullpath': livemode_config_lib.SquashfsImagePath,
        'dracut_network': livemode_config_lib.DracutNetwork,
        'setup_network_manager': livemode_config_lib.SetupNetworkManager,
        'additional_packages': livemode_config_lib.AdditionalPackages,
        'autostart_upgrade_after_reboot': livemode_config_lib.AutostartUpgradeAfterReboot,
        'setup_opensshd_with_auth_keys': livemode_config_lib.SetupOpenSSHDUsingAuthKeys,
        'setup_passwordless_root': livemode_config_lib.SetupPasswordlessRoot,
        'root_password_hash_file': livemode_config_lib.RootPasswordHashFile,
        'capture_upgrade_strace_into': livemode_config_lib.CaptureSTraceInfoInto
    }

    # Read values of model fields from user-supplied configuration according to the above mapping
    config_msg_init_kwargs = {}
    for model_field_name, config_field in model_fields_to_config_options_map.items():
        config_msg_init_kwargs[model_field_name] = config[config_field.name]

    # Some fields of the LiveModeConfig are historical and can no longer be changed by the user
    # in the config. Therefore, we just hard-code them here.
    config_msg_init_kwargs['is_enabled'] = True

    config_msg = LiveModeConfig(**config_msg_init_kwargs)
    # the check accesses the filesystem, so it runs in this (facts phase) actor
    # rather than in the check_live_mode actor
    check_root_password_hash_file(config_msg.root_password_hash_file)
    api.produce(config_msg)
