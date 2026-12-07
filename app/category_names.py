FISH_KRAFT_KITCHEN = 'Fish and Kraft Kitchen'
LEGACY_FISH_CRAFT_KITCHEN = 'Fish and Craft Kitchen'


def canonical_category_name(name: str) -> str:
    normalized = str(name or '').strip().lower()
    if normalized in {'fish butchery', 'raw fish', 'raw fish butchery'}:
        return 'Raw Fish Butchery'
    if normalized in {
        'fish and craft',
        'fish & craft',
        'fish and craft kitchen',
        'fish and kraft kitchen',
        'fish and kitchen',
        'fish and crustaceans',
        'fish & crustaceans',
        'kitchen',
    }:
        return FISH_KRAFT_KITCHEN
    if normalized == 'combos':
        return 'Combos'
    if normalized in {'others', 'other', 'drinks', 'miscellaneous', 'accessories', 'merchandise'}:
        return 'Others'
    return str(name or '').strip()


def canonical_category_record_name(name: str) -> str:
    cleaned = str(name or '').strip()
    if cleaned.lower() in {
        LEGACY_FISH_CRAFT_KITCHEN.lower(),
        FISH_KRAFT_KITCHEN.lower(),
    }:
        return FISH_KRAFT_KITCHEN
    return cleaned
