import os
import tempfile
import unittest

from app.db_manager import DBManager


class SaveCookiePreservesFieldsTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db = DBManager(os.path.join(self._tmpdir.name, "test.db"))
        # 确保有 admin 用户供默认归属
        self.admin = self.db.get_user_by_username("admin")
        self.assertIsNotNone(self.admin)

    def tearDown(self):
        self.db.close()
        self._tmpdir.cleanup()

    def test_save_cookie_does_not_wipe_password_remark_auto_confirm(self):
        cookie_id = "acc-1"
        self.assertTrue(self.db.save_cookie(cookie_id, "cookie=first", user_id=self.admin["id"]))
        self.assertTrue(
            self.db.update_cookie_account_info(
                cookie_id,
                password="secret-pass",
                username="seller",
                user_id=self.admin["id"],
            )
        )
        with self.db.lock:
            cur = self.db.conn.cursor()
            cur.execute(
                "UPDATE cookies SET remark = ?, auto_confirm = 0 WHERE id = ?",
                ("备注A", cookie_id),
            )
            self.db.conn.commit()

        # 再次 save_cookie 只更新 value，不应抹掉 password/remark/auto_confirm
        self.assertTrue(self.db.save_cookie(cookie_id, "cookie=second", user_id=self.admin["id"]))
        details = self.db.get_cookie_details(cookie_id)
        self.assertEqual(details["value"], "cookie=second")
        self.assertEqual(details["password"], "secret-pass")
        self.assertEqual(details["remark"], "备注A")
        self.assertFalse(details["auto_confirm"])

    def test_update_cookie_account_info_refuses_foreign_owner(self):
        cookie_id = "acc-2"
        self.db.save_cookie(cookie_id, "v=1", user_id=self.admin["id"])
        # 伪造另一用户 id
        other_user_id = self.admin["id"] + 999
        ok = self.db.update_cookie_account_info(
            cookie_id,
            cookie_value="v=2",
            user_id=other_user_id,
        )
        self.assertFalse(ok)
        details = self.db.get_cookie_details(cookie_id)
        self.assertEqual(details["value"], "v=1")


if __name__ == "__main__":
    unittest.main()
