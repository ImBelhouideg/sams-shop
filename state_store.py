import secrets
import time

import redis


class RedisStateError(RuntimeError):
    pass


class RedisStateStore:
    def __init__(self, redis_url, session_ttl, cart_ttl):
        self.redis_url = redis_url
        self.session_ttl = session_ttl
        self.cart_ttl = cart_ttl
        self.client = redis.Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2)
        self.session_prefix = "sams-shop:sessions:"
        self.cart_prefix = "sams-shop:carts:"

    def ping(self):
        return self.client.ping()

    def is_valid_id(self, session_id):
        return isinstance(session_id, str) and len(session_id) == 64 and all(c in "0123456789abcdef" for c in session_id)

    def new_session(self):
        session_id = secrets.token_hex(32)
        session_key = self.session_prefix + session_id
        try:
            with self.client.pipeline(transaction=True) as pipe:
                pipe.hset(session_key, mapping={"created_at": str(int(time.time())), "checkout_key": secrets.token_hex(32)})
                pipe.expire(session_key, self.session_ttl)
                pipe.execute()
            cart_key = self.cart_prefix + session_id
            self.client.delete(cart_key)
            return session_id
        except redis.RedisError as exc:
            raise RedisStateError("Session state is unavailable") from exc

    def ensure_session(self, session_id):
        if not self.is_valid_id(session_id):
            return self.new_session()
        session_key = self.session_prefix + session_id
        try:
            if not self.client.exists(session_key):
                return self.new_session()
            self.client.expire(session_key, self.session_ttl)
            cart_key = self.cart_prefix + session_id
            if self.client.exists(cart_key):
                self.client.expire(cart_key, self.cart_ttl)
            return session_id
        except redis.RedisError as exc:
            raise RedisStateError("Session state is unavailable") from exc

    def get_checkout_key(self, session_id):
        key = self.session_prefix + session_id
        try:
            value = self.client.hget(key, "checkout_key")
            if not value:
                value = secrets.token_hex(32)
                self.client.hset(key, "checkout_key", value)
            self.client.expire(key, self.session_ttl)
            return value
        except redis.RedisError as exc:
            raise RedisStateError("Session state is unavailable") from exc

    def reset_checkout_key(self, session_id):
        try:
            self.client.hset(self.session_prefix + session_id, "checkout_key", secrets.token_hex(32))
            self.client.expire(self.session_prefix + session_id, self.session_ttl)
        except redis.RedisError as exc:
            raise RedisStateError("Session state is unavailable") from exc

    def cart_increment(self, session_id, product_id, delta):
        key = self.cart_prefix + session_id
        lua = """
local current = tonumber(redis.call('HGET', KEYS[1], ARGV[1]) or '0')
local next_value = current + tonumber(ARGV[2])
if next_value > 99 then next_value = 99 end
if next_value <= 0 then redis.call('HDEL', KEYS[1], ARGV[1]); return 0 end
redis.call('HSET', KEYS[1], ARGV[1], next_value)
redis.call('EXPIRE', KEYS[1], ARGV[3])
return next_value
"""
        try:
            return int(self.client.eval(lua, 1, key, str(product_id), str(delta), str(self.cart_ttl)))
        except redis.RedisError as exc:
            raise RedisStateError("Cart state is unavailable") from exc

    def cart_set(self, session_id, product_id, quantity):
        key = self.cart_prefix + session_id
        quantity = max(0, min(99, int(quantity)))
        lua = """
if tonumber(ARGV[2]) <= 0 then redis.call('HDEL', KEYS[1], ARGV[1]) else redis.call('HSET', KEYS[1], ARGV[1], ARGV[2]) end
redis.call('EXPIRE', KEYS[1], ARGV[3])
return tonumber(ARGV[2])
"""
        try:
            return int(self.client.eval(lua, 1, key, str(product_id), str(quantity), str(self.cart_ttl)))
        except redis.RedisError as exc:
            raise RedisStateError("Cart state is unavailable") from exc

    def cart_remove(self, session_id, product_id):
        try:
            self.client.hdel(self.cart_prefix + session_id, str(product_id))
            self.client.expire(self.cart_prefix + session_id, self.cart_ttl)
        except redis.RedisError as exc:
            raise RedisStateError("Cart state is unavailable") from exc

    def get_cart(self, session_id):
        try:
            values = self.client.hgetall(self.cart_prefix + session_id)
            if values:
                self.client.expire(self.cart_prefix + session_id, self.cart_ttl)
            return {str(k): int(v) for k, v in values.items()}
        except redis.RedisError as exc:
            raise RedisStateError("Cart state is unavailable") from exc

    def clear_cart(self, session_id):
        try:
            self.client.delete(self.cart_prefix + session_id)
        except redis.RedisError as exc:
            raise RedisStateError("Cart cleanup failed after checkout") from exc
