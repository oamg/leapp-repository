from leapp.libraries.common.systemd import enable_unit
from leapp.libraries.stdlib import api, CalledProcessError

RAID_CHECK_TIMER = 'raid-check.timer'


def process():
    try:
        enable_unit(RAID_CHECK_TIMER)
    except CalledProcessError as e:
        api.current_logger().error(
            "Failed to enable {}: {}".format(RAID_CHECK_TIMER, e)
        )
