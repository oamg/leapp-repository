from leapp.actors import Actor
from leapp.libraries.actor import checklivemode as check_livemode_lib
from leapp.models import LiveModeConfig
from leapp.reporting import Report
from leapp.tags import ChecksPhaseTag, ExperimentalTag, IPUWorkflowTag


class CheckLiveMode(Actor):
    """
    Check the livemode configuration and report the requirements of the live mode if it is enabled.
    """

    name = 'check_live_mode'
    consumes = (LiveModeConfig,)
    produces = (Report,)
    tags = (ExperimentalTag, IPUWorkflowTag, ChecksPhaseTag)

    def process(self):
        check_livemode_lib.check_live_mode()
