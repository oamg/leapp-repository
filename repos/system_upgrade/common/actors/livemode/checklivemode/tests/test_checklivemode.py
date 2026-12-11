import pytest

from leapp import reporting
from leapp.exceptions import StopActorExecutionError
from leapp.libraries.actor import checklivemode as check_livemode_lib
from leapp.libraries.common.testutils import create_report_mocked, CurrentActorMocked
from leapp.libraries.stdlib import api
from leapp.models import LiveModeConfig


@pytest.mark.parametrize(
    ('livemode_config', 'should_report'),
    (
        (
            LiveModeConfig(
                is_enabled=True,
                squashfs_fullpath='path',
                root_password_hash_file='/hash-file',
            ),
            True,
        ),
        (LiveModeConfig(is_enabled=False, squashfs_fullpath='path'), False),
        (None, False),
    ),
)
def test_report_livemode_requirements(monkeypatch, livemode_config, should_report):
    messages = [livemode_config] if livemode_config else []
    mocked_actor = CurrentActorMocked(msgs=messages)
    monkeypatch.setattr(api, 'current_actor', mocked_actor)

    monkeypatch.setattr(reporting, 'create_report', create_report_mocked())
    monkeypatch.setattr(check_livemode_lib, 'check_root_password_hash_file', lambda livemode: None)

    check_livemode_lib.check_live_mode()

    if should_report:
        assert reporting.create_report.called == 1
    else:
        assert reporting.create_report.called == 0


@pytest.mark.parametrize(
    ('setup_passwordless_root', 'root_password_hash_file', 'should_fail', 'should_inhibit'),
    (
        (True, '/hash-file', True, False),
        (True, '', False, False),
        (False, '/hash-file', False, False),
        (False, '', False, True),
    )
)
def test_password_options(monkeypatch, setup_passwordless_root, root_password_hash_file,
                          should_fail, should_inhibit):
    livemode_config = LiveModeConfig(
        is_enabled=True,
        squashfs_fullpath='path',
        setup_passwordless_root=setup_passwordless_root,
        root_password_hash_file=root_password_hash_file,
    )
    mocked_actor = CurrentActorMocked(msgs=[livemode_config])
    monkeypatch.setattr(api, 'current_actor', mocked_actor)

    monkeypatch.setattr(reporting, 'create_report', create_report_mocked())
    monkeypatch.setattr(check_livemode_lib, 'check_root_password_hash_file', lambda livemode: None)

    if should_fail:
        with pytest.raises(StopActorExecutionError):
            check_livemode_lib.check_live_mode()
    else:
        check_livemode_lib.check_live_mode()

    # the main report informing that livemode is enabled should be produced
    # regardless of problems in the config
    assert reporting.create_report.called == 1 + int(should_inhibit)
    reports = reporting.create_report.reports
    assert (
        any(reporting.Groups.INHIBITOR in report['groups'] for report in reports)
        == should_inhibit
    )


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
def test_root_password_hash_file_content(tmp_path, hash_file_content, should_fail):
    hash_file = tmp_path / 'pwd-hash'
    if hash_file_content is not None:
        hash_file.write_text(hash_file_content)

    livemode_config = LiveModeConfig(
        is_enabled=True,
        squashfs_fullpath='path',
        root_password_hash_file=str(hash_file),
    )

    if should_fail:
        with pytest.raises(StopActorExecutionError):
            check_livemode_lib.check_root_password_hash_file(livemode_config)
    else:
        check_livemode_lib.check_root_password_hash_file(livemode_config)


@pytest.mark.parametrize(
    ('hash_file_kind', 'should_fail'),
    (
        ('unset', False),
        ('relative', True),
        ('directory', True),
    )
)
def test_root_password_hash_file_path(monkeypatch, tmp_path, hash_file_kind, should_fail):
    # a valid hash file in the working directory, so a relative path can fail only on not being absolute
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'pwd-hash').write_text('$6$salt$hash\n')
    (tmp_path / 'pwd-hash-dir').mkdir()

    hash_file_paths = {
        'unset': '',
        'relative': 'pwd-hash',
        'directory': str(tmp_path / 'pwd-hash-dir'),
    }
    livemode_config = LiveModeConfig(
        is_enabled=True,
        squashfs_fullpath='path',
        root_password_hash_file=hash_file_paths[hash_file_kind],
    )

    if should_fail:
        with pytest.raises(StopActorExecutionError):
            check_livemode_lib.check_root_password_hash_file(livemode_config)
    else:
        check_livemode_lib.check_root_password_hash_file(livemode_config)
