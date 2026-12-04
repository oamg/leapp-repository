import os

import pytest

from leapp.libraries.actor import scanraid
from leapp.libraries.common.testutils import CurrentActorMocked, logger_mocked, produce_mocked
from leapp.libraries.stdlib import api, CalledProcessError
from leapp.models import DistributionSignedRPM, MDArray, MDConfigBitmapFile, RAIDInfo, RPM

_MDADM_RPM = RPM(
    name='mdadm',
    version='4.2',
    release='1.el9',
    epoch='0',
    packager='',
    arch='x86_64',
    pgpsig='RSA/SHA256, Mon 01 Jan 1970 00:00:00 AM -03, Key ID 199e2f91fd431d51'
)

MDADM_SCAN_WITH_ARRAY = (
    'ARRAY /dev/md0 level=raid1 num-devices=2 metadata=1.2 '
    'name=localhost.localdomain:0 UUID=c4acea6e:d56e1598:91822e3f:fb26832c\n'
)

MDADM_SCAN_WITH_TWO_ARRAYS = (
    'ARRAY /dev/md0 metadata=1.2 UUID=c4acea6e:d56e1598:91822e3f:fb26832c\n'
    'ARRAY /dev/md1 metadata=1.2 UUID=5eb8cf98:a8d13c2e:3e91b4ca:2e1ac678\n'
)

# Real output of mdadm-4.2 on RHEL 8.10 for an array with a write-intent bitmap file
MDADM_SCAN_WITH_BITMAP_FILE = (
    'ARRAY /dev/md/bmtest level=raid1 num-devices=2 metadata=1.2 bitmap=/var/tmp/mdtest/md.bitmap '
    'UUID=2991cb3d:0567c84d:ab47862f:552a51b6\n'
    '   devices=/dev/loop0,/dev/loop1\n'
    'ARRAY /dev/md0 level=raid1 num-devices=2 metadata=1.2 '
    'name=localhost.localdomain:0 UUID=c4acea6e:d56e1598:91822e3f:fb26832c\n'
    '   devices=/dev/vdb,/dev/vdc\n'
)


class RunMocked:

    def __init__(self, stdout='', raise_err=False):
        self.called = 0
        self.args = None
        self.stdout = stdout
        self.raise_err = raise_err

    def __call__(self, args, encoding=None):
        self.called += 1
        self.args = args
        if self.raise_err:
            raise CalledProcessError(
                message='A Leapp Command Error occurred.',
                command=args,
                result={'signal': None, 'exit_code': 1, 'pid': 0, 'stdout': 'fake', 'stderr': 'fake'}
            )
        assert args == scanraid.MDADM_SCAN_CMD
        return {'stdout': self.stdout}


def _mock_config(monkeypatch, files=None):
    """Mock mdadm configuration files; ``files`` maps a file path to its content."""
    files = files or {}
    monkeypatch.setattr(scanraid, '_mdadm_config_files', lambda: list(files))
    monkeypatch.setattr(scanraid, '_read_config_lines', lambda path: files[path].splitlines())


def _mock_env(monkeypatch, stdout='', config_files=None, rpms=(_MDADM_RPM,)):
    run_mocked = RunMocked(stdout=stdout)
    monkeypatch.setattr(scanraid, 'run', run_mocked)
    _mock_config(monkeypatch, config_files)
    msgs = [DistributionSignedRPM(items=list(rpms))]
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=msgs))
    monkeypatch.setattr(api, 'produce', produce_mocked())
    return run_mocked


def test_mdadm_not_installed(monkeypatch):
    run_mocked = _mock_env(monkeypatch, rpms=())

    scanraid.process()

    assert not run_mocked.called
    assert not api.produce.called


def test_mdadm_installed_with_active_arrays(monkeypatch):
    run_mocked = _mock_env(monkeypatch, stdout=MDADM_SCAN_WITH_ARRAY)

    scanraid.process()

    assert run_mocked.called == 1
    assert api.produce.called == 1
    assert len(api.produce.model_instances) == 1
    produced = api.produce.model_instances[0]
    assert isinstance(produced, RAIDInfo)
    assert produced.md_arrays == [MDArray(uuid='c4acea6e:d56e1598:91822e3f:fb26832c', device='/dev/md0')]
    assert produced.config_bitmap_files == []


