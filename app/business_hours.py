import re
from datetime import time
from zoneinfo import ZoneInfo


BUSINESS_TIMEZONE = ZoneInfo('Africa/Nairobi')
WEEKDAYS = (
    'monday',
    'tuesday',
    'wednesday',
    'thursday',
    'friday',
    'saturday',
    'sunday',
)
DEFAULT_BUSINESS_HOURS = {
    **{day: {'open': '09:00', 'close': '21:00'} for day in WEEKDAYS[:6]},
    'sunday': {'open': '10:00', 'close': '20:00'},
}


def validate_schedule(schedule):
    if not isinstance(schedule, dict) or set(schedule) != set(WEEKDAYS):
        raise ValueError('Business hours must include every day of the week.')

    normalized = {}
    for day in WEEKDAYS:
        entry = schedule.get(day)
        if not isinstance(entry, dict):
            raise ValueError(f'Business hours for {day} are invalid.')
        opening = entry.get('open')
        closing = entry.get('close')
        if not isinstance(opening, str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', opening):
            raise ValueError(f'Opening time for {day} must use HH:MM 24-hour time.')
        if not isinstance(closing, str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', closing):
            raise ValueError(f'Closing time for {day} must use HH:MM 24-hour time.')
        if time.fromisoformat(opening) >= time.fromisoformat(closing):
            raise ValueError(f'Closing time for {day} must be later than its opening time.')
        normalized[day] = {'open': opening, 'close': closing}
    return normalized


def business_hours_status(now=None, config=None):
    return {
        'timezone': BUSINESS_TIMEZONE.key,
        'schedule': {},
        'manual_status': 'OPEN',
        'ordering_enabled': True,
        'is_open': True,
        'can_order': True,
        'next_open_at': None,
        'message': 'Pazuri Fish is open for online orders 24/7.',
    }
