CREATE INDEX IF NOT EXISTS ix_product_available_category_id
    ON products (is_available, category_id);

CREATE INDEX IF NOT EXISTS ix_product_available_featured
    ON products (is_available, featured);

CREATE INDEX IF NOT EXISTS ix_product_category_featured
    ON products (category, featured);
