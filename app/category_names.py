FISH_BUTCHERIES = 'Raw Fish Butchery'
FISH_AND_CRAFT_KITCHEN = 'Cooked Fish & Kraft Kitchen'
COMBOS_AND_SNACKS = 'Combos & Snacks'

def canonical_category_name(name: str) -> str:
    normalized = str(name or '').strip().lower()
    if normalized in {
        'fish butchery',
        'fish butcheries',
        'raw fish',
        'raw fish butchery',
    }:
        return FISH_BUTCHERIES
    if normalized in {
        'fish and craft',
        'fish & craft',
        'fish and craft kitchen',
        'fish & craft kitchen',
        'fish and kraft kitchen',
        'fish & kraft kitchen',
        'cooked fish and craft kitchen',
        'cooked fish & craft kitchen',
        'cooked fish and kraft kitchen',
        'cooked fish & kraft kitchen',
        'kitchen',
    }:
        return FISH_AND_CRAFT_KITCHEN
    if normalized in {'combos', 'combos and snacks', 'combos & snacks', 'combos snacks'}:
        return COMBOS_AND_SNACKS
    if normalized in {'others', 'other', 'drinks', 'miscellaneous', 'accessories', 'merchandise'}:
        return 'Others'
    return str(name or '').strip()


def canonical_category_record_name(name: str) -> str:
    return canonical_category_name(name)


APPROVED_CATEGORY_NAMES = (
    FISH_BUTCHERIES,
    FISH_AND_CRAFT_KITCHEN,
    COMBOS_AND_SNACKS,
    'Others',
)


def reconcile_approved_categories(db):
    from app.models import Category, Product

    if Category.query.count() == 0 and Product.query.count() == 0:
        return

    category_rows = Category.query.order_by(Category.id.asc()).all()
    approved = {}
    for display_order, name in enumerate(APPROVED_CATEGORY_NAMES):
        candidates = [
            row for row in category_rows
            if canonical_category_name(row.name) == name
        ]
        category = next((row for row in candidates if row.name.lower() == name.lower()), None)
        if category is None:
            category = next((row for row in candidates if row.is_active), None)
        if category is None and candidates:
            category = candidates[0]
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
            category_rows.append(category)
        else:
            category.name = name
            category.display_order = display_order
            category.is_active = True
            category.show_on_homepage = True
            if not category.description:
                category.description = next((row.description for row in candidates if row.description), '')
            if not category.image_url:
                category.image_url = next((row.image_url for row in candidates if row.image_url), '')
        approved[name] = category

    categories_by_id = {category.id: category for category in category_rows}
    products = Product.query.all()
    for product in products:
        canonical_name = canonical_category_name(product.category)
        if canonical_name not in approved and product.category_id in categories_by_id:
            canonical_name = canonical_category_name(categories_by_id[product.category_id].name)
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

    approved_ids = {category.id for category in approved.values()}
    for category in category_rows:
        if category.id not in approved_ids:
            category.is_active = False
            category.show_on_homepage = False

    db.session.commit()


def migrate_category_display_names(db):
    """Rename unambiguous legacy labels without changing category relationships."""
    from app.models import Category, Product

    category_rows = Category.query.order_by(Category.id.asc()).all()
    targets = {}
    for row in category_rows:
        canonical_name = canonical_category_name(row.name)
        if canonical_name in APPROVED_CATEGORY_NAMES:
            targets.setdefault(canonical_name, []).append(row)

    for canonical_name, candidates in targets.items():
        if len(candidates) != 1:
            continue
        category = candidates[0]
        category.name = canonical_name
        Product.query.filter_by(category_id=category.id).filter(
            Product.category != canonical_name,
        ).update(
            {Product.category: canonical_name},
            synchronize_session=False,
        )

    db.session.commit()