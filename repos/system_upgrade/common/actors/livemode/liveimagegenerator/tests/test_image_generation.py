import collections
import os
import shutil

import pytest

from leapp.exceptions import StopActorExecutionError
from leapp.libraries.actor import liveimagegenerator as live_image_generator_lib
from leapp.libraries.common import mounting
from leapp.libraries.common.testutils import CurrentActorMocked, produce_mocked
from leapp.libraries.stdlib import api, CalledProcessError
from leapp.models import LiveModeArtifacts, LiveModeConfig, TargetUserSpaceInfo


def _get_current_umask():
    current_umask = os.umask(0)
    os.umask(current_umask)
    return current_umask


def _make_build_setup(tmpdir):
    userspace_dir = os.path.join(tmpdir, 'userspace')
    os.mkdir(userspace_dir)
    userspace_info = TargetUserSpaceInfo(
        path=userspace_dir, scratch='<scratch>', mounts='<mounts>'
    )

    image_dir = os.path.join(tmpdir, 'image-dir')
    os.mkdir(image_dir)
    image_path = os.path.join(image_dir, 'live-upgrade.img')

    livemode_config = LiveModeConfig(is_enabled=True, squashfs_fullpath=image_path)
    return livemode_config, userspace_info, image_dir, image_path


def _mksquashfs_run_mock(observations):
    """
    Create a mock of the mksquashfs execution to be used by build_squashfs tests.
    """
    def run_mock(command):
        build_dir = os.path.dirname(command[2])
        observations['mksquashfs_command'] = list(command)
        observations['build_dir'] = build_dir
        observations['build_dir_perms'] = os.stat(build_dir).st_mode & 0o777
        observations['umask_during_build'] = _get_current_umask()

        with open(command[2], 'w') as image_file:
            image_file.write('new.img')
        # default perms of an image created by mksquashfs are 0o644
        os.chmod(command[2], 0o644)

    return run_mock


def test_squashfs_creation(monkeypatch, leapp_tmpdir):
    """
    Test whether the squashfs image is built soundly and securely.

    The image is expected to be:
    1) built inside a private build subdirectory in the configured image
       location, with a restrictive umask in effect during the build
    2) restricted to be accessible by its owner only before it is moved
       to its destination
    3) moved to the configured destination
    4) the umask in effect before the build is restored afterwards
    """
    livemode_config, userspace_info, image_dir, image_path = _make_build_setup(leapp_tmpdir)

    # an already existing image is expected to be replaced
    with open(image_path, 'w') as image_file:
        image_file.write('old.img')

    original_umask = _get_current_umask()
    observations = {}
    monkeypatch.setattr(live_image_generator_lib, 'run', _mksquashfs_run_mock(observations))

    result = live_image_generator_lib.build_squashfs(livemode_config, userspace_info)

    # the image has been built inside a private build directory next to its destination
    build_dir = observations['build_dir']
    assert os.path.dirname(build_dir) == image_dir
    assert os.path.basename(build_dir).startswith('leapp-livemode-')
    assert observations['build_dir_perms'] == 0o700
    assert observations['mksquashfs_command'][:2] == ['mksquashfs', userspace_info.path]
    assert observations['mksquashfs_command'][2] == os.path.join(build_dir, 'live-upgrade.img')

    # restrictive umask has been in effect during the build and restored afterwards
    assert observations['umask_during_build'] == 0o177
    assert _get_current_umask() == original_umask

    # the new image has been moved to destination with owner-only access rights
    assert result == image_path
    with open(image_path) as image_file:
        assert image_file.read() == 'new.img'
    image_stat = os.stat(image_path)
    assert image_stat.st_uid == os.geteuid()
    assert image_stat.st_mode & 0o777 == 0o600

    # no build directory is left behind
    assert os.listdir(image_dir) == ['live-upgrade.img']


