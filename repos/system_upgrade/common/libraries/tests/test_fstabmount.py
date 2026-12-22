import os

import pytest

from leapp.libraries.common import fstabmount
from leapp.libraries.common.testutils import CurrentActorMocked
from leapp.libraries.stdlib import api


FSTAB = """\
# comment
UUID=root / xfs defaults 0 0
UUID=boot /boot ext4 defaults 0 0
none /run tmpfs defaults,size=1G 0 0
tmpfs /run/lock tmpfs defaults 0 0
tmpfs /run/user tmpfs defaults 0 0
proc /proc proc defaults 0 0
/dev/mapper/home /home xfs defaults 0 0
"""


def test_filter_fstab_lines_drops_api_mounts():
    filtered = ''.join(fstabmount.filter_fstab_lines(FSTAB.splitlines(True)))
    assert '/run tmpfs' not in filtered
    assert '/run/lock' not in filtered
    assert '/proc' not in filtered
    assert '/boot' in filtered
    assert '/home' in filtered
    # /run/user is not an API mount we skip
    assert '/run/user' in filtered
    assert filtered.splitlines()[0].startswith('#')


def test_normalize_mountpoint():
    assert fstabmount.normalize_mountpoint('/run/') == '/run'
    assert fstabmount.normalize_mountpoint('/') == '/'


def test_write_filtered_fstab(tmp_path):
    src = tmp_path / 'fstab'
    dest = tmp_path / 'fstab.filtered'
    src.write_text(FSTAB)
    fstabmount.write_filtered_fstab(str(src), str(dest))
    text = dest.read_text()
    assert 'none /run tmpfs' not in text
    assert '/run/lock' not in text
    assert '/run/user' in text
    assert '/home' in text


def test_mount_all_excluding_api_fs_uses_t_option(monkeypatch, tmp_path):
    fstab = tmp_path / 'fstab'
    fstab.write_text(FSTAB)
    calls = []

    def fake_run(cmd, checked=True):  # pylint: disable=unused-argument
        calls.append(list(cmd))
        if cmd[:2] == ['/bin/mount', '--help']:
            return {'stdout': 'mount -T, --fstab <path>\n', 'stderr': '', 'exit_code': 0}
        return {'stdout': '', 'stderr': '', 'exit_code': 0}

    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked())
    monkeypatch.setattr(fstabmount, 'run', fake_run)

    fstabmount.mount_all_excluding_api_fs(str(fstab))

    assert any(c[:3] == ['/bin/mount', '-a', '-T'] for c in calls)
    # Ensure we did not fall back to rewriting the real fstab
    assert not any(c[:2] == ['/bin/cp', '-a'] for c in calls)


def test_mount_all_excluding_api_fs_fallback_without_t(monkeypatch, tmp_path):
    fstab = tmp_path / 'fstab'
    fstab.write_text(FSTAB)
    calls = []

    def fake_run(cmd, checked=True):  # pylint: disable=unused-argument
        calls.append(list(cmd))
        if cmd[:2] == ['/bin/mount', '--help']:
            return {'stdout': 'Usage: mount\n', 'stderr': '', 'exit_code': 0}
        if cmd[0] == '/bin/cp':
            # Simulate cp for backup/restore/filter install
            src, dest = cmd[2], cmd[3]
            with open(src, 'rb') as s, open(dest, 'wb') as d:
                d.write(s.read())
            return {'stdout': '', 'stderr': '', 'exit_code': 0}
        return {'stdout': '', 'stderr': '', 'exit_code': 0}

    monkeypatch.setattr(api, 'current_actor', CurrentActorMocked())
    monkeypatch.setattr(fstabmount, 'run', fake_run)

    fstabmount.mount_all_excluding_api_fs(str(fstab))

    assert ['/bin/mount', '-a'] in calls
    assert not any(len(c) >= 3 and c[2] == '-T' for c in calls)
    # fstab restored to original content
    assert fstab.read_text() == FSTAB
