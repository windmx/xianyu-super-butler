import os
import tempfile
import unittest

from fastapi import HTTPException

from app.access import require_owned_cookie
from app.db_manager import DBManager
import app.db_manager as db_mod


class RequireOwnedCookieTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db = DBManager(os.path.join(self._tmpdir.name, "test.db"))
        self._orig = db_mod.db_manager
        db_mod.db_manager = self.db
        self.admin = self.db.get_user_by_username("admin")
        self.db.save_cookie("mine", "v=1", user_id=self.admin["id"])

    def tearDown(self):
        db_mod.db_manager = self._orig
        self.db.close()
        self._tmpdir.cleanup()

    def test_owner_ok(self):
        details = require_owned_cookie("mine", {"user_id": self.admin["id"]})
        self.assertEqual(details["id"], "mine")

    def test_other_user_forbidden(self):
        with self.assertRaises(HTTPException) as ctx:
            require_owned_cookie("mine", {"user_id": self.admin["id"] + 1})
        self.assertEqual(ctx.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
