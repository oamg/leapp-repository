import os

import pytest

from leapp.libraries.common import efi, partitions
from leapp.libraries.common.testutils import logger_mocked
from leapp.libraries.stdlib import api, CalledProcessError

EFI_PARTITION = '/dev/vda1'
EFI_DEVICE = '/dev/vda'

# pylint: disable=line-too-long
# flake8: noqa: E501
EFIBOOTMGR_OUTPUT = r"""
BootCurrent: 0006
Timeout: 5 seconds
BootOrder: 0003,0004,0001,0006,0000,0002,0007,0005
Boot0000  redhat	VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)
Boot0001* UEFI: Built-in EFI Shell	VenMedia(5023b95c-db26-429b-a648-bd47664c8012)..BO
Boot0002  Fedora	VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)
Boot0003* UEFI: PXE IPv4 Intel(R) Network D8:5E:D3:8F:A4:E8	PcieRoot(0x40000)/Pci(0x1,0x0)/Pci(0x0,0x0)/MAC(d85ed38fa4e8,1)/IPv4(0.0.0.00.0.0.0,0,0)..BO
Boot0004* UEFI: PXE IPv4 Intel(R) Network D8:5E:D3:8F:A4:E9	PcieRoot(0x40000)/Pci(0x1,0x0)/Pci(0x0,0x1)/MAC(d85ed38fa4e9,1)/IPv4(0.0.0.00.0.0.0,0,0)..BO
Boot0005  centos	VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)
Boot0006* Red Hat Enterprise Linux	HD(1,GPT,050609f2-0ad0-43cf-8cdf-e53132b898c9,0x800,0x12c000)/File(\EFI\REDHAT\SHIMAA64.EFI)
Boot0007  CentOS Stream	VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)
"""
EFIBOOTMGR_OUTPUT_ENTRIES = {
    '0000': efi.EFIBootLoaderEntry(
        '0000',
        'redhat',
        False,
        'VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)'
    ),
    '0001': efi.EFIBootLoaderEntry(
        '0001',
        'UEFI: Built-in EFI Shell',
        True,
        'VenMedia(5023b95c-db26-429b-a648-bd47664c8012)..BO'
    ),
    '0002': efi.EFIBootLoaderEntry(
        '0002',
        'Fedora',
        False,
        'VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)'
    ),
    '0003': efi.EFIBootLoaderEntry(
        '0003',
        'UEFI: PXE IPv4 Intel(R) Network D8:5E:D3:8F:A4:E8',
        True,
        'PcieRoot(0x40000)/Pci(0x1,0x0)/Pci(0x0,0x0)/MAC(d85ed38fa4e8,1)/IPv4(0.0.0.00.0.0.0,0,0)..BO'
    ),
    '0004': efi.EFIBootLoaderEntry(
        '0004',
        'UEFI: PXE IPv4 Intel(R) Network D8:5E:D3:8F:A4:E9',
        True,
        'PcieRoot(0x40000)/Pci(0x1,0x0)/Pci(0x0,0x1)/MAC(d85ed38fa4e9,1)/IPv4(0.0.0.00.0.0.0,0,0)..BO'
    ),
    '0005': efi.EFIBootLoaderEntry(
        '0005',
        'centos',
        False,
        'VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)'
    ),
    '0006': efi.EFIBootLoaderEntry(
        '0006',
        'Red Hat Enterprise Linux',
        True,
        'HD(1,GPT,050609f2-0ad0-43cf-8cdf-e53132b898c9,0x800,0x12c000)/File(\\EFI\\REDHAT\\SHIMAA64.EFI)'
    ),
    '0007': efi.EFIBootLoaderEntry(
        '0007',
        'CentOS Stream',
        False,
        'VenHw(99e275e7-75a0-4b37-a2e6-c5385e6c00cb)'
    ),
}