def test_mdadm_installed_with_multiple_arrays(monkeypatch):
    _mock_env(monkeypatch, stdout=MDADM_SCAN_WITH_TWO_ARRAYS)

    scanraid.process()

    produced = api.produce.model_instances[0]
    assert [md_array.uuid for md_array in produced.md_arrays] == [
        'c4acea6e:d56e1598:91822e3f:fb26832c',
        '5eb8cf98:a8d13c2e:3e91b4ca:2e1ac678',
    ]


def test_mdadm_installed_no_active_arrays(monkeypatch):
    run_mocked = _mock_env(monkeypatch, stdout='')

    scanraid.process()

    assert run_mocked.called == 1
    assert not api.produce.called


def test_mdadm_installed_scan_failure(monkeypatch):
    run_mocked = RunMocked(raise_err=True)
    monkeypatch.setattr(scanraid, 'run', run_mocked)
    monkeypatch.setattr(api, 'current_logger', logger_mocked())
    _mock_config(monkeypatch)

    msgs = [DistributionSignedRPM(items=[_MDADM_RPM])]
    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked(msgs=msgs))
    monkeypatch.setattr(api, 'produce', produce_mocked())

    scanraid.process()

    assert run_mocked.called == 1
    assert not api.produce.called
    assert api.current_logger.warnmsg


def test_active_array_with_bitmap_file(monkeypatch):
    _mock_env(monkeypatch, stdout=MDADM_SCAN_WITH_BITMAP_FILE)

    scanraid.process()

    produced = api.produce.model_instances[0]
    assert produced.md_arrays == [
        MDArray(
            uuid='2991cb3d:0567c84d:ab47862f:552a51b6',
            device='/dev/md/bmtest',
            bitmap_file='/var/tmp/mdtest/md.bitmap',
        ),
        MDArray(uuid='c4acea6e:d56e1598:91822e3f:fb26832c', device='/dev/md0', bitmap_file=None),
    ]


@pytest.mark.parametrize('bitmap', ['internal', 'none', 'clustered'])
def test_active_array_with_bitmap_keyword(monkeypatch, bitmap):
    stdout = 'ARRAY /dev/md0 metadata=1.2 bitmap={} UUID=c4acea6e:d56e1598:91822e3f:fb26832c\n'.format(bitmap)
    _mock_env(monkeypatch, stdout=stdout)

    scanraid.process()

    produced = api.produce.model_instances[0]
    assert produced.md_arrays == [
        MDArray(uuid='c4acea6e:d56e1598:91822e3f:fb26832c', device='/dev/md0', bitmap_file=None)
    ]


@pytest.mark.parametrize('content,expected', [
    ('ARRAY /dev/md0 UUID=c4acea6e:d56e1598:91822e3f:fb26832c bitmap=/var/md0.bitmap\n', ['/var/md0.bitmap']),
    # continuation line
    ('ARRAY /dev/md0 UUID=c4acea6e:d56e1598:91822e3f:fb26832c\n'
     '    bitmap=/var/md0.bitmap\n', ['/var/md0.bitmap']),
    # keywords are case insensitive
    ('array /dev/md0 Bitmap=/var/md0.bitmap\n', ['/var/md0.bitmap']),
    # commented out
    ('#ARRAY /dev/md0 bitmap=/var/md0.bitmap\n', []),
    ('ARRAY /dev/md0 UUID=c4acea6e:d56e1598:91822e3f:fb26832c # bitmap=/var/md0.bitmap\n', []),
    # bitmap types, not files
    ('ARRAY /dev/md0 bitmap=internal\nARRAY /dev/md1 bitmap=none\nARRAY /dev/md2 bitmap=clustered\n', []),
    # bitmap= on a line other than ARRAY
    ('MAILADDR root\nDEVICE partitions\nCREATE bitmap=/var/md0.bitmap\n', []),
    ('ARRAY /dev/md0 bitmap=/var/md0.bitmap\nARRAY /dev/md1 bitmap=/var/md1.bitmap\n',
     ['/var/md0.bitmap', '/var/md1.bitmap']),
    ('', []),
])
def test_scan_config_bitmap_files(monkeypatch, content, expected):
    _mock_config(monkeypatch, {'/etc/mdadm.conf': content})

    bitmap_files = scanraid._scan_config_bitmap_files()

    assert [entry.bitmap_file for entry in bitmap_files] == expected
    assert all(entry.config_file == '/etc/mdadm.conf' for entry in bitmap_files)


