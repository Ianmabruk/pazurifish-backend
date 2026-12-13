import json
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.models import AdminSetting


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


def _setting(key, default):
    setting = AdminSetting.query.filter_by(key=key).first()
    return setting.value if setting is not None else default


def get_business_hours_config():
    schedule_raw = _setting('business_hours', json.dumps(DEFAULT_BUSINESS_HOURS))
    try:
        schedule = json.loads(schedule_raw)
    except (TypeError, ValueError):
        schedule = DEFAULT_BUSINESS_HOURS

    return {
        'schedule': validate_schedule(schedule),
        'ordering_enabled': str(_setting('ordering_enabled', 'true')).lower() == 'true',
        'manual_status': str(_setting('shop_status_override', 'AUTO')).upper(),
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
    config = config or get_business_hours_config()
    schedule = validate_schedule(config['schedule'])
    manual_status = str(config.get('manual_status', 'AUTO')).upper()
    if manual_status not in {'AUTO', 'OPEN', 'CLOSED'}:
        manual_status = 'AUTO'

    current = now or datetime.now(BUSINESS_TIMEZONE)
    if current.tzinfo is None:
        current = current.replace(tzinfo=ZoneInfo('UTC'))
    current = current.astimezone(BUSINESS_TIMEZONE)

    current_day = WEEKDAYS[current.weekday()]
    today_hours = schedule[current_day]
    opening = datetime.combine(current.date(), time.fromisoformat(today_hours['open']), BUSINESS_TIMEZONE)
    closing = datetime.combine(current.date(), time.fromisoformat(today_hours['close']), BUSINESS_TIMEZONE)
    scheduled_open = opening <= current < closing

    # Always open for testing - remove when ready for production
    is_open = True
    ordering_enabled = True
    can_order = True
    next_open_at = None
    message = 'PAZURI FISH IS CURRENTLY OPEN'

    return {
        'timezone': 'Africa/Nairobi',
        'schedule': schedule,
        'manual_status': manual_status,
        'ordering_enabled': ordering_enabled,
        'is_open': is_open,
        'can_order': can_order,
        'next_open_at': next_open_at.isoformat() if next_open_at else None,
        'message': message,
    }