def test_squashfs_creation_failure(monkeypatch, leapp_tmpdir):
    """
    Test that a failed image build stops the upgrade, restores the umask and
    leaves no build directory behind.

    Note that the already existing image is removed before the new one is built,
    so a failed build leaves the destination without any image.
    """
    livemode_config, userspace_info, image_dir, image_path = _make_build_setup(leapp_tmpdir)
    with open(image_path, 'w') as image_file:
        image_file.write('old.img')

    original_umask = _get_current_umask()

    def run_mock(command):
        raise CalledProcessError('mksquashfs failed', command, {})

    monkeypatch.setattr(live_image_generator_lib, 'run', run_mock)

    with pytest.raises(StopActorExecutionError):
        live_image_generator_lib.build_squashfs(livemode_config, userspace_info)

    # the already existing image has been removed before the build started
    assert not os.path.exists(image_path)
    # the umask has been restored and no build directory is left behind
    assert _get_current_umask() == original_umask
    assert os.listdir(image_dir) == []


def test_insecure_image_is_not_moved(monkeypatch, leapp_tmpdir):
    """
    Test that the image is not moved to its destination when it cannot be
    restricted to be accessible by its owner only.
    """
    livemode_config, userspace_info, image_dir, image_path = _make_build_setup(leapp_tmpdir)

    # the real chmod is captured before os.chmod gets mocked below
    real_chmod = os.chmod

    def run_mock(command):
        # mksquashfs may create the image with permissive access rights
        with open(command[2], 'w') as image_file:
            image_file.write('new.img')
        real_chmod(command[2], 0o644)

    monkeypatch.setattr(live_image_generator_lib, 'run', run_mock)
    # simulate the restriction of the image access rights not being applied
    monkeypatch.setattr(os, 'chmod', lambda path, mode: None)

    with pytest.raises(StopActorExecutionError):
        live_image_generator_lib.build_squashfs(livemode_config, userspace_info)

    # the insecure image has not been moved to the destination and no build directory is left behind
    assert not os.path.exists(image_path)
    assert os.listdir(image_dir) == []


def test_move_failure_when_destination_cannot_be_replaced(monkeypatch, leapp_tmpdir):
    """
    Test that the upgrade is stopped when the new image cannot be moved
    to its destination, e.g. when the configured destination is a directory.
    """
    livemode_config, userspace_info, image_dir, image_path = _make_build_setup(leapp_tmpdir)

    # the image destination is a directory - it can be neither removed nor replaced
    # by the image file
    os.mkdir(image_path)

    observations = {}
    monkeypatch.setattr(live_image_generator_lib, 'run', _mksquashfs_run_mock(observations))

    with pytest.raises(StopActorExecutionError):
        live_image_generator_lib.build_squashfs(livemode_config, userspace_info)

    # the build has been performed (despite the destination not being removable),
    # but the image could not be moved to the destination and no build directory is left behind
    assert os.path.isdir(image_path)
    assert os.listdir(image_dir) == ['live-upgrade.img']


def test_existing_image_removal_failure_is_not_fatal(leapp_tmpdir, monkeypatch):
    """
    Test that the image is still built and moved to its destination even when the already
    existing image cannot be removed.
    """
    # leapp_tmpdir is requested before monkeypatch so that the mocked os.unlink
    # is restored before the temporary directory (which is removed using
    # os.unlink during its cleanup) is torn down
    livemode_config, userspace_info, image_dir, image_path = _make_build_setup(leapp_tmpdir)

    with open(image_path, 'w') as image_file:
        image_file.write('old.img')

    observations = {}
    monkeypatch.setattr(live_image_generator_lib, 'run', _mksquashfs_run_mock(observations))

    def unlink_mock(path):
        raise OSError('Permission denied')

    monkeypatch.setattr(os, 'unlink', unlink_mock)

    result = live_image_generator_lib.build_squashfs(livemode_config, userspace_info)

    # the new image has been built and moved to its destination with owner-only access rights
    assert result == image_path
    with open(image_path) as image_file:
        assert image_file.read() == 'new.img'
    assert os.stat(image_path).st_mode & 0o777 == 0o600

    # no build directory is left behind
    assert os.listdir(image_dir) == ['live-upgrade.img']


