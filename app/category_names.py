FISH_BUTCHERIES = 'Fish Butcheries'
FISH_AND_CRAFT_KITCHEN = 'Fish and Craft Kitchen'

def canonical_category_name(name: str) -> str:
    normalized = str(name or '').strip().lower()
    if normalized in {'fish butchery', 'raw fish', 'raw fish butchery'}:
        return FISH_BUTCHERIES
    if normalized in {
        'fish and craft',
        'fish & craft',
        'fish and craft kitchen',
        'fish and kraft kitchen',
    }:
        return FISH_AND_CRAFT_KITCHEN
    if normalized == 'combos':
        return 'Combos'
    if normalized in {'others', 'other', 'drinks', 'miscellaneous', 'accessories', 'merchandise'}:
        return 'Others'
    return str(name or '').strip()


def canonical_category_record_name(name: str) -> str:
    return canonical_category_name(name)


APPROVED_CATEGORY_NAMES = (
    FISH_BUTCHERIES,
    FISH_AND_CRAFT_KITCHEN,
    'Combos',
    'Others',
)


def reconcile_approved_categories(db):
    from app.models import Category, Product

    if Category.query.count() == 0 and Product.query.count() == 0:
        return

    approved = {}
    for display_order, name in enumerate(APPROVED_CATEGORY_NAMES):
        category = Category.query.filter(db.func.lower(Category.name) == name.lower()).first()
        if category is None:
            category = Category(
                name=name,
                slug=name.lower().replace(' ', '-'),
                description='',
                display_order=display_order,
                is_active=True,
                show_on_homepage=True,
            )
            db.session.add(category)
            db.session.flush()
        else:
            category.name = name
            category.display_order = display_order
            category.is_active = True
            category.show_on_homepage = True
        approved[name] = category

    products = Product.query.all()
    for product in products:
        canonical_name = canonical_category_name(product.category)
        if canonical_name not in approved:
            canonical_name = 'Others'
        product.category = canonical_name
        product.category_id = approved[canonical_name].id
        unit = str(product.unit or '').strip().lower()
        if unit in {'kilogram', 'kilograms', 'kg', 'per kg'}:
            product.unit = 'kg'
        elif unit in {'piece', 'pieces', 'pcs', 'pc', 'per piece', 'pack', 'packs', 'per pack'}:
            product.unit = 'pcs'
        elif unit in {'milliliter', 'milliliters', 'ml', 'per ml'}:
            product.unit = 'ml'

    for category in Category.query.all():
        if category.name not in approved:
            replacement_name = canonical_category_name(category.name)
            replacement_name = replacement_name if replacement_name in approved else 'Others'
            Product.query.filter_by(category_id=category.id).update(
                {Product.category_id: approved[replacement_name].id, Product.category: replacement_name},
                synchronize_session=False,
            )
            category.is_active = False
            category.show_on_homepage = False

    db.session.commit()