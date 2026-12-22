import pytest

from leapp import reporting
from leapp.libraries.actor.checkuki import check_uki
from leapp.libraries.common.testutils import create_report_mocked, CurrentActorMocked
from leapp.libraries.stdlib import api
from leapp.models import DistributionSignedRPM, RPM


def _generate_rpm_with_name(name):
    return RPM(
        name=name,
        version='0.1',
        release='1.sm01',
        epoch='1',
        pgpsig='RSA/SHA256, Mon 01 Jan 1970 00:00:00 AM -03, Key ID 199e2f91fd431d51',
        packager='Red Hat, Inc. <http://bugzilla.redhat.com/bugzilla>',
        arch='noarch',
    )


@pytest.mark.parametrize('has_uki', [True, False])
def test_check_uki(monkeypatch, has_uki):
    rpms = [_generate_rpm_with_name('sed'), _generate_rpm_with_name('htop')]
    if has_uki:
        rpms.append(_generate_rpm_with_name('kernel-uki-virt'))

    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=[DistributionSignedRPM(items=rpms)]))
    monkeypatch.setattr(reporting, 'create_report', create_report_mocked())

    check_uki(_context=api)

    if has_uki:
        assert reporting.create_report.called == 1
        report = reporting.create_report.report_fields
        assert reporting.Groups.INHIBITOR in report['groups']
        assert 'Unified Kernel Image' in report['title']
        assert 'kernel-uki-virt' in report['summary']
    else:
        assert not reporting.create_report.called