def raise_call_error(args=None):
    raise CalledProcessError(
        message='A Leapp Command Error occurred.',
        command=args,
        result={'signal': None, 'exit_code': 1, 'pid': 0, 'stdout': 'fake', 'stderr': 'fake'}
    )


class RunMocked:

    def __init__(self, raise_err=False):
        self.called = 0
        self.args = None
        self.raise_err = raise_err

    def __call__(self, args, encoding=None, checked=True):
        self.called += 1
        self.args = args
        stdout = ''
        if self.raise_err:
            if checked is True:
                raise_call_error(args)

            return {'signal': None, 'exit_code': 1, 'pid': 0, 'stdout': 'fake', 'stderr': 'fake'}

        if self.args[:-1] == ['grub2-probe', '--target=device']:
            directory = self.args[-1]
            if directory == '/boot/efi/':
                stdout = EFI_PARTITION
            else:
                raise ValueError('Invalid argument {}'.format(directory))

        elif self.args == ['lsblk', '-spnlo', 'name', EFI_PARTITION]:
            stdout = EFI_DEVICE
        elif self.args[:-1] == ['lsblk', '-spnlo', 'name']:
            stdout = self.args[-1][:-1]
        elif self.args == ['/usr/sbin/efibootmgr', '-v']:
            stdout = EFIBOOTMGR_OUTPUT
        else:
            assert False, 'RunMockedError: Called unexpected cmd not covered by test: {}'.format(self.args)

        return {'stdout': stdout, 'exit_code': 0}


def test_canonical_path_to_efi_format():
    assert efi.canonical_path_to_efi_format('/boot/efi/EFI/redhat/shimx64.efi') == r'\EFI\redhat\shimx64.efi'


def test_EFIBootLoaderEntry__efi_path_to_canonical():
    real = efi.EFIBootLoaderEntry._efi_path_to_canonical(r'\EFI\redhat\shimx64.efi')
    expected = '/boot/efi/EFI/redhat/shimx64.efi'
    assert real == expected


def test_canonical_to_efi_to_canonical():
    canonical = '/boot/efi/EFI/redhat/shimx64.efi'
    efi_path = efi.canonical_path_to_efi_format(canonical)

    assert efi.EFIBootLoaderEntry._efi_path_to_canonical(efi_path) == canonical


def test_efi_path_to_canonical_to_efi():
    efi_path = r'\EFI\redhat\shimx64.efi'
    canonical = efi.EFIBootLoaderEntry._efi_path_to_canonical(efi_path)

    assert efi.canonical_path_to_efi_format(canonical) == efi_path


@pytest.mark.parametrize(
    'efi_bin_source, expected',
    [
        ('FvVol(7cb8bdc9-f8eb-4f34-aaea-3ee4af6516a1)/FvFile(462caa21-7614-4503-836e-8ab6f4662331) ', False),
        ('PciRoot(0x0)/Pci(0x2,0x3)/Pci(0x0,0x0)N.....YM....R,Y.', False),
        ('HD(1,GPT,28c77f6b-3cd0-4b22-985f-c99903835d79,0x800,0x12c000)/File(\\EFI\\redhat\\shimx64.efi)', True),
    ]
)
def test_EFIBootLoaderEntry_is_referring_to_file(efi_bin_source, expected):
    bootloader_entry = efi.EFIBootLoaderEntry('0001', 'Redhat', False, efi_bin_source)
    assert bootloader_entry.is_referring_to_file() is expected


@pytest.mark.parametrize(
    'efi_bin_source, expected',
    [
        ('FvVol(7cb8bdc9-f8eb-4f34-aaea-3ee4af6516a1)/FvFile(462caa21-7614-4503-836e-8ab6f4662331) ', None),
        ('PciRoot(0x0)/Pci(0x2,0x3)/Pci(0x0,0x0)N.....YM....R,Y.', None),
        ('HD(1,GPT,28c77f6b-3cd0-4b22-985f-c99903835d79,0x800,0x12c000)/File(\\EFI\\redhat\\shimx64.efi)',
         '/boot/efi/EFI/redhat/shimx64.efi'),
    ]
)
def test_EFIBootLoaderEntry_get_canonical_path(efi_bin_source, expected):
    bootloader_entry = efi.EFIBootLoaderEntry('0001', 'Redhat', False, efi_bin_source)
    assert bootloader_entry.get_canonical_path() == expected