def test_build_directory_creation_failure(leapp_tmpdir):
    """
    Test that the upgrade is stopped when the build directory cannot be created,
    e.g. when the configured image directory does not exist.
    """
    userspace_dir = os.path.join(leapp_tmpdir, 'userspace')
    os.mkdir(userspace_dir)
    userspace_info = TargetUserSpaceInfo(path=userspace_dir, scratch='<scratch>', mounts='<mounts>')

    image_path = os.path.join(leapp_tmpdir, 'nonexistent-dir', 'live-upgrade.img')
    livemode_config = LiveModeConfig(is_enabled=True, squashfs_fullpath=image_path)

    with pytest.raises(StopActorExecutionError):
        live_image_generator_lib.build_squashfs(livemode_config, userspace_info)


def test_existing_symlink_destination_is_replaced(monkeypatch, leapp_tmpdir):
    """
    Test that a symlink at the image destination does not cause writing through
    the symlink - the symlink itself is replaced by the new image.
    """
    livemode_config, userspace_info, image_dir, image_path = _make_build_setup(leapp_tmpdir)

    symlink_target = os.path.join(leapp_tmpdir, 'symlink-target')
    with open(symlink_target, 'w') as target_file:
        target_file.write('target-content')
    os.symlink(symlink_target, image_path)

    observations = {}
    monkeypatch.setattr(live_image_generator_lib, 'run', _mksquashfs_run_mock(observations))

    result = live_image_generator_lib.build_squashfs(livemode_config, userspace_info)

    # the symlink has been replaced by the new image, its target has not been modified
    assert result == image_path
    assert not os.path.islink(image_path)
    with open(image_path) as image_file:
        assert image_file.read() == 'new.img'

    assert os.stat(image_path).st_mode & 0o777 == 0o600
    with open(symlink_target) as target_file:
        assert target_file.read() == 'target-content'

    # no build directory is left behind
    assert os.listdir(image_dir) == ['live-upgrade.img']


def test_userspace_lightening(monkeypatch):

    removed_trees = []

    def rmtree_mock(path):
        removed_trees.append(path)

    monkeypatch.setattr(shutil, 'rmtree', rmtree_mock)

    _ContextMock = collections.namedtuple('ContextMock', ('base_dir'))
    context_mock = _ContextMock(base_dir='/USERSPACE')

    live_image_generator_lib.lighten_target_userpace(context_mock)

    assert removed_trees == ['/USERSPACE/artifacts', '/USERSPACE/boot']


@pytest.mark.parametrize(
    ('livemode_config', 'should_produce'),
    (
        (LiveModeConfig(is_enabled=True, squashfs_fullpath='/squashfs'), True),
        (LiveModeConfig(is_enabled=False, squashfs_fullpath='/squashfs'), False),
        (None, False),
    )
)
def test_generate_live_image_if_enabled(monkeypatch, livemode_config, should_produce):
    userspace_info = TargetUserSpaceInfo(path='/USERSPACE', scratch='/SCRATCH', mounts='/MOUNTS')
    messages = [livemode_config, userspace_info] if livemode_config else [userspace_info]
    actor_mock = CurrentActorMocked(msgs=messages)
    monkeypatch.setattr(api, 'current_actor', actor_mock)

    class NspawnMock:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self, *args, **kwargs):
            pass

        def __exit__(self, *args, **kwargs):
            pass

    def build_squashfs_image_mock(livemode_config, userspace_info, *args, **kwargs):
        return '/squashfs'

    monkeypatch.setattr(mounting, 'NspawnActions', NspawnMock)
    monkeypatch.setattr(live_image_generator_lib, 'lighten_target_userpace', lambda context: None)
    monkeypatch.setattr(live_image_generator_lib, 'build_squashfs', build_squashfs_image_mock)
    monkeypatch.setattr(api, 'produce', produce_mocked())

    live_image_generator_lib.generate_live_image_if_enabled()

    if should_produce:
        assert api.produce.called
        assert len(api.produce.model_instances) == 1
        artifacts = api.produce.model_instances[0]
        assert isinstance(artifacts, LiveModeArtifacts)
        assert artifacts.squashfs_path == '/squashfs'
    else:
        assert not api.produce.called
