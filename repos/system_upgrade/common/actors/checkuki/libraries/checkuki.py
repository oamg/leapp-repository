from leapp import reporting
from leapp.libraries.common.rpms import has_package
from leapp.libraries.stdlib import api
from leapp.models import DistributionSignedRPM

UKI_PACKAGE = 'kernel-uki-virt'


def check_uki(_context=api):
    """
    Inhibit the upgrade when the UKI kernel package is installed.
    """
    if not has_package(DistributionSignedRPM, UKI_PACKAGE, context=_context):
        return

    reporting.create_report([
        reporting.Title('Unified Kernel Image (UKI) based systems are not supported'),
        reporting.Summary(
            'The package kernel-uki-virt is installed. Systems that boot with a'
            ' Unified Kernel Image (UKI), such as RHEL Confidential VM (CVM) images,'
            ' cannot use Leapp for in-place upgrade. These systems typically do not'
            ' provide GRUB2/grubby and cannot boot a custom upgrade initramfs.'
            ' Additionally, upgrading such systems may be unsafe because TPM PCR'
            ' values can change and the system may be unable to decrypt its root'
            ' volume after the upgrade.'
        ),
        reporting.Severity(reporting.Severity.HIGH),
        reporting.Groups([reporting.Groups.KERNEL, reporting.Groups.BOOT]),
        reporting.Groups([reporting.Groups.INHIBITOR]),
        reporting.RelatedResource('package', UKI_PACKAGE),
        reporting.Remediation(
            hint=(
                'UKI-based systems are not supported by Leapp. Use a supported'
                ' deployment path or rebuild the system on a supported image that'
                ' uses a traditional bootloader.'
            )
        ),
    ])
