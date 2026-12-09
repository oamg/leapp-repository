import os
import sys
from collections import namedtuple
from enum import Enum

import pytest

import leapp.libraries.actor.scan_livemode_config as scan_livemode_config_lib
from leapp.exceptions import StopActorExecutionError
from leapp.libraries.common.config import architecture
from leapp.libraries.common.testutils import CurrentActorMocked, produce_mocked
from leapp.libraries.stdlib import api
from leapp.models import LiveModeConfig

try:
    import configparser
except ImportError:
    import ConfigParser as configparser


class EnablementResult(Enum):
    DO_NOTHING = 0
    RAISE = 1
    SCAN_CONFIG = 2


EnablementTestCase = namedtuple('EnablementTestCase', ('env_vars', 'arch', 'pkgs', 'result'))


@pytest.mark.parametrize(
    'case_descr',
    (
        EnablementTestCase(env_vars={'LEAPP_UNSUPPORTED': '1'},
                           arch=architecture.ARCH_X86_64, pkgs=('squashfs-tools', ),
                           result=EnablementResult.SCAN_CONFIG),
        EnablementTestCase(env_vars={'LEAPP_UNSUPPORTED': '0'},
                           arch=architecture.ARCH_X86_64, pkgs=('squashfs-tools', ),
                           result=EnablementResult.DO_NOTHING),
        EnablementTestCase(env_vars={'LEAPP_UNSUPPORTED': '1'},
                           arch=architecture.ARCH_ARM64, pkgs=('squashfs-tools', ),
                           result=EnablementResult.SCAN_CONFIG),
        EnablementTestCase(env_vars={'LEAPP_UNSUPPORTED': '1'},
                           arch=architecture.ARCH_ARM64, pkgs=tuple(),
                           result=EnablementResult.RAISE),
    )
)
def test_enablement_conditions(monkeypatch, case_descr):
    """
    Check whether scanning is performed only when enablement and system conditions are met.

    Enablement conditions:
    - LEAPP_UNSUPPORTED=1

    Not meeting enablement conditions should prevent config message from being produced.

    System requirements:
    - architecture = x86_64
    - 'squashfs-tools' package is installed

    Not meeting system requirements should raise StopActorExecutionError.
    """

    def has_package_mock(message_class, pkg_name):
        return pkg_name in case_descr.pkgs

    monkeypatch.setattr(scan_livemode_config_lib, 'has_package', has_package_mock)

    mocked_actor = CurrentActorMocked(envars=case_descr.env_vars, arch=case_descr.arch)
    monkeypatch.setattr(api, 'current_actor', mocked_actor)

    if case_descr.result == EnablementResult.RAISE:
        with pytest.raises(StopActorExecutionError):
            scan_livemode_config_lib.should_scan_config()
    else:
        should_scan = scan_livemode_config_lib.should_scan_config()

        if case_descr.result == EnablementResult.DO_NOTHING:
            assert not should_scan
        elif case_descr.result == EnablementResult.SCAN_CONFIG:
            assert should_scan


def test_config_scanning(monkeypatch, leapp_tmpdir):
    """ Test whether scanning a valid config is properly transcribed into a config message. """

    hash_file = os.path.join(leapp_tmpdir, 'pwd-hash')
    with open(hash_file, 'w') as f:
        f.write('$6$salt$hash\n')

    config = {
        'livemode': {
            'squashfs_image_path': '/var/lib/leapp/live-upgrade2.img',
            'additional_packages': ['petri-nets'],
            'autostart_upgrade_after_reboot': True,
            'setup_network_manager': True,
            'setup_passwordless_root': True,
            'dracut_network': '',
            'url_to_load_squashfs_image_from': '',
            'setup_opensshd_using_auth_keys': '/root/.ssh/authorized_keys',
            'root_password_hash_file': hash_file,
            'capture_strace_info_into': ''
        }
    }
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(config=config))
    monkeypatch.setattr(scan_livemode_config_lib, 'should_scan_config', lambda: True)
    monkeypatch.setattr(api, 'produce', produce_mocked())

    scan_livemode_config_lib.scan_config_and_emit_message()

    assert api.produce.called
    assert len(api.produce.model_instances) == 1

    produced_message = api.produce.model_instances[0]
    assert isinstance(produced_message, LiveModeConfig)

    assert produced_message.additional_packages == ['petri-nets']
    assert produced_message.squashfs_fullpath == '/var/lib/leapp/live-upgrade2.img'
    assert produced_message.setup_opensshd_with_auth_keys == '/root/.ssh/authorized_keys'
    assert produced_message.root_password_hash_file == hash_file
    assert produced_message.setup_network_manager


def test_config_scanning_no_hash_file(monkeypatch):
    """ Test that a config without the root password hash file option set is accepted. """
    config = {
        'livemode': {
            'squashfs_image_path': '/var/lib/leapp/live-upgrade2.img',
            'additional_packages': ['petri-nets'],
            'autostart_upgrade_after_reboot': True,
            'setup_network_manager': True,
            'setup_passwordless_root': True,
            'dracut_network': '',
            'url_to_load_squashfs_image_from': '',
            'setup_opensshd_using_auth_keys': '',
            'root_password_hash_file': '',
            'capture_strace_info_into': ''
        }
    }
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(config=config))
    monkeypatch.setattr(scan_livemode_config_lib, 'should_scan_config', lambda: True)
    monkeypatch.setattr(api, 'produce', produce_mocked())

    scan_livemode_config_lib.scan_config_and_emit_message()

    assert api.produce.called
    assert len(api.produce.model_instances) == 1
    assert api.produce.model_instances[0].root_password_hash_file == ''


@pytest.mark.parametrize(
    ('hash_file_content', 'should_fail'),
    (
        ('$6$salt$hash', False),
        ('\n\t $6$salt$hash \n', False),
        (None, True),
        ('', True),
        ('  \n\t ', True),
        ('$6$salt$ha:sh', True),
        ('$6$salt$hash\nanother-line', True),
    )
)
def test_root_password_hash_file_content(leapp_tmpdir, hash_file_content, should_fail):
    hash_file = os.path.join(leapp_tmpdir, 'pwd-hash')
    if hash_file_content is not None:
        with open(hash_file, 'w') as f:
            f.write(hash_file_content)

    if should_fail:
        with pytest.raises(StopActorExecutionError):
            scan_livemode_config_lib.check_root_password_hash_file(hash_file)
    else:
        scan_livemode_config_lib.check_root_password_hash_file(hash_file)


@pytest.mark.parametrize(
    ('hash_file_kind', 'should_fail'),
    (
        ('unset', False),
        ('relative', True),
        ('directory', True),
    )
)
def test_root_password_hash_file_path(monkeypatch, leapp_tmpdir, hash_file_kind, should_fail):
    # a valid hash file in the working directory, so a relative path can fail only on not being absolute
    monkeypatch.chdir(leapp_tmpdir)
    with open(os.path.join(leapp_tmpdir, 'pwd-hash'), 'w') as f:
        f.write('$6$salt$hash\n')
    os.mkdir(os.path.join(leapp_tmpdir, 'pwd-hash-dir'))

    hash_file_paths = {
        'unset': '',
        'relative': 'pwd-hash',
        'directory': os.path.join(leapp_tmpdir, 'pwd-hash-dir'),
    }
    hash_file_path = hash_file_paths[hash_file_kind]

    if should_fail:
        with pytest.raises(StopActorExecutionError):
            scan_livemode_config_lib.check_root_password_hash_file(hash_file_path)
    else:
        scan_livemode_config_lib.check_root_password_hash_file(hash_file_path)
