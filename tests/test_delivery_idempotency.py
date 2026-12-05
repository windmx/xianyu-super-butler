import os
import tempfile
import unittest

from app.db_manager import DBManager


class DeliveryIdempotencyTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmpdir.name, "test.db")
        self.db = DBManager(self.db_path)

    def tearDown(self):
        self.db.close()
        self._tmpdir.cleanup()

    def test_claim_finish_release(self):
        self.assertEqual(self.db.claim_order_delivery("o1", "c1"), "proceed")
        self.assertEqual(self.db.claim_order_delivery("o1", "c1"), "skip")

        record = self.db.get_delivery_record("o1")
        self.assertIsNotNone(record)
        self.assertEqual(record["status"], "claimed")

        self.assertTrue(self.db.release_order_delivery("o1"))
        self.assertIsNone(self.db.get_delivery_record("o1"))

        self.assertEqual(self.db.claim_order_delivery("o1", "c1"), "proceed")
        self.assertTrue(self.db.finish_order_delivery("o1", "sent", ["card-a"]))
        record = self.db.get_delivery_record("o1")
        self.assertEqual(record["status"], "sent")
        self.assertEqual(record["contents"], ["card-a"])
        # claimed-only release should not delete finished records
        self.assertFalse(self.db.release_order_delivery("o1"))
        self.assertEqual(self.db.get_delivery_record("o1")["status"], "sent")

    def test_can_auto_delivery_via_record_and_system_shipped(self):
        # 准备 cookie + order
        self.db.save_cookie("cookie-a", "v=1", user_id=1)
        self.db.insert_or_update_order(
            order_id="ord-shipped",
            cookie_id="cookie-a",
            order_status="pending_ship",
            system_shipped=True,
        )

        class FakeLive:
            def __init__(self, db):
                self.cookie_id = "cookie-a"
                self.delivery_sent_orders = set()
                self.delivery_blocked_orders = set()
                self.last_delivery_time = {}
                self.delivery_cooldown = 0

            def can_auto_delivery(self, order_id: str) -> bool:
                if order_id in self.delivery_sent_orders:
                    return False
                if order_id in self.delivery_blocked_orders:
                    return False
                record = self_db.get_delivery_record(order_id)
                if record and record.get("status") in {"claimed", "sent", "manual"}:
                    return False
                order = self_db.get_order_by_id(order_id)
                if order and order.get("system_shipped"):
                    return False
                return True

        self_db = self.db
        live = FakeLive(self.db)
        self.assertFalse(live.can_auto_delivery("ord-shipped"))

        self.db.finish_order_delivery("ord-manual", "manual")
        self.assertFalse(live.can_auto_delivery("ord-manual"))

        self.assertTrue(live.can_auto_delivery("ord-fresh"))


if __name__ == "__main__":
    unittest.main()
