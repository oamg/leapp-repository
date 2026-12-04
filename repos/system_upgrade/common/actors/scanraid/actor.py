from leapp.actors import Actor
from leapp.libraries.actor import scanraid
from leapp.models import DistributionSignedRPM, RAIDInfo
from leapp.tags import FactsPhaseTag, IPUWorkflowTag


class ScanRaid(Actor):
    """
    Detect whether software RAID is in use on the system.

    Checks if the mdadm package is installed and whether any MD arrays
    are currently assembled and active, including the write-intent bitmap
    file used by each of them. Additionally, collects write-intent bitmap
    files set via ``bitmap=`` on ARRAY lines in the mdadm configuration.
    """

    name = 'scan_raid'
    consumes = (DistributionSignedRPM,)
    produces = (RAIDInfo,)
    tags = (FactsPhaseTag, IPUWorkflowTag)

    def process(self):
        scanraid.process()
