import os
import unittest
from unittest.mock import patch

import app as app_module


class ProductionBootstrapTests(unittest.TestCase):
    def test_production_requires_explicit_bootstrap_admin_secrets(self):
        names = (
            'BOOTSTRAP_ADMIN_USERNAME',
            'BOOTSTRAP_ADMIN_PASSWORD',
            'BOOTSTRAP_ADMIN_FULL_NAME',
            'BOOTSTRAP_ADMIN_EMAIL',
        )
        with patch.object(app_module, 'IS_PRODUCTION', True), patch.dict(
            os.environ, {name: '' for name in names}, clear=False
        ):
            with self.assertRaisesRegex(RuntimeError, 'bootstrap administrator secrets'):
                app_module.initial_admin_records()

    def test_production_bootstrap_uses_configured_admin_details(self):
        values = {
            'BOOTSTRAP_ADMIN_USERNAME': 'school-admin',
            'BOOTSTRAP_ADMIN_PASSWORD': 'strong-test-password',
            'BOOTSTRAP_ADMIN_FULL_NAME': 'School Administrator',
            'BOOTSTRAP_ADMIN_EMAIL': 'admin@example.test',
        }
        with patch.object(app_module, 'IS_PRODUCTION', True), patch.dict(
            os.environ, values, clear=False
        ):
            admins = app_module.initial_admin_records()

        self.assertEqual(len(admins), 1)
        self.assertEqual(admins[0]['username'], values['BOOTSTRAP_ADMIN_USERNAME'])
        self.assertEqual(admins[0]['password'], values['BOOTSTRAP_ADMIN_PASSWORD'])
        self.assertEqual(admins[0]['full_name'], values['BOOTSTRAP_ADMIN_FULL_NAME'])
        self.assertEqual(admins[0]['email'], values['BOOTSTRAP_ADMIN_EMAIL'])


if __name__ == '__main__':
    unittest.main()
