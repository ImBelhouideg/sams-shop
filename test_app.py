import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-with-enough-length")
os.environ.setdefault("PORT", "5000")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_shop.db")
os.environ.setdefault("LOG_LEVEL", "INFO")

import app as shop


class ShopFunctionalTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        shop.DATABASE = os.path.join(self.temp_dir.name, "test_shop.db")
        shop.initialize_database()
        shop.SESSIONS.clear()
        shop.CARTS.clear()
        shop.app.config["TESTING"] = True
        self.client = shop.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_customer_can_add_update_and_remove_cart_items(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.get_data(as_text=True).count('class="product-card"'), 6)

        self.assertEqual(self.client.post("/cart/add/1").status_code, 302)
        self.assertEqual(self.client.post("/cart/add/1").status_code, 302)
        response = self.client.get("/cart")
        self.assertIn("$29.98", response.get_data(as_text=True))

        self.client.post("/cart/update", data={"quantity_1": "3"})
        response = self.client.get("/cart")
        self.assertIn("$44.97", response.get_data(as_text=True))

        self.client.post("/cart/remove/1")
        self.assertIn("Your cart is taking a little break", self.client.get("/cart").get_data(as_text=True))

    def test_checkout_saves_order_and_shows_confirmation(self):
        self.client.post("/cart/add/2")
        with patch.object(shop.time, "sleep") as sleep:
            response = self.client.post(
                "/checkout",
                data={"customer_name": "Taylor", "customer_email": "taylor@example.test"},
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Your order is in!", response.get_data(as_text=True))
        self.assertIn("taylor@example.test", response.get_data(as_text=True))
        sleep.assert_called_once_with(5)
        with shop.connect_db() as connection:
            order_count = connection.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            item_count = connection.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
        self.assertEqual(order_count, 1)
        self.assertEqual(item_count, 1)

    def test_checkout_rejects_empty_cart(self):
        response = self.client.post(
            "/checkout",
            data={"customer_name": "Taylor", "customer_email": "taylor@example.test"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Your cart is empty", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
