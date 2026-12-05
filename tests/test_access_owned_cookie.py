# -*- coding: utf-8 -*-
"""require_owned_cookie 归属校验。"""

import os
import tempfile
import unittest
from unittest import mock

from fastapi import HTTPException

from app.access import require_owned_cookie
from app.db_manager import DBManager


class RequireOwnedCookieTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.db = DBManager(os.path.join(self._temp.name, "access.db"))
        self.db.save_cookie("mine", "c1", user_id=1)
        self.db.save_cookie("theirs", "c2", user_id=2)
        self._patch = mock.patch("app.db_manager.db_manager", self.db)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        try:
            self.db.conn.close()
        finally:
            self._temp.cleanup()

    def test_owner_can_access(self):
        details = require_owned_cookie("mine", {"user_id": 1, "username": "a"})
        self.assertEqual(details["id"], "mine")

    def test_other_user_forbidden(self):
        with self.assertRaises(HTTPException) as ctx:
            require_owned_cookie("theirs", {"user_id": 1, "username": "a"})
        self.assertEqual(ctx.exception.status_code, 403)

    def test_missing_forbidden(self):
        with self.assertRaises(HTTPException) as ctx:
            require_owned_cookie("ghost", {"user_id": 1, "username": "a"})
        self.assertEqual(ctx.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