def test_get_efi_partition_success(monkeypatch):
    monkeypatch.setattr(partitions, 'run', RunMocked())
    monkeypatch.setattr(efi, 'is_efi', lambda: True)
    monkeypatch.setattr(os.path, 'exists', lambda path: path == '/boot/efi/')
    monkeypatch.setattr(os.path, 'ismount', lambda path: path == '/boot/efi/')

    assert efi.get_efi_partition() == EFI_PARTITION


def test_get_efi_partition_success_fail_not_efi(monkeypatch):
    monkeypatch.setattr(partitions, 'run', RunMocked())
    monkeypatch.setattr(efi, 'is_efi', lambda: False)
    monkeypatch.setattr(os.path, 'exists', lambda path: path == '/boot/efi/')
    monkeypatch.setattr(os.path, 'ismount', lambda path: path == '/boot/efi/')

    with pytest.raises(efi.EFIError) as err:
        efi.get_efi_partition()
        assert 'Unable to get ESP when BIOS is used.' in err


def test_get_efi_partition_success_fail_not_exists(monkeypatch):
    monkeypatch.setattr(partitions, 'run', RunMocked())
    monkeypatch.setattr(efi, 'is_efi', lambda: True)
    monkeypatch.setattr(os.path, 'exists', lambda path: False)
    monkeypatch.setattr(os.path, 'ismount', lambda path: path == '/boot/efi/')

    with pytest.raises(efi.EFIError) as err:
        efi.get_efi_partition()
        assert 'The UEFI has been detected but' in err


def test_get_efi_partition_success_fail_not_mounted(monkeypatch):
    monkeypatch.setattr(partitions, 'run', RunMocked())
    monkeypatch.setattr(efi, 'is_efi', lambda: True)
    monkeypatch.setattr(os.path, 'exists', lambda path: path == '/boot/efi/')
    monkeypatch.setattr(os.path, 'ismount', lambda path: False)

    with pytest.raises(efi.EFIError) as err:
        efi.get_efi_partition()
        assert 'The UEFI has been detected but' in err


def test_get_efi_device(monkeypatch):
    monkeypatch.setattr(partitions, 'run', RunMocked())
    monkeypatch.setattr(efi, 'get_efi_partition', lambda: EFI_PARTITION)

    assert efi.get_efi_device() == EFI_DEVICE


def test_EFIBootInfo_fail_not_efi(monkeypatch):
    monkeypatch.setattr(efi, 'is_efi', lambda: False)

    with pytest.raises(efi.EFIError) as err:
        efi.EFIBootInfo()
        assert 'Unable to collect data about UEFI on a BIOS system.' in err


def test_EFIBootInfo_fail_efibootmgr_error(monkeypatch):
    monkeypatch.setattr(efi, 'is_efi', lambda: True)
    monkeypatch.setattr(efi, 'run', RunMocked(raise_err=True))

    with pytest.raises(efi.EFIError) as err:
        efi.EFIBootInfo()
        assert 'Unable to get information about UEFI boot entries.' in err


def test_EFIBootInfo_success(monkeypatch):
    monkeypatch.setattr(efi, 'is_efi', lambda: True)
    monkeypatch.setattr(efi, 'run', RunMocked())

    efibootinfo = efi.EFIBootInfo()
    assert efibootinfo.current_bootnum == '0006'
    assert efibootinfo.next_bootnum is None
    assert efibootinfo.boot_order == ('0003', '0004', '0001', '0006', '0000', '0002', '0007', '0005')
    assert efibootinfo.entries == EFIBOOTMGR_OUTPUT_ENTRIES


