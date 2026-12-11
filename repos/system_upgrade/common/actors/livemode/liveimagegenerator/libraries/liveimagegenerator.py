import os
import os.path
import shutil
import tempfile

from leapp.exceptions import StopActorExecutionError
from leapp.libraries.common import mounting
from leapp.libraries.stdlib import api, CalledProcessError, run
from leapp.models import LiveModeArtifacts, LiveModeConfig, TargetUserSpaceInfo


def lighten_target_userpace(context):
    """
    Remove unneeded files from the target userspace.
    """

    userspace_trees_to_prune = ['artifacts', 'boot']

    for tree_to_prune in userspace_trees_to_prune:
        tree_full_path = os.path.join(context.base_dir, tree_to_prune)
        try:
            shutil.rmtree(tree_full_path)
        except OSError as error:
            api.current_logger().warning('Failed to remove /%s directory from the live image. Full error: %s',
                                         tree_to_prune, error)


def build_squashfs(livemode_config, userspace_info, paths_to_exclude=None):
    """
    Generate the live rootfs image based on the target userspace

    The image is built inside a private build directory and moved to its
    configured location only after it has been verified to be accessible by its
    owner only.

    :raises StopActorExecutionError: The image could not be built, restricted or moved.
    """
    target_userspace_fullpath = userspace_info.path
    squashfs_fullpath = livemode_config.squashfs_fullpath

    if not paths_to_exclude:
        paths_to_exclude = []

    api.current_logger().info(
        'Building the squashfs image %s from target userspace located at %s with excludes: %s',
        squashfs_fullpath,
        target_userspace_fullpath,
        ', '.join(paths_to_exclude),
    )

    try:
        if os.path.exists(squashfs_fullpath):
            os.unlink(squashfs_fullpath)
    except OSError as err:
        api.current_logger().warning(
            'Failed to remove already existing %s. Full error: %s', squashfs_fullpath, err
        )

    image_dir = os.path.dirname(squashfs_fullpath)
    try:
        build_dir = tempfile.mkdtemp(prefix='leapp-livemode-', dir=image_dir)
    except OSError as err:
        raise StopActorExecutionError(
            'Cannot create the build directory for the live image.',
            details={
                'details': f'Failed to create a build directory in {image_dir}: {err}'
            },
        )

    api.current_logger().debug('Building the live image in the build directory %s', build_dir)
    built_image_fullpath = os.path.join(build_dir, os.path.basename(squashfs_fullpath))

    mksquashfs_command = ['mksquashfs', target_userspace_fullpath, built_image_fullpath]
    if paths_to_exclude:
        mksquashfs_command.append('-e')
        mksquashfs_command.extend(paths_to_exclude)

    try:
        # leapp.stdlib.run does not have a way to set umask
        current_umask = os.umask(0o177)
        try:
            run(mksquashfs_command)
        except CalledProcessError as err:
            raise StopActorExecutionError(
                'Cannot pack the target userspace into a squash image.',
                details={
                    'details': f'The following error occurred while building the squashfs image: {err}'
                },
            )
        finally:
            os.umask(current_umask)

        try:
            os.chmod(built_image_fullpath, 0o600)
            image_stat = os.stat(built_image_fullpath)
        except OSError as err:
            raise StopActorExecutionError(
                'Cannot restrict access rights of the squash image.',
                details={
                    'details': (
                        f'Failed to restrict access rights of the image {built_image_fullpath}: {err}'
                    )
                },
            )

        # sanity check
        if image_stat.st_uid != os.geteuid() or (image_stat.st_mode & 0o777) != 0o600:
            raise StopActorExecutionError(
                'Cannot restrict access rights of the squash image.',
                details={
                    'details': (
                        f'The image {built_image_fullpath} is not owned by the user leapp runs'
                        ' as or it has more permissive access rights than expected.'
                    )
                },
            )

        try:
            # silently replaces the destination if it exists and we have permission
            os.replace(built_image_fullpath, squashfs_fullpath)
        except OSError as err:
            raise StopActorExecutionError(
                'Failed to move the squash image to destination directory.',
                details={
                    'details': (
                        f'Failed to move the image {built_image_fullpath} to its destination'
                        f' {squashfs_fullpath}. Full error: {err}'
                    )
                },
            )
    finally:
        shutil.rmtree(build_dir, ignore_errors=True)

    return squashfs_fullpath


def generate_live_image_if_enabled():
    """
    Main function to generate the additional artifacts needed to run in live mode.
    """

    livemode_config = next(api.consume(LiveModeConfig), None)
    if not livemode_config or not livemode_config.is_enabled:
        return

    userspace_info = next(api.consume(TargetUserSpaceInfo), None)

    with mounting.NspawnActions(base_dir=userspace_info.path) as context:
        lighten_target_userpace(context)

        # Exclude the DNF cache - we do not need it, leapp mounts /sysroot and uses userspace's dnf cache from there
        paths_to_exclude = [os.path.join(userspace_info.path, 'var/cache/dnf')]

        squashfs_path = build_squashfs(livemode_config, userspace_info, paths_to_exclude=paths_to_exclude)
        api.produce(LiveModeArtifacts(squashfs_path=squashfs_path))
