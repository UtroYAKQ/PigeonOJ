"""Installer regression tests; all Docker operations are simulated here.

The real Compose schema is independently validated by docker/check_compose.py.
"""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import install_single as installer


class InstallerTests(unittest.TestCase):
    def test_origins_and_bind(self):
        for raw in ('http://192.168.1.10:8080', 'https://oj.example.org', 'http://localhost:8080'):
            self.assertEqual(installer.normalize_origin(raw), raw)
        for invalid in ('http://user@host', 'https://host/path', 'http://host:99999', 'http://*', 'http://300.0.0.1', 'http://[::1]'):
            with self.subTest(invalid=invalid), self.assertRaises(installer.InstallError):
                installer.normalize_origin(invalid)
        with patch.object(installer, 'detect_host', return_value='192.168.1.10'):
            self.assertEqual(installer.choose_access(argparse.Namespace(origin=None, port=8080, bind=None), interactive=False),
                             ('http://192.168.1.10:8080', 8080, '0.0.0.0'))
        self.assertEqual(installer.choose_access(argparse.Namespace(origin='https://oj.example.org', port=8080, bind=None), interactive=False),
                         ('https://oj.example.org', 8080, '127.0.0.1'))

    def test_generated_secrets_and_origin_lists(self):
        data = installer.build_env('https://oj.example.org', 8080, '127.0.0.1')
        keys = ('SECRET_KEY', 'POSTGRES_PASSWORD', 'S3_ACCESS_KEY', 'S3_SECRET_KEY', 'JUDGE_INTERNAL_TOKEN', 'JUDGE_GATEWAY_TOKENS')
        self.assertEqual(len(set(data[k] for k in keys)), len(keys))
        self.assertEqual(data['JUDGE_GATEWAY_TOKENS'], data['SERVER_TOKEN'])
        self.assertTrue(all(len(data[k]) >= 32 for k in keys if k != "S3_ACCESS_KEY"))
        self.assertEqual(len(data["S3_ACCESS_KEY"]), 20)
        self.assertNotIn('BOOTSTRAP_ADMIN_PASSWORD', data)
        self.assertIn('https://oj.example.org', json.loads(data['STORAGE_PUBLIC_ORIGINS']))
        self.assertNotIn('*', json.loads(data['CORS_ORIGINS']))
        self.assertEqual(data['SERVER_ADDRESS'], 'gateway:50051')

    def test_exclusive_private_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.env'
            installer.exclusive_write(path, 'SECRET_KEY=private\n')
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                installer.exclusive_write(path, 'changed')
            self.assertEqual(path.read_text(), 'SECRET_KEY=private\n')

    def test_compose_env_does_not_inherit_conflicting_values(self):
        with patch.dict(os.environ, {'S3_PROVIDER': 'external', 'COMPOSE_PROJECT_NAME': 'existing', 'SERVER_TOKEN': 'bad', 'SECRET_KEY': 'bad'}):
            result = installer.safe_env()
        for key in ('S3_PROVIDER', 'COMPOSE_PROJECT_NAME', 'SERVER_TOKEN', 'SECRET_KEY'):
            self.assertNotIn(key, result)

    def run_install(self, folder: Path, *, resume=False, fail_migrate=False):
        calls = []
        env = folder / '.env'
        data = folder / '.docker-data'
        marker = data / 'single-install.json'
        args = argparse.Namespace(resume=resume, origin=None if resume else 'http://localhost:8080',
                                  port=None if resume else 8080, bind=None, admin_email=None if resume else 'test@example.org')
        def compose(*parts, **kwargs):
            calls.append((parts, kwargs))
            if parts == ('wait', 'migrate') and fail_migrate:
                raise installer.InstallError('migration failed')
            return 'migration-container' if parts == ('ps', '-a', '-q', 'migrate') else ''
        with (patch.multiple(installer, ROOT=folder, ENV_FILE=env, DATA=data, MARKER=marker),
              patch.object(installer, 'preflight'), patch.object(installer, 'check_port'),
              patch.object(installer, 'admin_input', return_value=('test@example.org', 'private-test-password')),
              patch.object(installer, 'compose', side_effect=compose),
              patch.object(installer, 'run', return_value='exited:0'),
              patch.object(installer, 'wait_http'), patch.object(installer, 'wait_node'),
              patch('builtins.input', return_value='yes'), contextlib.redirect_stdout(io.StringIO())):
            if fail_migrate:
                with self.assertRaisesRegex(installer.InstallError, 'migration failed'):
                    installer.install(args)
            else:
                installer.install(args)
        return calls

    def test_fresh_install_orders_migration_sandbox_bootstrap_then_frontend(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            calls = self.run_install(root)
            commands = [parts for parts, _ in calls]
            migration = commands.index(('wait', 'migrate'))
            smoke = next(i for i, parts in enumerate(commands) if parts[:2] == ('run', '--rm'))
            bootstrap = next(i for i, parts in enumerate(commands) if parts[:3] == ('exec', '-T', 'backend'))
            web = next(i for i, parts in enumerate(commands) if parts[0] == 'up' and 'frontend' in parts)
            self.assertLess(migration, smoke)
            self.assertLess(smoke, bootstrap)
            self.assertLess(bootstrap, web)
            self.assertNotIn('private-test-password', (root / '.env').read_text())
            self.assertIn('private-test-password', calls[bootstrap][1]['payload'])
            self.assertNotIn('private-test-password', str(commands[bootstrap]))
            self.assertTrue(json.loads((root / '.docker-data/single-install.json').read_text())['complete'])

    def test_failed_migration_never_opens_web_and_resume_preserves_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            calls = self.run_install(root, fail_migrate=True)
            saved = (root / '.env').read_bytes()
            self.assertFalse(any('frontend' in parts and parts[0] == 'up' for parts, _ in calls))
            self.assertFalse(json.loads((root / '.docker-data/single-install.json').read_text())['complete'])
            self.run_install(root, resume=True)
            self.assertEqual((root / '.env').read_bytes(), saved)
            self.assertTrue(json.loads((root / '.docker-data/single-install.json').read_text())['complete'])
            with self.assertRaisesRegex(installer.InstallError, '已经完成'):
                self.run_install(root, resume=True)

    def test_refuses_existing_dotenv_and_modified_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.env').write_text('existing')
            with self.assertRaisesRegex(installer.InstallError, '不会覆盖'):
                self.run_install(root)
            self.assertEqual((root / '.env').read_text(), 'existing')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.run_install(root, fail_migrate=True)
            with (root / '.env').open('a') as file:
                file.write('CHANGED=true\n')
            with self.assertRaisesRegex(installer.InstallError, '配置发生变化'):
                self.run_install(root, resume=True)


if __name__ == '__main__':
    unittest.main()