class MockEFIBootInfo:
    def __init__(self, entries):
        assert len(entries) > 0

        self.boot_order = tuple(entry.boot_number for entry in entries)
        self.current_bootnum = self.boot_order[0]
        self.next_bootnum = None
        self.entries = {
            entry.boot_number: entry for entry in entries
        }


TEST_ENTRY = efi.EFIBootLoaderEntry(
    '0000',
    'test entry',
    True,
    r'File(\EFI\TEST\SHIMX64.EFI)'
)


def test_get_boot_entry():
    TEST_ENTRIES = [
        TEST_ENTRY,
        # diff name, same path as TEST_ENTRY
        efi.EFIBootLoaderEntry(
            '0001',
            'test entry 2',
            True,
            r'File(\EFI\TEST\SHIMX64.EFI)'
        ),
        # same name, diff path as TEST_ENTRY
        efi.EFIBootLoaderEntry(
            '0002',
            'test entry',
            True,
            r'File(\EFI\TEST\GRUBX64.EFI)'
        ),
        # the RHEL entry from EFIBOOTMGR_OUTPUT_ENTRIES
        EFIBOOTMGR_OUTPUT_ENTRIES['0006'],
    ]

    mock_efibootinfo = MockEFIBootInfo(TEST_ENTRIES)

    ret = efi.get_boot_entry(
        mock_efibootinfo, "Red Hat Enterprise Linux", "\\EFI\\REDHAT\\SHIMAA64.EFI"
    )
    assert ret == TEST_ENTRIES[3]

    ret = efi.get_boot_entry(
        mock_efibootinfo, "test entry", "\\EFI\\TEST\\GRUBX64.EFI"
    )
    assert ret == TEST_ENTRIES[2]

    ret = efi.get_boot_entry(
        mock_efibootinfo, "test entry", "\\EFI\\TEST\\SHIMX64.EFI"
    )
    assert ret == TEST_ENTRIES[0]

    ret = efi.get_boot_entry(
        mock_efibootinfo, "test entry 2", "\\EFI\\TEST\\SHIMX64.EFI"
    )
    assert ret == TEST_ENTRIES[1]

    ret = efi.get_boot_entry(
        mock_efibootinfo, "test entry", "\\EFI\\TEST\\SHIMAA64.EFI"
    )
    assert not ret

    ret = efi.get_boot_entry(
        mock_efibootinfo, "redhat", "\\EFI\\REDHAT\\SHIMAA64.EFI"
    )
    assert not ret


def test_add_boot_entry_success(monkeypatch):
    monkeypatch.setattr(efi, 'get_efi_partition', lambda: '/dev/sda1')
    monkeypatch.setattr(efi, 'get_partition_number', lambda device: '1')
    monkeypatch.setattr(efi, 'blk_dev_from_partition', lambda _part: '/dev/sda')

    def mock_run(cmd):
        assert cmd == [
            '/usr/sbin/efibootmgr',
            '--create',
            '--disk', '/dev/sda',
            '--part', '1',
            '--loader', '\\EFI\\test\\shimx64.efi',
            '--label', 'test entry',
        ]

    monkeypatch.setattr(efi, 'run', mock_run)

    entries = list(EFIBOOTMGR_OUTPUT_ENTRIES.values())
    monkeypatch.setattr(
        efi,
        'EFIBootInfo',
        lambda: MockEFIBootInfo(entries + [TEST_ENTRY])
    )
    # Looking for \EFI\leapp\shimaa64.efi and Leapp Upgrade
    # Looking for test entry and \EFI\test\shimx64.efi

    result = efi.add_boot_entry(
        "test entry", "\\EFI\\test\\shimx64.efi"
    )
    assert result.label == 'test entry'


