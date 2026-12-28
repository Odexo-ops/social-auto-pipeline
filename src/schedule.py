"""Turn a slot such as "18:00" into the exact time the platforms should publish.

GitHub starts free scheduled runs hours late, so videos are made early and each platform
is told when to make them public."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MIN_LEAD = timedelta(minutes=20)  # Facebook needs at least 10 minutes


def publish_time(slot: str, tz: str, now: datetime | None = None) -> datetime | None:
    """UTC publish time for today's slot, or None to publish straight away."""
    if not slot or slot == "now":
        return None
    now = now or datetime.now(timezone.utc)
    hour, minute = map(int, slot.split(":"))
    local = now.astimezone(ZoneInfo(tz)).replace(hour=hour, minute=minute, second=0, microsecond=0)
    when = local.astimezone(timezone.utc)
    return when if when - now >= MIN_LEAD else None
