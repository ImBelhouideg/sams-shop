from events import configure, emit, request_id, trace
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
from state_store import RedisStateStore, RedisStateError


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

# Process-local mutable business state is not used: sessions and carts live in Redis.
CATALOG_CACHE = RedisCatalogCache(CONFIG.redis_url, CONFIG.cache_ttl, CONFIG.database_url)
STATE_STORE = RedisStateStore(CONFIG.redis_url, CONFIG.session_ttl, CONFIG.cart_ttl)
INSTANCE_ID = uuid.uuid4().hex[:12]


@contextmanager
def connect_db():
    with connect(DATABASE_URL) as connection:
        yield connection


configure("web", INSTANCE_ID)
emit("process_started")


@app.before_request
def begin_trace():
    g.started = time.monotonic()
    g.trace_token = trace.set(request_id(request.headers.get("X-Request-ID")))


@app.teardown_request
def clear_trace(error):
    token = g.pop("trace_token", None)
    if token is not None:
        trace.reset(token)


@app.errorhandler(RedisStateError)
@app.errorhandler(redis.RedisError)
@app.errorhandler(psycopg.Error)
def unavailable(error):
    emit("backing_service_failed", level="ERROR", error_type=type(error).__name__)
    return render_template("error.html", message="Service temporarily unavailable."), 503


@app.before_request
def load_redis_session():
    if request.path in {"/health/live", "/health/ready"}:
        g.session_id = None
        return
    session_id = request.cookies.get("sam_shop_session")
    try:
        g.session_id = STATE_STORE.ensure_session(session_id)
    except RedisStateError:
        return render_template("error.html", message="Session service temporarily unavailable."), 503


@app.after_request
def save_session_cookie(response):
    if g.get("session_id"):
        response.set_cookie("sam_shop_session", g.session_id, httponly=True, samesite="Lax")
    response.headers["X-Instance-ID"] = INSTANCE_ID
    response.headers["X-Request-ID"] = trace.get()
    status = response.status_code
    if request.endpoint == "checkout" and status >= 400:
        emit("checkout_failed", level="WARNING", status_code=status)
    if request.path.startswith("/cart"):
        emit("cart_result", operation=request.endpoint, status_code=status)
    if status == 503:
        emit("backing_service_unavailable", level="WARNING", operation=request.endpoint)
    emit("http_completed", method=request.method, status_code=status,
         path=request.url_rule.rule if request.url_rule else "/unknown",
         duration_ms=round(1000 * (time.monotonic() - g.started), 2))
    return response


def get_cart_items():
    cart = STATE_STORE.get_cart(g.session_id)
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
        emit("cache_hit" if products is not None else "cache_miss")
        if products is not None:
            for product in products:
                product["price"] = Decimal(str(product["price"]))
    except redis.RedisError:
        emit("cache_read_failed", level="WARNING")

    if products is None:
        try:
            with connect_db() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT * FROM products ORDER BY id")
                    products = cursor.fetchall()
            try:
                CATALOG_CACHE.set(products)
            except redis.RedisError:
                emit("cache_write_failed", level="WARNING")
        except psycopg.Error:
            emit("catalog_failed", level="ERROR")
            return render_template("error.html", message="Catalog temporarily unavailable."), 503

    emit("catalog_loaded")
    cart_count = sum(STATE_STORE.get_cart(g.session_id).values())
    return render_template("catalog.html", products=products, cart_count=cart_count)


@app.post("/cart/add/<int:product_id>")
def add_to_cart(product_id):
    try:
        with connect_db() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT id FROM products WHERE id = %s", (product_id,))
                product = cursor.fetchone()
        if product is None:
            abort(404)
        STATE_STORE.cart_increment(g.session_id, product_id, 1)
    except RedisStateError:
        return render_template("error.html", message="Cart service temporarily unavailable."), 503
    return redirect(url_for("catalog"))


@app.get("/cart")
def cart():
    try:
        items, total = get_cart_items()
        checkout_key = STATE_STORE.get_checkout_key(g.session_id)
    except RedisStateError:
        return render_template("error.html", message="Cart service temporarily unavailable."), 503
    return render_template("cart.html", items=items, total=total, checkout_key=checkout_key)