def test_add_boot_entry_without_boot_order_create_only(monkeypatch):
    """--create-only leaves BootOrder unchanged; no reorder needed."""
    monkeypatch.setattr(efi, 'get_efi_partition', lambda: '/dev/sda1')
    monkeypatch.setattr(efi, 'get_partition_number', lambda device: '1')
    monkeypatch.setattr(efi, 'blk_dev_from_partition', lambda _part: '/dev/sda')
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    run_calls = []

    def mock_run(cmd):
        run_calls.append(cmd)

    monkeypatch.setattr(efi, 'run', mock_run)

    new_entry = efi.EFIBootLoaderEntry(
        '000C',
        'test entry',
        True,
        r'File(\EFI\TEST\SHIMX64.EFI)',
    )
    original_entries = list(EFIBOOTMGR_OUTPUT_ENTRIES.values())
    # New entry exists but is intentionally absent from BootOrder
    after_create = MockEFIBootInfo(original_entries + [new_entry])
    after_create.boot_order = tuple(entry.boot_number for entry in original_entries)

    efibootinfo_calls = {'count': 0}

    def mock_efibootinfo():
        efibootinfo_calls['count'] += 1
        if efibootinfo_calls['count'] == 1:
            return MockEFIBootInfo(original_entries)
        return after_create

    monkeypatch.setattr(efi, 'EFIBootInfo', mock_efibootinfo)

    result = efi.add_boot_entry(
        "test entry", "\\EFI\\test\\shimx64.efi", add_to_boot_order=False
    )
    assert result.label == 'test entry'
    assert result.boot_number == '000C'
    assert run_calls == [[
        '/usr/sbin/efibootmgr',
        '--create-only',
        '--disk', '/dev/sda',
        '--part', '1',
        '--loader', '\\EFI\\test\\shimx64.efi',
        '--label', 'test entry',
    ]]


def test_add_boot_entry_without_boot_order_restores_order(monkeypatch):
    """Firmware prepended the entry; restore the original BootOrder."""
    monkeypatch.setattr(efi, 'get_efi_partition', lambda: '/dev/sda1')
    monkeypatch.setattr(efi, 'get_partition_number', lambda device: '1')
    monkeypatch.setattr(efi, 'blk_dev_from_partition', lambda _part: '/dev/sda')
    monkeypatch.setattr(api, 'current_logger', logger_mocked())

    run_calls = []

    def mock_run(cmd):
        run_calls.append(cmd)

    monkeypatch.setattr(efi, 'run', mock_run)

    new_entry = efi.EFIBootLoaderEntry(
        '000C',
        'test entry',
        True,
        r'File(\EFI\TEST\SHIMX64.EFI)',
    )
    original_entries = list(EFIBOOTMGR_OUTPUT_ENTRIES.values())
    original_order = tuple(entry.boot_number for entry in original_entries)
    # Firmware put the new entry first in BootOrder
    after_create = MockEFIBootInfo([new_entry] + original_entries)

    efibootinfo_calls = {'count': 0}

    def mock_efibootinfo():
        efibootinfo_calls['count'] += 1
        if efibootinfo_calls['count'] == 1:
            info = MockEFIBootInfo(original_entries)
            info.boot_order = original_order
            return info
        return after_create

    monkeypatch.setattr(efi, 'EFIBootInfo', mock_efibootinfo)

    result = efi.add_boot_entry(
        "test entry", "\\EFI\\test\\shimx64.efi", add_to_boot_order=False
    )
    assert result.label == 'test entry'
    assert run_calls[0][1] == '--create-only'
    assert run_calls[1] == [
        '/usr/sbin/efibootmgr',
        '--bootorder',
        ','.join(original_order),
    ]


