import pytest

from leapp import reporting
from leapp.libraries.actor import checkraidbitmapfile
from leapp.libraries.common.testutils import create_report_mocked, CurrentActorMocked, logger_mocked
from leapp.libraries.stdlib import api
from leapp.models import MDArray, MDConfigBitmapFile, RAIDInfo

UUID_FILE = 'd905cf74:bb900ef2:b619233e:4044fc37'
UUID_INTERNAL = 'c4acea6e:d56e1598:91822e3f:fb26832c'
DEVICE_FILE = '/dev/md/bitmapfile'
DEVICE_INTERNAL = '/dev/md/internal'
CONFIG_FILE = '/etc/mdadm.conf.d/arrays.conf'


def _raid_info(has_active_array_with_bitmap=True, config_contains_bitmap=True):
    md_arrays = [MDArray(uuid=UUID_INTERNAL, device=DEVICE_INTERNAL)]
    if has_active_array_with_bitmap:
        md_arrays.append(MDArray(uuid=UUID_FILE, device=DEVICE_FILE, bitmap_file='/var/md0.bitmap'))
    config_bitmap_files = []
    if config_contains_bitmap:
        config_bitmap_files.append(MDConfigBitmapFile(config_file=CONFIG_FILE, bitmap_file='/var/md1.bitmap'))
    return RAIDInfo(md_arrays=md_arrays, config_bitmap_files=config_bitmap_files)


def _mock_env(monkeypatch, msgs, **actor_kwargs):
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=msgs, **actor_kwargs))
    monkeypatch.setattr(api, 'current_logger', logger_mocked())
    monkeypatch.setattr(reporting, 'create_report', create_report_mocked())


@pytest.mark.parametrize('src_ver,dst_ver,expected', [
    ('8.10', '9.6', False),
    ('8.10', '9.7', True),
    ('8.10', '9.8', True),
    ('9.6', '10.0', False),
    ('9.6', '10.1', True),
    ('9.6', '10.2', True),
    ('9.8', '10.2', False),
])
def test_version_gate(monkeypatch, src_ver, dst_ver, expected):
    _mock_env(monkeypatch, [_raid_info()], src_ver=src_ver, dst_ver=dst_ver)

    checkraidbitmapfile.process()

    assert bool(reporting.create_report.called) == expected


@pytest.mark.parametrize('src_ver,dst_ver,virtual_src,virtual_dst,expected', [
    ('8', '9', '8.10', '9.8', True),
    ('9', '10', '9.8', '10.2', False),
])
def test_version_gate_centos(monkeypatch, src_ver, dst_ver, virtual_src, virtual_dst, expected):
    _mock_env(
        monkeypatch,
        [_raid_info()],
        src_ver=src_ver,
        dst_ver=dst_ver,
        virtual_source_version=virtual_src,
        virtual_target_version=virtual_dst,
        release_id='centos',
    )

    checkraidbitmapfile.process()

    assert bool(reporting.create_report.called) == expected


@pytest.mark.parametrize('active,configured,expected_paths,unexpected_paths', [
    (
        True, True,
        ['/var/md0.bitmap', DEVICE_FILE, UUID_FILE, '/var/md1.bitmap', CONFIG_FILE],
        [DEVICE_INTERNAL, UUID_INTERNAL],
    ),
    (
        True, False,
        ['/var/md0.bitmap', DEVICE_FILE, UUID_FILE],
        ['/var/md1.bitmap', CONFIG_FILE, DEVICE_INTERNAL, UUID_INTERNAL],
    ),
    (
        False, True,
        ['/var/md1.bitmap', CONFIG_FILE],
        ['/var/md0.bitmap', DEVICE_FILE, UUID_FILE, DEVICE_INTERNAL, UUID_INTERNAL],
    ),
])
def test_report(monkeypatch, active, configured, expected_paths, unexpected_paths):
    _mock_env(
        monkeypatch,
        [_raid_info(has_active_array_with_bitmap=active, config_contains_bitmap=configured)],
        src_ver='8.10',
        dst_ver='9.8',
    )

    checkraidbitmapfile.process()

    assert reporting.create_report.called == 1
    report = reporting.create_report.report_fields
    assert report['severity'] == reporting.Severity.MEDIUM
    assert reporting.Groups.INHIBITOR not in report['groups']
    assert reporting.Groups.FILESYSTEM in report['groups']
    for path in expected_paths:
        assert path in report['summary']
    for path in unexpected_paths:
        assert path not in report['summary']


def test_no_bitmap_files(monkeypatch):
    _mock_env(
        monkeypatch,
        [_raid_info(has_active_array_with_bitmap=False, config_contains_bitmap=False)],
        src_ver='8.10',
        dst_ver='9.8',
    )

    checkraidbitmapfile.process()

    assert not reporting.create_report.called


def test_no_raid_info(monkeypatch):
    _mock_env(monkeypatch, [], src_ver='8.10', dst_ver='9.8')

    checkraidbitmapfile.process()

    assert not reporting.create_report.called
