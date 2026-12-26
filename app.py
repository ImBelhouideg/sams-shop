import logging
import os
import time
import uuid
from datetime import datetime
from decimal import Decimal
from contextlib import contextmanager

import psycopg
import redis

from flask import Flask, abort, g, redirect, render_template, request, url_for

from config import ConfigError, load_config
from database import connect, transaction
from cache import RedisCatalogCache


try:
    CONFIG = load_config()
except ConfigError as exc:
    raise SystemExit(f"Configuration error: {exc}")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = CONFIG.database_url
APP_SECRET = CONFIG.secret_key
EMAIL_HOST = CONFIG.email_host
EMAIL_USERNAME = CONFIG.email_username
EMAIL_PASSWORD = CONFIG.email_password
PORT = CONFIG.port

app = Flask(__name__)
app.config["SECRET_KEY"] = APP_SECRET

logging.basicConfig(
    level=getattr(logging, CONFIG.log_level),
    format="%(asctime)s %(levelname)s %(message)s",
)

# These in-memory dictionaries work only while this one process is running.
SESSIONS = {}
CARTS = {}
CATALOG_CACHE = RedisCatalogCache(CONFIG.redis_url, CONFIG.cache_ttl, CONFIG.database_url)


@contextmanager
def connect_db():
    with connect(DATABASE_URL) as connection:
        yield connection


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
        return [], Decimal("0.00")

    product_ids = [int(product_id) for product_id in cart]
    with connect_db() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM products WHERE id = ANY(%s)", (product_ids,))
            products = cursor.fetchall()

    items = []
    total = Decimal("0.00")
    for product in products:
        quantity = cart.get(str(product["id"]), 0)
        price = Decimal(str(product["price"])).quantize(Decimal("0.01"))
        line_total = (price * quantity).quantize(Decimal("0.01"))
        items.append({"product": product, "quantity": quantity, "line_total": line_total})
        total += line_total
    return items, total.quantize(Decimal("0.01"))


@app.get("/")
def catalog():
    products = None
    try:
        products = CATALOG_CACHE.get()
        if products is not None:
            for product in products:
                product["price"] = Decimal(str(product["price"]))
    except redis.RedisError:
        app.logger.warning("Redis catalog cache unavailable; reading PostgreSQL")

    if products is None:
        try:
            with connect_db() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT * FROM products ORDER BY id")
                    products = cursor.fetchall()
            try:
                CATALOG_CACHE.set(products)
            except redis.RedisError:
                app.logger.warning("Redis catalog cache unavailable; catalog served from PostgreSQL")
        except psycopg.Error:
            app.logger.error("PostgreSQL catalog query failed")
            return render_template("error.html", message="Catalog temporarily unavailable."), 503

    cart_count = sum(CARTS[g.session_id].values())
    return render_template("catalog.html", products=products, cart_count=cart_count)


@app.post("/cart/add/<int:product_id>")
def add_to_cart(product_id):
    with connect_db() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM products WHERE id = %s", (product_id,)
            )
            product = cursor.fetchone()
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

    with transaction(DATABASE_URL) as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO orders
                       (customer_name, customer_email, total, created_at)
                       VALUES (%s, %s, %s, %s)
                       RETURNING id""",
                    (customer_name, customer_email, total, datetime.now().isoformat(timespec="seconds")),
                )
                order_id = cursor.fetchone()["id"]
                for item in items:
                    product = item["product"]
                    cursor.execute(
                        """INSERT INTO order_items
                           (order_id, product_id, product_name, quantity, unit_price)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (order_id, product["id"], product["name"], item["quantity"], Decimal(str(product["price"])).quantize(Decimal("0.01"))),
                    )
        except psycopg.Error:
            app.logger.error("PostgreSQL checkout transaction failed")
            return render_template("error.html", message="Order could not be placed."), 503

    CARTS[g.session_id].clear()
    app.logger.info("Placed order %s for %s", order_id, customer_email)

    # Simulate a synchronous confirmation email for the laptop-only demo.
    app.logger.info("Simulating email via %s as %s", EMAIL_HOST, EMAIL_USERNAME)
    time.sleep(5)

    return redirect(url_for("order_confirmation", order_id=order_id))


@app.get("/orders/<int:order_id>")
def order_confirmation(order_id):
    with connect_db() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM orders WHERE id = %s", (order_id,)
            )
            order = cursor.fetchone()
            if order is None:
                abort(404)
            cursor.execute(
                "SELECT * FROM order_items WHERE order_id = %s ORDER BY id", (order_id,)
            )
            order_items = cursor.fetchall()
    return render_template("confirmation.html", order=order, items=order_items)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)
