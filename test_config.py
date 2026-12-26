import unittest

from config import ConfigError, load_config, parse_database_url


class ConfigTests(unittest.TestCase):
    def valid_environment(self):
        return {
            "APP_ENV": "dev",
            "SECRET_KEY": "test-development-secret",
            "PORT": "8081",
            "DATABASE_URL": "sqlite:////tmp/sams-shop-test.db",
            "EMAIL_HOST": "EMAIL_HOST_PLACEHOLDER",
            "EMAIL_USERNAME": "EMAIL_USERNAME_PLACEHOLDER",
            "EMAIL_PASSWORD": "EMAIL_PASSWORD_PLACEHOLDER",
            "LOG_LEVEL": "DEBUG",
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
        self.assertEqual(parse_database_url("sqlite:////tmp/shop.db"), "/tmp/shop.db")
        with self.assertRaisesRegex(ConfigError, "DATABASE_URL"):
            parse_database_url("postgresql://user:password@example.test/shop")


if __name__ == "__main__":
    unittest.main()
