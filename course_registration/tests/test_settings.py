import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.test import SimpleTestCase

from course_registration.models import CourseOffering

BASE_DIR = Path(settings.BASE_DIR)


def run(args, **env_overrides):
    env = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")}
    env.update(env_overrides)
    return subprocess.run([sys.executable, *args], cwd=BASE_DIR, env=env, capture_output=True, text=True)


def load_wsgi(**env_overrides):
    return run(["-c", "import backend.wsgi"], **env_overrides)


class SettingsTest(SimpleTestCase):
    def test_wsgi_defaults_to_production_and_requires_secret_key(self):
        result = load_wsgi()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY must be set", result.stderr)

    def test_wsgi_starts_with_secret_key(self):
        self.assertEqual(load_wsgi(DJANGO_SECRET_KEY="x").returncode, 0)

    def test_manage_py_defaults_to_dev_mode(self):
        self.assertEqual(run(["manage.py", "check"]).returncode, 0)

    def test_sqlite_uses_immediate_transactions(self):
        self.assertEqual(settings.DATABASES["default"]["OPTIONS"]["transaction_mode"], "IMMEDIATE")

    def test_static_root_configured(self):
        self.assertEqual(Path(settings.STATIC_ROOT), BASE_DIR / "staticfiles")

    def test_enrolled_count_read_only_in_admin(self):
        self.assertIn("enrolled_count", admin.site._registry[CourseOffering].readonly_fields)