@app.post("/cart/update")
def update_cart():
    try:
        cart_items = STATE_STORE.get_cart(g.session_id)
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
            STATE_STORE.cart_set(g.session_id, product_id, quantity)
    except RedisStateError:
        return render_template("error.html", message="Cart service temporarily unavailable."), 503
    return redirect(url_for("cart"))


@app.post("/cart/remove/<int:product_id>")
def remove_from_cart(product_id):
    try:
        STATE_STORE.cart_remove(g.session_id, product_id)
    except RedisStateError:
        return render_template("error.html", message="Cart service temporarily unavailable."), 503
    return redirect(url_for("cart"))


@app.post("/checkout")
def checkout():
    customer_name = request.form.get("customer_name", "").strip()
    customer_email = request.form.get("customer_email", "").strip()
    idempotency_key = request.form.get("idempotency_key", "").strip()
    if not STATE_STORE.is_valid_id(idempotency_key):
        try:
            idempotency_key = STATE_STORE.get_checkout_key(g.session_id)
        except RedisStateError:
            return render_template("error.html", message="Session service temporarily unavailable."), 503

    try:
        items, total = get_cart_items()
    except RedisStateError:
        return render_template("error.html", message="Cart service temporarily unavailable."), 503

    if not customer_name or not customer_email:
        return render_template("cart.html", items=items, total=total, checkout_key=idempotency_key,
                               error="Please enter your name and email address to place your order."), 400
    if not items:
        return render_template("cart.html", items=items, total=total, checkout_key=idempotency_key,
                               error="Your cart is empty."), 400

    try:
        with transaction(DATABASE_URL) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO orders
                       (customer_name, customer_email, total, created_at, idempotency_key)
                       VALUES (%s, %s, %s, %s, %s)
                       ON CONFLICT (idempotency_key) DO NOTHING
                       RETURNING id""",
                    (customer_name, customer_email, total, datetime.now().isoformat(timespec="seconds"), idempotency_key),
                )
                inserted = cursor.fetchone()
                if inserted:
                    order_id = inserted["id"]
                    for item in items:
                        product = item["product"]
                        cursor.execute(
                            """INSERT INTO order_items
                               (order_id, product_id, product_name, quantity, unit_price)
                               VALUES (%s, %s, %s, %s, %s)""",
                            (order_id, product["id"], product["name"], item["quantity"],
                             Decimal(str(product["price"])).quantize(Decimal("0.01"))),
                        )
                    notification_id = uuid.uuid4().hex
                    cursor.execute(
                        """INSERT INTO notifications (notification_id, order_id, status)
                           VALUES (%s, %s, 'pending')
                           ON CONFLICT (order_id) DO NOTHING""",
                        (notification_id, order_id),
                    )
                    cursor.execute("SELECT notification_id FROM notifications WHERE order_id = %s", (order_id,))
                    persisted_notification = cursor.fetchone()
                    notification_id = persisted_notification["notification_id"]
                    cursor.execute(
                        """INSERT INTO outbox_events (event_id, notification_id, status, correlation_id)
                           VALUES (%s, %s, 'pending', %s)
                           ON CONFLICT (notification_id) DO NOTHING""",
                        (uuid.uuid4().hex, notification_id, trace.get()),
                    )
                else:
                    cursor.execute("SELECT id FROM orders WHERE idempotency_key = %s", (idempotency_key,))
                    existing = cursor.fetchone()
                    if not existing:
                        raise psycopg.InternalError("Idempotency key conflict could not be resolved")
                    order_id = existing["id"]
    except psycopg.Error:
        emit("transaction_failed", level="ERROR")
        return render_template("error.html", message="Order could not be placed."), 503

    if inserted:
        emit("order_committed", order_id=order_id)
        emit("outbox_created", order_id=order_id, notification_id=notification_id)
    else:
        emit("duplicate_checkout", order_id=order_id)
    try:
        STATE_STORE.clear_cart(g.session_id)
        STATE_STORE.reset_checkout_key(g.session_id)
    except RedisStateError:
        emit("cart_cleanup_failed", level="ERROR")

    emit("checkout_succeeded", order_id=order_id)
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


@app.get("/health/live")
def health_live():
    return {"status": "alive"}, 200


@app.get("/health/ready")
def health_ready():
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        if not STATE_STORE.ping():
            return {"status": "not_ready", "dependency": "redis"}, 503
    except (psycopg.Error, redis.RedisError):
        return {"status": "not_ready"}, 503
    return {"status": "ready"}, 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)