def test_scan_config_bitmap_files_multiple_files(monkeypatch):
    _mock_config(monkeypatch, {
        '/etc/mdadm.conf': 'ARRAY /dev/md0 bitmap=/var/md0.bitmap\n',
        '/etc/mdadm.conf.d/a.conf': 'ARRAY /dev/md1 bitmap=/var/md1.bitmap\n',
    })

    assert scanraid._scan_config_bitmap_files() == [
        MDConfigBitmapFile(config_file='/etc/mdadm.conf', bitmap_file='/var/md0.bitmap'),
        MDConfigBitmapFile(config_file='/etc/mdadm.conf.d/a.conf', bitmap_file='/var/md1.bitmap'),
    ]


def test_config_bitmap_files_without_active_arrays(monkeypatch):
    _mock_env(
        monkeypatch,
        stdout='',
        config_files={'/etc/mdadm.conf': 'ARRAY /dev/md0 bitmap=/var/md0.bitmap\n'},
    )

    scanraid.process()

    assert api.produce.called == 1
    produced = api.produce.model_instances[0]
    assert produced.md_arrays == []
    assert produced.config_bitmap_files == [
        MDConfigBitmapFile(config_file='/etc/mdadm.conf', bitmap_file='/var/md0.bitmap')
    ]


def test_mdadm_config_files(monkeypatch):
    files = (
        '/etc/mdadm.conf',
        '/etc/mdadm.conf.d/a.conf',
        '/etc/mdadm.conf.d/b.conf',
        '/etc/mdadm.conf.d/c.conf.bak',
        '/etc/mdadm.conf.d/README',
    )
    directories = ('/etc/mdadm.conf.d', '/etc/mdadm.conf.d/subdir.conf')
    monkeypatch.setattr(os.path, 'isfile', lambda path: path in files)
    monkeypatch.setattr(os.path, 'isdir', lambda path: path in directories)
    monkeypatch.setattr(os, 'listdir', lambda path: ['b.conf', 'README', 'subdir.conf', 'a.conf', 'c.conf.bak'])

    assert list(scanraid._mdadm_config_files()) == [
        '/etc/mdadm.conf',
        '/etc/mdadm.conf.d/a.conf',
        '/etc/mdadm.conf.d/b.conf',
    ]


def test_mdadm_config_files_listdir_error(monkeypatch):
    def listdir_error(path):
        raise OSError('Permission denied')

    monkeypatch.setattr(os.path, 'isfile', lambda path: path == '/etc/mdadm/mdadm.conf')
    monkeypatch.setattr(os.path, 'isdir', lambda path: path == '/etc/mdadm.conf.d')
    monkeypatch.setattr(os, 'listdir', listdir_error)
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    assert list(scanraid._mdadm_config_files()) == ['/etc/mdadm/mdadm.conf']
    assert api.current_logger.warnmsg


def test_read_config_lines(tmp_path):
    config = tmp_path / 'mdadm.conf'
    config.write_text('DEVICE partitions\nARRAY /dev/md0 bitmap=/var/md0.bitmap\n')

    assert scanraid._read_config_lines(str(config)) == [
        'DEVICE partitions',
        'ARRAY /dev/md0 bitmap=/var/md0.bitmap',
    ]


def test_read_config_lines_error(monkeypatch, tmp_path):
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    assert scanraid._read_config_lines(str(tmp_path / 'missing.conf')) == []
    assert api.current_logger.warnmsg
