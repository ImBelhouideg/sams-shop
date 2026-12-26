import hashlib
import json

import redis


class RedisCatalogCache:
    def __init__(self, redis_url, ttl, database_url):
        self.ttl = ttl
        namespace_source = database_url
        namespace = hashlib.sha256(namespace_source.encode("utf-8")).hexdigest()[:16]
        self.key = f"sams-shop:{namespace}:catalog:v1"
        self.client = redis.Redis.from_url(redis_url, decode_responses=True,
                                           socket_connect_timeout=2, socket_timeout=2)

    def ping(self):
        return self.client.ping()

    def get(self):
        value = self.client.get(self.key)
        if value is None:
            return None
        return json.loads(value)

    def set(self, products):
        self.client.setex(self.key, self.ttl, json.dumps(products, default=str))

    def clear(self):
        self.client.delete(self.key)
