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
