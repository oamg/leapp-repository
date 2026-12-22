from leapp.actors import Actor
from leapp.libraries.actor import checkolderpkgs
from leapp.models import DistributionSignedRPM
from leapp.reporting import Report
from leapp.tags import ChecksPhaseTag, IPUWorkflowTag


class CheckOlderReleasePackages(Actor):
    """
    Check for distribution-signed packages with a release tag of an older major version.

    This actor detects packages signed by the distribution whose release tag
    refers to an older major version than the installed one (e.g. .el7 or .el8
    packages on an EL9 system). Such packages are typically left over from a
    previous in-place upgrade that did not upgrade them.

    The produced report is informational only and does not inhibit the upgrade,
    as some packages are built against an older major version on purpose and are
    expected to be used on newer systems.
    """

    name = 'check_older_release_packages'
    consumes = (DistributionSignedRPM,)
    produces = (Report,)
    tags = (ChecksPhaseTag, IPUWorkflowTag,)

    def process(self):
        checkolderpkgs.process()
