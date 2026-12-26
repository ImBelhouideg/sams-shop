import logging
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

from flask import Flask, abort, g, redirect, render_template, request, url_for

from config import ConfigError, load_config


try:
    CONFIG = load_config()
except ConfigError as exc:
    raise SystemExit(f"Configuration error: {exc}")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = CONFIG.database_path
APP_SECRET = CONFIG.secret_key
EMAIL_HOST = CONFIG.email_host
EMAIL_USERNAME = CONFIG.email_username
EMAIL_PASSWORD = CONFIG.email_password
PORT = CONFIG.port

app = Flask(__name__)
app.config["SECRET_KEY"] = APP_SECRET

# These in-memory dictionaries work only while this one process is running.
SESSIONS = {}
CARTS = {}

logging.basicConfig(
    filename=os.path.join(BASE_DIR, "shop.log"),
    level=getattr(logging, CONFIG.log_level),
    format="%(asctime)s %(levelname)s %(message)s",
)

SAMPLE_PRODUCTS = [
    ("Canvas Tote Bag", "A sturdy everyday bag made from natural cotton canvas.", 14.99, "👜"),
    ("Ceramic Coffee Mug", "A hand-finished mug for your morning coffee or tea.", 12.50, "☕"),
    ("Desk Plant", "A cheerful, easy-care little plant for your workspace.", 18.00, "🪴"),
    ("Notebook Set", "Three soft-cover notebooks with smooth, dotted pages.", 9.75, "📓"),
    ("Wool Blend Socks", "Soft, warm socks in a comfortable everyday fit.", 16.25, "🧦"),
    ("Pocket Umbrella", "A compact umbrella that is ready for unexpected rain.", 22.00, "☂️"),
]


@contextmanager
def connect_db():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database():
    with connect_db() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                price REAL NOT NULL,
                emoji TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name TEXT NOT NULL,
                customer_email TEXT NOT NULL,
                total REAL NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders (id),
                FOREIGN KEY (product_id) REFERENCES products (id)
            )"""
        )
        count = connection.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count == 0:
            connection.executemany(
                "INSERT INTO products (name, description, price, emoji) VALUES (?, ?, ?, ?)",
                SAMPLE_PRODUCTS,
            )


@app.before_request
def load_in_memory_session():
    session_id = request.cookies.get("sam_shop_session")
    if not session_id or session_id not in SESSIONS:
        session_id = uuid.uuid4().hex
        SESSIONS[session_id] = {"created_at": datetime.now().isoformat()}
    g.session_id = session_id
    CARTS.setdefault(session_id, {})


@app.after_request
def save_session_cookie(response):
    response.set_cookie("sam_shop_session", g.session_id, httponly=True, samesite="Lax")
    return response


def get_cart_items():
    cart = CARTS.get(g.session_id, {})
    if not cart:
        return [], 0.0

    product_ids = [int(product_id) for product_id in cart]
    placeholders = ",".join("?" for _ in product_ids)
    with connect_db() as connection:
        products = connection.execute(
            f"SELECT * FROM products WHERE id IN ({placeholders})", product_ids
        ).fetchall()

    items = []
    total = 0.0
    for product in products:
        quantity = cart.get(str(product["id"]), 0)
        line_total = round(product["price"] * quantity, 2)
        items.append({"product": product, "quantity": quantity, "line_total": line_total})
        total += line_total
    return items, round(total, 2)


@app.get("/")
def catalog():
    with connect_db() as connection:
        products = connection.execute("SELECT * FROM products ORDER BY id").fetchall()
    cart_count = sum(CARTS[g.session_id].values())
    return render_template("catalog.html", products=products, cart_count=cart_count)


@app.post("/cart/add/<int:product_id>")
def add_to_cart(product_id):
    with connect_db() as connection:
        product = connection.execute(
            "SELECT id FROM products WHERE id = ?", (product_id,)
        ).fetchone()
    if product is None:
        abort(404)

    cart = CARTS[g.session_id]
    product_key = str(product_id)
    cart[product_key] = cart.get(product_key, 0) + 1
    return redirect(url_for("catalog"))


@app.get("/cart")
def cart():
    items, total = get_cart_items()
    return render_template("cart.html", items=items, total=total)


@app.post("/cart/update")
def update_cart():
    cart_items = CARTS[g.session_id]
    for product_key, raw_quantity in request.form.items():
        if not product_key.startswith("quantity_"):
            continue
        product_id = product_key.removeprefix("quantity_")
        if product_id not in cart_items:
            continue
        try:
            quantity = int(raw_quantity)
        except ValueError:
            continue
        if quantity <= 0:
            cart_items.pop(product_id, None)
        else:
            cart_items[product_id] = min(quantity, 99)
    return redirect(url_for("cart"))


@app.post("/cart/remove/<int:product_id>")
def remove_from_cart(product_id):
    CARTS[g.session_id].pop(str(product_id), None)
    return redirect(url_for("cart"))


@app.post("/checkout")
def checkout():
    customer_name = request.form.get("customer_name", "").strip()
    customer_email = request.form.get("customer_email", "").strip()
    items, total = get_cart_items()

    if not customer_name or not customer_email:
        return render_template(
            "cart.html",
            items=items,
            total=total,
            error="Please enter your name and email address to place your order.",
        ), 400
    if not items:
        return render_template("cart.html", items=items, total=total, error="Your cart is empty."), 400

    with connect_db() as connection:
        cursor = connection.execute(
            "INSERT INTO orders (customer_name, customer_email, total, created_at) VALUES (?, ?, ?, ?)",
            (customer_name, customer_email, total, datetime.now().isoformat(timespec="seconds")),
        )
        order_id = cursor.lastrowid
        for item in items:
            product = item["product"]
            connection.execute(
                """INSERT INTO order_items
                   (order_id, product_id, product_name, quantity, unit_price)
                   VALUES (?, ?, ?, ?, ?)""",
                (order_id, product["id"], product["name"], item["quantity"], product["price"]),
            )

    CARTS[g.session_id].clear()
    app.logger.info("Placed order %s for %s", order_id, customer_email)

    # Simulate a synchronous confirmation email for the laptop-only demo.
    app.logger.info("Simulating email via %s as %s", EMAIL_HOST, EMAIL_USERNAME)
    time.sleep(5)

    return redirect(url_for("order_confirmation", order_id=order_id))


@app.get("/orders/<int:order_id>")
def order_confirmation(order_id):
    with connect_db() as connection:
        order = connection.execute(
            "SELECT * FROM orders WHERE id = ?", (order_id,)
        ).fetchone()
        if order is None:
            abort(404)
        order_items = connection.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order_id,)
        ).fetchall()
    return render_template("confirmation.html", order=order, items=order_items)


# The database is prepared automatically whenever the application starts.
initialize_database()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)
