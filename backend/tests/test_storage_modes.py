import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class StorageModes(unittest.TestCase):
    def test_dedicated_test_directory_overrides_both_database_urls(self):
        from database import get_database_url
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "APP_ENV": "test", "DATABASE_URL": "sqlite:///development.db",
            "LIBRAVOICE_PRODUCTION_DATABASE_URL": "postgresql://unreachable",
            "LIBRAVOICE_TEST_DIRECTORY": directory,
        }, clear=True):
            self.assertEqual(get_database_url(), "sqlite:///" + (Path(directory).resolve() / "library.db").as_posix())

    def test_hosted_environments_reject_development_storage(self):
        from database import get_database_url
        for mode in ("test", "staging", "production"):
            with self.subTest(mode=mode), patch.dict(os.environ, {
                    "APP_ENV":mode, "DATABASE_URL":"sqlite:///development.db"}, clear=True):
                with self.assertRaises(RuntimeError):
                    get_database_url()
