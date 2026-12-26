from decimal import Decimal

import psycopg


SAMPLE_PRODUCTS = [
    ("Canvas Tote Bag", "A sturdy everyday bag made from natural cotton canvas.", Decimal("14.99"), "👜"),
    ("Ceramic Coffee Mug", "A hand-finished mug for your morning coffee or tea.", Decimal("12.50"), "☕"),
    ("Desk Plant", "A cheerful, easy-care little plant for your workspace.", Decimal("18.00"), "🪴"),
    ("Notebook Set", "Three soft-cover notebooks with smooth, dotted pages.", Decimal("9.75"), "📓"),
    ("Wool Blend Socks", "Soft, warm socks in a comfortable everyday fit.", Decimal("16.25"), "🧦"),
    ("Pocket Umbrella", "A compact umbrella that is ready for unexpected rain.", Decimal("22.00"), "☂️"),
]


def initialize_database(database_url):
    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id SERIAL PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL,
                    price NUMERIC(12, 2) NOT NULL,
                    emoji TEXT NOT NULL
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id SERIAL PRIMARY KEY,
                    customer_name TEXT NOT NULL,
                    customer_email TEXT NOT NULL,
                    total NUMERIC(12, 2) NOT NULL,
                    created_at TEXT NOT NULL,
                    idempotency_key TEXT
                )
            """)
            cursor.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS idempotency_key TEXT")
            cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_idempotency_key ON orders(idempotency_key)")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS order_items (
                    id SERIAL PRIMARY KEY,
                    order_id INTEGER NOT NULL REFERENCES orders(id),
                    product_id INTEGER NOT NULL REFERENCES products(id),
                    product_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    unit_price NUMERIC(12, 2) NOT NULL
                )
            """)
            cursor.executemany("""
                INSERT INTO products (name, description, price, emoji)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (name) DO NOTHING
            """, SAMPLE_PRODUCTS)


if __name__ == "__main__":
    import os
    import sys

    from config import ConfigError, load_config

    try:
        config = load_config()
        initialize_database(config.database_url)
    except Exception as exc:
        if isinstance(exc, ConfigError):
            print(f"Configuration error: {exc}", file=sys.stderr)
        else:
            print("Database initialization failed without exposing connection details.", file=sys.stderr)
        raise SystemExit(2)
