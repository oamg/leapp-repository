from leapp.models import fields, Model
from leapp.topics import SystemInfoTopic


class MDArray(Model):
    """Information about a single mdadm software RAID array."""

    topic = SystemInfoTopic

    uuid = fields.String()
    """UUID of the mdadm array."""

    device = fields.Nullable(fields.String(default=None))
    """Device node of the mdadm array, e.g. ``/dev/md/boot``."""

    bitmap_file = fields.Nullable(fields.String(default=None))
    """
    Path to the write-intent bitmap file used by the array.

    None if the array has no bitmap or uses an internal bitmap.
    """


class MDConfigBitmapFile(Model):
    """Write-intent bitmap file set via ``bitmap=`` on an ARRAY line in the mdadm configuration."""

    topic = SystemInfoTopic

    config_file = fields.String()
    """Path to the mdadm configuration file containing the ARRAY line."""

    bitmap_file = fields.String()
    """Path to the write-intent bitmap file."""


class RAIDInfo(Model):
    """
    Information about RAID usage on the source system.

    The message can be produced even when no mdadm array is active, if write-intent
    bitmap files are set in the mdadm configuration. Check ``md_arrays`` to find out
    whether software RAID is in use.
    """
    topic = SystemInfoTopic

    md_arrays = fields.List(fields.Model(MDArray), default=[])
    """List of active mdadm software RAID arrays."""

    config_bitmap_files = fields.List(fields.Model(MDConfigBitmapFile), default=[])
    """
    Write-intent bitmap files set via ``bitmap=`` on ARRAY lines in the mdadm configuration.

    Keywords such as ``internal`` or ``none`` are not included.
    """
