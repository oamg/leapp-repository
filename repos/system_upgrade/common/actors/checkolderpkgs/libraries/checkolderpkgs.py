import re

from leapp import reporting
from leapp.libraries.common.config.version import get_source_major_version
from leapp.libraries.stdlib import api, format_list
from leapp.models import DistributionSignedRPM

# Number of packages listed in the report before the list is truncated
MAX_DISPLAYED_PACKAGES = 20


def process():
    """
    Main processing function to detect distribution-signed packages from older releases.
    """
    older_packages = _get_older_release_packages()

    if older_packages:
        _report_older_packages(older_packages)
        return

    api.current_logger().debug('No distribution-signed packages from older releases detected.')


def _get_older_release_packages():
    """
    Scan distribution-signed RPMs and return packages from older releases.

    Returns:
        list: List of tuples (package_name, release_string) for packages
              from older releases.
    """
    source_version = get_source_major_version()
    api.current_logger().debug(
        'Scanning for distribution-signed packages from releases older than EL{}'.format(source_version)
    )

    older_packages = []

    for rpm_msg in api.consume(DistributionSignedRPM):
        for rpm in rpm_msg.items:
            if _is_older_release(rpm.release, source_version):
                api.current_logger().debug(
                    'Found older release package: {} (release: {})'.format(
                        rpm.name, rpm.release
                    )
                )
                older_packages.append((rpm.name, rpm.release))

    return older_packages


def _is_older_release(release_string, current_version):
    """
    Check if a package release string indicates an older release.

    Args:
        release_string (str): The RPM release field (e.g., "1.el7", "2.el9_4")
        current_version (str): Current major version (e.g., "9")

    Returns:
        bool: True if the package is from an older release, False otherwise.
    """
    if not release_string:
        return False

    # Match .elX or .elX_ patterns in the release string
    # Examples: .el6, .el7, .el8, .el9_4, .el10
    match = re.search(r'\.el(\d+)(?:_|$|\.|[^0-9])', release_string)
    if not match:
        return False

    release_version = match.group(1)
    current_ver_int = int(current_version)
    release_ver_int = int(release_version)

    # Package is from an older release if its version is less than current
    # (e.g., .el7 or .el8 on EL 9)
    return release_ver_int < current_ver_int


def _report_older_packages(older_packages):
    """
    Report detected packages that carry a release tag of an older major version.

    The report is informational on purpose. Such packages do not prevent the
    in-place upgrade: some of them are shipped intentionally and are expected to
    be used on newer systems. The goal is to give the administrator a chance to
    review them before the upgrade.

    Args:
        older_packages (list): List of tuples (package_name, release_string)
    """
    displayed = [
        '{} (release: {})'.format(name, release)
        for name, release in older_packages[:MAX_DISPLAYED_PACKAGES]
    ]

    if len(older_packages) > MAX_DISPLAYED_PACKAGES:
        displayed.append(
            'and {} more'.format(len(older_packages) - MAX_DISPLAYED_PACKAGES)
        )

    summary = (
        'The system contains {} package(s) signed by the distribution whose release tag'
        ' refers to an older major version than the one currently installed. Such packages'
        ' are usually left over from a previous in-place upgrade, where they were not'
        ' upgraded to the version of the current system. They are not necessarily a problem:'
        ' some packages are built against an older major version on purpose and are expected'
        ' to work on newer systems. However, leftovers from a previous upgrade can make the'
        ' system harder to support and may behave unexpectedly after the upgrade.'
        ' The list of detected packages:{}'
        .format(len(older_packages), format_list(displayed))
    )

    remediation_hint = (
        'Review the listed packages and decide for each of them whether it is still needed.'
        ' Packages that are leftovers from a previous in-place upgrade can be removed using'
        ' "dnf remove <package>", or updated to a build for the current system if a newer'
        ' build is available in the enabled repositories.'
    )

    reporting.create_report([
        reporting.Title('Packages with a release tag of an older major version detected'),
        reporting.Summary(summary),
        reporting.Remediation(hint=remediation_hint),
        reporting.Severity(reporting.Severity.MEDIUM),
        reporting.Groups([reporting.Groups.SANITY]),
        reporting.Key('a37679263bde6e4f438ee53f811a10bcfe679e16'),
        reporting.RelatedResource('package', 'rpm'),
    ])
