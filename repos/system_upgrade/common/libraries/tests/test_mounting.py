from collections import namedtuple

from leapp.libraries.common import mounting

CopyTask = namedtuple('CopyTask', ['src', 'dst'])


class RecordingContext:
    def __init__(self):
        self.remove_tree_calls = []
        self.copytree_to_calls = []
        self.copy_to_calls = []
        self.makedirs_calls = []

    def remove_tree(self, path):
        self.remove_tree_calls.append(path)

    def copytree_to(self, src, dst):
        self.copytree_to_calls.append((src, dst))

    def copy_to(self, src, dst):
        self.copy_to_calls.append((src, dst))

    def makedirs(self, path, mode=0o777, exists_ok=True):
        self.makedirs_calls.append(path)


def test_copy_files_to_applies_directories_before_files(tmp_path):
    host_file = tmp_path / 'file.txt'
    host_file.write_text('data')
    host_dir = tmp_path / 'emptydir'
    host_dir.mkdir()

    # File task listed first; directory task would wipe /parent if applied later.
    files = [
        CopyTask(src=str(host_file), dst='/parent/file.txt'),
        CopyTask(src=str(host_dir), dst='/parent'),
    ]
    context = RecordingContext()
    mounting.copy_files_to(context, files)

    assert context.remove_tree_calls == ['/parent']
    assert context.copytree_to_calls == [(str(host_dir), '/parent')]
    assert context.copy_to_calls == [(str(host_file), '/parent/file.txt')]
    assert context.makedirs_calls == ['/parent']


def test_copy_files_to_orders_parent_directories_before_children(tmp_path):
    parent = tmp_path / 'parent'
    child = parent / 'child'
    parent.mkdir()
    child.mkdir()
    nested_file = tmp_path / 'nested.txt'
    nested_file.write_text('x')

    files = [
        CopyTask(src=str(child), dst='/a/b'),
        CopyTask(src=str(nested_file), dst='/a/b/file.txt'),
        CopyTask(src=str(parent), dst='/a'),
    ]
    context = RecordingContext()
    mounting.copy_files_to(context, files)

    assert context.copytree_to_calls == [
        (str(parent), '/a'),
        (str(child), '/a/b'),
    ]
    assert context.copy_to_calls == [(str(nested_file), '/a/b/file.txt')]


def test_copy_files_to_preserves_file_when_dir_listed_after(tmp_path):
    """Filesystem-level regression for RHEL-121441."""
    host = tmp_path / 'host'
    container = tmp_path / 'container'
    host.mkdir()
    container.mkdir()

    host_file = host / 'standalone.txt'
    host_file.write_text('keep-me')
    empty_parent = host / 'empty_parent'
    empty_parent.mkdir()

    ctx = mounting.NotIsolatedActions(base_dir=str(container))
    files = [
        CopyTask(src=str(host_file), dst='/parent/myfile.txt'),
        CopyTask(src=str(empty_parent), dst='/parent'),
    ]
    mounting.copy_files_to(ctx, files)

    copied = container / 'parent' / 'myfile.txt'
    assert copied.is_file()
    assert copied.read_text() == 'keep-me'


def test_copy_files_to_empty_dst_uses_src(tmp_path):
    host_file = tmp_path / 'etc' / 'foo.conf'
    host_file.parent.mkdir()
    host_file.write_text('cfg')

    context = RecordingContext()
    mounting.copy_files_to(context, [CopyTask(src=str(host_file), dst='')])

    assert context.copy_to_calls == [(str(host_file), str(host_file))]
    assert context.makedirs_calls == [str(host_file.parent)]
