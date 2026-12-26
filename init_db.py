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


def seed(database_url):
    with psycopg.connect(database_url, connect_timeout=2) as connection:
        with connection.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO products (name, description, price, emoji)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (name) DO NOTHING
            """, SAMPLE_PRODUCTS)


def initialize_database(database_url):
    """Compatibility fixture for the original integration tests only."""
    from admin import migrate
    migrate(database_url)
    seed(database_url)
