from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def day_bounds(config: dict, day: date):
    tz = ZoneInfo(config["timezone"])
    return datetime.combine(day, time.min, tz), datetime.combine(day + timedelta(days=1), time.min, tz)


def available_slots(config, day, window, busy, now):
    tz = ZoneInfo(config["timezone"])
    hours = config["hours"].get(day.strftime("%A").lower())
    if not hours:
        return []
    cursor = datetime.combine(day, time.fromisoformat(hours[0]), tz)
    close = datetime.combine(day, time.fromisoformat(hours[1]), tz)
    step = timedelta(minutes=config["slot_minutes"])
    noon = datetime.combine(day, time(12), tz)
    slots = []
    while cursor + step <= close:
        end = cursor + step
        in_window = window == "any" or (window == "morning" and end <= noon) or (window == "afternoon" and cursor >= noon)
        if cursor > now and in_window and not any(cursor < b and end > a for a, b in busy):
            slots.append({"start": cursor.isoformat(), "end": end.isoformat()})
        cursor = end
    return slots
