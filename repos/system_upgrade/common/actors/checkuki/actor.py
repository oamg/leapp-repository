from leapp.actors import Actor
from leapp.libraries.actor.checkuki import check_uki
from leapp.models import DistributionSignedRPM, Report
from leapp.tags import ChecksPhaseTag, IPUWorkflowTag


class CheckUki(Actor):
    """
    Inhibit the upgrade when a Unified Kernel Image (UKI) based system is detected.

    Systems using UKI (e.g. RHEL CVM images) do not provide GRUB2/grubby and cannot
    boot a custom upgrade initramfs. Upgrading such systems is also unsafe due to
    TPM PCR changes that may prevent decrypting the root volume after the upgrade.
    """

    name = 'check_uki'
    consumes = (DistributionSignedRPM,)
    produces = (Report,)
    tags = (ChecksPhaseTag, IPUWorkflowTag)

    def process(self):
        check_uki()
