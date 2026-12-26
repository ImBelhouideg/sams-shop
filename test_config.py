import unittest

from config import ConfigError, load_config, parse_database_url, parse_redis_url


class ConfigTests(unittest.TestCase):
    def valid_environment(self):
        return {
            "APP_ENV": "dev",
            "SECRET_KEY": "test-development-secret",
            "PORT": "8081",
            "DATABASE_URL": "postgresql://lab:password@postgres:5432/sams_shop_test",
            "REDIS_URL": "redis://redis:6379/15",
            "CACHE_TTL": "60",
            "SESSION_TTL": "86400",
            "CART_TTL": "604800",
            "WEB_CONCURRENCY": "3",
            "EMAIL_HOST": "EMAIL_HOST_PLACEHOLDER",
            "EMAIL_USERNAME": "EMAIL_USERNAME_PLACEHOLDER",
            "EMAIL_PASSWORD": "EMAIL_PASSWORD_PLACEHOLDER",
            "LOG_LEVEL": "DEBUG",
            "CELERY_BROKER_URL": "redis://redis:6379/1",
            "CELERY_WORKER_CONCURRENCY": "2",
            "CELERY_TASK_MAX_RETRIES": "3",
            "CELERY_TASK_RETRY_DELAY": "5",
            "CELERY_VISIBILITY_TIMEOUT": "300",
            "EMAIL_SIMULATION_DELAY": "5",
        }

    def test_missing_required_configuration(self):
        environment = self.valid_environment()
        environment.pop("SECRET_KEY")
        with self.assertRaisesRegex(ConfigError, "SECRET_KEY"):
            load_config(environment)

    def test_invalid_port_configuration(self):
        environment = self.valid_environment()
        environment["PORT"] = "not-a-port"
        with self.assertRaisesRegex(ConfigError, "PORT"):
            load_config(environment)

    def test_environment_specific_configuration(self):
        environment = self.valid_environment()
        environment["APP_ENV"] = "prod"
        environment["SECRET_KEY"] = "p" * 32
        environment["PORT"] = "8082"
        config = load_config(environment)
        self.assertEqual(config.app_env, "prod")
        self.assertEqual(config.port, 8082)
        self.assertEqual(config.log_level, "DEBUG")

    def test_prod_secret_too_short(self):
        environment = self.valid_environment()
        environment["APP_ENV"] = "prod"
        environment["SECRET_KEY"] = "short"
        with self.assertRaisesRegex(ConfigError, "32 characters"):
            load_config(environment)

    def test_database_url_parsing(self):
        parsed = parse_database_url("postgresql://lab:password@postgres:5432/sams_shop_test")
        self.assertEqual(parsed["host"], "postgres")
        self.assertEqual(parsed["database"], "sams_shop_test")
        with self.assertRaisesRegex(ConfigError, "postgresql"):
            parse_database_url("sqlite:////tmp/shop.db")

    def test_redis_url_parsing(self):
        parsed = parse_redis_url("redis://redis:6379/15")
        self.assertEqual(parsed.hostname, "redis")
        with self.assertRaisesRegex(ConfigError, "REDIS_URL"):
            parse_redis_url("http://redis:6379")


if __name__ == "__main__":
    unittest.main()
