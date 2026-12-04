from leapp.actors import Actor
from leapp.libraries.actor import checkraidbitmapfile
from leapp.models import RAIDInfo
from leapp.reporting import Report
from leapp.tags import ChecksPhaseTag, IPUWorkflowTag


class CheckRaidBitmapFile(Actor):
    """
    Warn about mdadm write-intent bitmap files which are not supported on the target system.

    mdadm >= 4.4 (RHEL 9.7+, RHEL 10.1+) no longer supports write-intent bitmaps
    stored in a separate file. Such a bitmap is ignored when the array is assembled,
    so the array works without any write-intent bitmap and a full resync is
    required after a disk is replaced or re-added.

    A report is created only when the source system supports bitmap files, the
    target system does not, and a bitmap file is used by an active array or set
    in the mdadm configuration.
    """

    name = 'check_raid_bitmap_file'
    consumes = (RAIDInfo,)
    produces = (Report,)
    tags = (ChecksPhaseTag, IPUWorkflowTag)

    def process(self):
        checkraidbitmapfile.process()
