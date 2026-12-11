from leapp.actors import Actor
from leapp.libraries.actor import enableraidchecktimer
from leapp.models import SystemdServicesInfoTarget, SystemdServicesTasks
from leapp.tags import FinalizationPhaseTag, IPUWorkflowTag


class EnableRaidCheckTimer(Actor):
    """
    Enable raid-check.timer on the target system after upgrade

    The raid-check.timer systemd timer unit replaces the traditional cron-based
    RAID consistency check used in RHEL 8 (/etc/cron.d/raid-check). This actor
    ensures the timer is enabled after the in-place upgrade is complete.
    """

    name = 'enable_raid_check_timer'
    consumes = (SystemdServicesInfoTarget,)
    produces = (SystemdServicesTasks,)
    tags = (FinalizationPhaseTag, IPUWorkflowTag)

    def process(self):
        enableraidchecktimer.process()
