"""Environment contract tests; never connect to a database or load local secrets."""
import os
from pathlib import Path
import subprocess
import sys
import unittest


class EnvironmentSettingsTests(unittest.TestCase):
    def settings_process(self, expression, **overrides):
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHON_DOTENV_DISABLED": "1",
            "SECRET_KEY": "test-only-" + "abcdefghij" * 6,
            "RENDER": "true",
            "RENDER_EXTERNAL_HOSTNAME": "altair-staging.onrender.com",
            "DATABASE_URL": "postgresql://test:test@localhost:5432/unused",
            "GOOGLE_CLIENT_ID": "test",
            "GOOGLE_CLIENT_SECRET": "test",
        }
        env.update(overrides)
        return subprocess.run(
            [sys.executable, "-c", "from Altair import settings as s; " + expression],
            cwd=Path(__file__).resolve().parents[2], env=env,
            capture_output=True, text=True,
        )

    def test_staging_defaults(self):
        result = self.settings_process(
            "assert not s.DEBUG and not s.DEV_LOGIN_ENABLED; "
            "assert s.DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql'; "
            "assert s.DATABASES['default']['OPTIONS']['sslmode'] == 'require'; "
            "assert s.SECURE_SSL_REDIRECT and s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE; "
            "assert s.SECURE_PROXY_SSL_HEADER == ('HTTP_X_FORWARDED_PROTO', 'https'); "
            "assert 'altair-staging.onrender.com' in s.ALLOWED_HOSTS; "
            "assert 'https://altair-staging.onrender.com' in s.CSRF_TRUSTED_ORIGINS",
            DEV_LOGIN_ENABLED="true",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_staging_configuration_fails_closed(self):
        for overrides, expected in [
            ({"SECRET_KEY": ""}, "SECRET_KEY is required"),
            ({"SECRET_KEY": "short"}, "random SECRET_KEY"),
            ({"DATABASE_URL": ""}, "DATABASE_URL is required"),
            ({"DATABASE_URL": "sqlite:///db.sqlite3"}, "must point to PostgreSQL"),
            ({"DEBUG": "true"}, "DEBUG must be false on Render"),
            ({"ALLOWED_HOSTS": "*"}, "explicit ALLOWED_HOSTS"),
        ]:
            with self.subTest(overrides=overrides):
                result = self.settings_process("", **overrides)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_local_sqlite_and_dev_login_opt_in(self):
        for enabled in ("false", "true"):
            result = self.settings_process(
                "assert s.DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3'; "
                f"assert s.DEV_LOGIN_ENABLED is {enabled == 'true'}",
                RENDER="false", DEBUG="true", DATABASE_URL="",
                DEV_LOGIN_ENABLED=enabled,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_cloudinary_media_configuration(self):
        result = self.settings_process(
            "assert s.STORAGES['default']['BACKEND'] == 'cloudinary_storage.storage.MediaCloudinaryStorage'; "
            "assert s.CLOUDINARY_STORAGE['SECURE'] is True; "
            "assert s.STORAGES['staticfiles']['BACKEND'] == 'whitenoise.storage.CompressedManifestStaticFilesStorage'",
            CLOUDINARY_CLOUD_NAME="test-cloud", CLOUDINARY_API_KEY="test-key",
            CLOUDINARY_API_SECRET="test-secret",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_partial_cloudinary_credentials_fail_closed(self):
        result = self.settings_process("", CLOUDINARY_CLOUD_NAME="test-cloud")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Set CLOUDINARY_CLOUD_NAME", result.stderr)

    def test_local_media_without_cloudinary(self):
        result = self.settings_process(
            "assert s.STORAGES['default']['BACKEND'] == 'django.core.files.storage.FileSystemStorage'"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