def test_set_boot_order(monkeypatch):
    run_calls = []
    monkeypatch.setattr(api, 'current_logger', logger_mocked())
    monkeypatch.setattr(efi, 'run', lambda cmd: run_calls.append(cmd))

    efi.set_boot_order(['0003', '0001', '0002'])
    assert run_calls == [
        ['/usr/sbin/efibootmgr', '--bootorder', '0003,0001,0002'],
    ]

    with pytest.raises(efi.EFIError, match='empty UEFI BootOrder'):
        efi.set_boot_order([])


def test_add_boot_entry_command_failure(monkeypatch):
    monkeypatch.setattr(efi, 'get_efi_partition', lambda: '/dev/sda1')
    monkeypatch.setattr(efi, 'get_partition_number', lambda device: '1')
    monkeypatch.setattr(efi, 'blk_dev_from_partition', lambda _part: '/dev/sda')

    def mock_run(cmd):
        raise CalledProcessError(
            message="A Leapp Command Error occurred.",
            command=cmd,
            result={
                "exit_code": 1,
                "stdout": "",
                "stderr": "",
            },
        )

    monkeypatch.setattr(efi, 'run', mock_run)

    with pytest.raises(
        efi.EFIError,
        match=r"Unable to add a new UEFI bootloader entry 'test entry' for EFI binary at \\EFI\\test\\shimx64.efi.",
    ):
        efi.add_boot_entry("test entry", r"\EFI\test\shimx64.efi")


def test_add_boot_entry_verification_failure(monkeypatch):
    run_calls = []

    monkeypatch.setattr(efi, 'get_efi_partition', lambda: '/dev/sda1')
    monkeypatch.setattr(efi, 'get_partition_number', lambda device: '1')
    monkeypatch.setattr(efi, 'blk_dev_from_partition', lambda _part: '/dev/sda')

    def mock_run(cmd):
        run_calls.append(cmd)

    monkeypatch.setattr(efi, 'run', mock_run)
    entries = list(EFIBOOTMGR_OUTPUT_ENTRIES.values())
    monkeypatch.setattr(efi, 'EFIBootInfo', lambda: MockEFIBootInfo(entries))

    with pytest.raises(
        efi.EFIError,
        match="Unable to find the new UEFI bootloader entry 'test entry' after adding it.",
    ):
        efi.add_boot_entry("test entry", r"\EFI\test\shimx64.efi")


def test_remove_boot_entry_success(monkeypatch):
    run_calls = []

    def mock_run(command):
        run_calls.append(command)

    monkeypatch.setattr(efi, 'run', mock_run)

    efi.remove_boot_entry('0001')
    efi.remove_boot_entry('0010')
    assert run_calls == [
        ['/usr/sbin/efibootmgr', '--delete-bootnum', '--bootnum', '0001'],
        ['/usr/sbin/efibootmgr', '--delete-bootnum', '--bootnum', '0010'],
    ]


def test_remove_boot_entry_cmd_failed(monkeypatch):
    monkeypatch.setattr(efi, 'run', raise_call_error)

    with pytest.raises(
        efi.EFIError, match=r"Failed to remove boot entry with boot number '0001'"
    ):
        efi.remove_boot_entry('0001')

    with pytest.raises(
        efi.EFIError, match=r"Failed to remove boot entry with boot number '0020'"
    ):
        efi.remove_boot_entry('0020')


def test_set_bootnext(monkeypatch):
    run_calls = []
    logger = logger_mocked()

    def mock_run(command):
        run_calls.append(command)

    monkeypatch.setattr(efi, 'run', mock_run)
    monkeypatch.setattr(api, 'current_logger', logger)

    efi.set_bootnext('0000')
    efi.set_bootnext('0010')
    assert run_calls == [
        ["/usr/sbin/efibootmgr", "--bootnext", "0000"],
        ["/usr/sbin/efibootmgr", "--bootnext", "0010"],
    ]
    assert logger.dbgmsg == [
        "Setting {} as BootNext".format("0000"),
        "Setting {} as BootNext".format("0010"),
    ]
