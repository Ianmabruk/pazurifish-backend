import re


def normalize_kenyan_phone(phone: str) -> str:
    """Return a valid Kenyan mobile number in the legacy 254XXXXXXXXX format."""
    digits = re.sub(r'\D', '', str(phone or ''))
    if digits.startswith('00254'):
        digits = digits[2:]
    if digits.startswith('254'):
        national_number = digits[3:]
    elif digits.startswith('0'):
        national_number = digits[1:]
    else:
        national_number = digits

    if len(national_number) != 9 or national_number[0] not in {'1', '7'}:
        return ''
    return f'254{national_number}'
