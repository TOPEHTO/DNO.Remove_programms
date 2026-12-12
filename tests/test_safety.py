"""Автономные тесты: DNF/RPM заменены моделями, пакеты не изменяются."""
import ast
import contextlib
import importlib.machinery
import importlib.util
import io
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('backend', str(ROOT / 'mos-app-remover-backend'))
spec = importlib.util.spec_from_loader(loader.name, loader)
backend = importlib.util.module_from_spec(spec)
loader.exec_module(backend)


class Package:
    def __init__(self, name):
        self.name = name

    def __str__(self):
        return self.name + '-1-1.noarch'


class Safety(unittest.TestCase):
    def test_missing_rpm_metadata_does_not_hide_packages(self):
        source = (ROOT / 'mos-app-remover-gui').read_text(encoding='utf-8')
        tree = ast.parse(source)
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'package_metadata')
        namespace = {'rpm_query': lambda args: (0, 'normal\t120\t1745600888\n'
                                                  'missing-size\t(none)\t1745600907\n'
                                                  'missing-date\t37\t(none)\n')}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<gui>', 'exec'), namespace)
        result = namespace['package_metadata']()
        self.assertEqual(result['normal'], (120, 1745600888))
        self.assertEqual(result['missing-size'], (None, 1745600907))
        self.assertEqual(result['missing-date'], (37, None))

    def test_gui_rejects_changed_batch_plan(self):
        source = (ROOT / 'mos-app-remover-gui').read_text(encoding='utf-8')
        tree = ast.parse(source)
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'same_plan')
        namespace = {}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<gui>', 'exec'), namespace)
        reviewed = {'targets': ['app', 'browser'], 'packages': ['app-1', 'browser-1', 'dep-1'],
                    'primary': ['app-1', 'browser-1'], 'dependencies': 1}
        self.assertTrue(namespace['same_plan'](reviewed, dict(reviewed)))
        altered = dict(reviewed, targets=['app'])
        self.assertFalse(namespace['same_plan'](reviewed, altered))

    def test_unknown_database_state_blocks(self):
        for status, cookie in [(1, 'valid'), (0, None), (0, '')]:
            ts = types.SimpleNamespace(openDB=lambda: status, dbCookie=lambda: cookie, closeDB=lambda: None)
            with self.assertRaises(ValueError):
                backend.database_cookie(types.SimpleNamespace(TransactionSet=lambda: ts))

    def test_nested_dnf_lock_reuses_instance(self):
        class Lock:
            count = 0
            def __enter__(self):
                self.count += 1
            def __exit__(self, *args):
                self.count -= 1
        lock = Lock()
        factory = lambda *args: lock
        module = types.SimpleNamespace(build_rpmdb_lock=factory)
        with backend.held_dnf_lock(module, '/var/lib/dnf'):
            self.assertEqual(lock.count, 1)
            with module.build_rpmdb_lock('/var/lib/dnf', True):
                self.assertEqual(lock.count, 2)
            self.assertEqual(lock.count, 1)
        self.assertEqual(lock.count, 0)
        self.assertIs(module.build_rpmdb_lock, factory)

    def test_bad_arguments(self):
        for name in ('', '-y', '--all', '*', 'app;id', '../app', 'app\n',
                     'app app2', '/tmp/a.rpm', 'a' * 201, '$(id)', 'app?'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                backend.validate_name(name)

    def test_good_arguments(self):
        for name in ('firefox', 'libreoffice-writer', 'foo.bar', 'libstdc++'):
            backend.validate_name(name)

    def test_batch_arguments_and_protection(self):
        backend.validate_targets(['editor', 'browser'])
        for names in ([], ['editor', 'editor'], ['editor', 'glibc'],
                      ['editor'] * 51):
            with self.subTest(names=names), self.assertRaises(ValueError):
                backend.validate_targets(names)
        with self.assertRaises(ValueError):
            backend.check_plan({'editor', 'browser'}, [Package('editor')], [])

    def test_critical_targets(self):
        for name in ('glibc', 'glibc-devel', 'mos-desktop', 'systemd-libs',
                     'rpm', 'dnf', 'epm', 'bash', 'python3.11', 'kernel-desktop',
                     'polkit', 'dno-remove-programms'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                backend.validate_name(name)

    def test_transitive_critical(self):
        with self.assertRaises(ValueError):
            backend.check_plan('app', [Package('app'), Package('glibc')], [])

    def test_install_rejected(self):
        with self.assertRaises(ValueError):
            backend.check_plan('app', [Package('app')], [Package('new')])

    def test_missing_target(self):
        for removed in ([], [Package('other')]):
            with self.assertRaises(ValueError):
                backend.check_plan('app', removed, [])

    def test_many_dependencies(self):
        backend.check_plan('app', [Package('app')] + [Package('dep' + str(i)) for i in range(6)], [])

    def test_blacklists_match(self):
        tree = ast.parse((ROOT / 'mos-app-remover-gui').read_text(encoding='utf-8'))
        value = next(ast.literal_eval(n.value) for n in tree.body
                     if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'BLOCKED' for t in n.targets))
        self.assertEqual(backend.BLOCKED, value)

    def test_policy(self):
        root = ET.parse(ROOT / 'ru.mos.app-remover.policy').getroot()
        action = root.find('action')
        self.assertEqual(action.findtext('defaults/allow_active'), 'auth_admin')
        self.assertEqual(action.findtext('defaults/allow_any'), 'no')
        self.assertEqual(action.findtext('defaults/allow_inactive'), 'no')
        self.assertIn('$(command_line)', action.findtext('message'))
        self.assertEqual(action.find('annotate').text, '/usr/libexec/mos-app-remover-backend')

    def test_isolated_interpreters(self):
        for filename in ('mos-app-remover-gui', 'mos-app-remover-backend'):
            source = (ROOT / filename).read_text(encoding='utf-8')
            self.assertEqual(source.splitlines()[0], '#!/usr/bin/python3 -I')
            compile(source, filename, 'exec')


class Protocol(unittest.TestCase):
    def run_model(self, response=b'CONFIRM\n', changed=False, ready=True,
                  removal=('app', 'dep'), critical=(), preview=False,
                  targets=('app',)):
        class Base:
            def __init__(self):
                self.conf = types.SimpleNamespace(read=lambda path: None,
                    installroot='/', tsflags=[], persistdir='/var/lib/dnf')
                self.transaction = types.SimpleNamespace(
                    remove_set=[Package(n) for n in removal], install_set=[])
                self.executed = False
                self.targets = []
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def fill_sack(self, **kwargs):
                self.sack_options = kwargs
            def remove(self, name, forms):
                self.targets.append(name)
            def resolve(self, **kwargs):
                pass
            def do_transaction(self):
                self.executed = True
        base = Base()
        dnf = types.ModuleType('dnf')
        lock = types.ModuleType('dnf.lock')
        lock.build_rpmdb_lock = lambda *args: contextlib.nullcontext()
        dnf.lock = lock
        dnf.Base = lambda: base
        cookies = iter(['before', 'after' if changed else 'before'])
        rpm = types.ModuleType('rpm')
        rpm.TransactionSet = lambda: types.SimpleNamespace(
            openDB=lambda: 0, closeDB=lambda: None,
            dbCookie=lambda: next(cookies),
            dbMatch=lambda *args: [{'name': n} for n in critical])
        hawkey = types.ModuleType('hawkey')
        hawkey.FORM_NAME = 1
        events = []
        with patch.dict(sys.modules, {'dnf': dnf, 'dnf.lock': lock, 'rpm': rpm, 'hawkey': hawkey}), \
             patch.object(backend.sys, 'stdin', types.SimpleNamespace(buffer=io.BytesIO(response))), \
             patch.object(backend.select, 'select', return_value=([1] if ready else [], [], [])):
            try:
                backend.execute(targets, events.append, preview=preview)
            except ValueError:
                events.append({'type': 'rejected'})
        return base, events

    def test_confirm(self):
        base, events = self.run_model()
        self.assertTrue(base.executed)
        self.assertEqual([e['type'] for e in events], ['plan', 'running', 'done'])
        self.assertEqual(events[0]['packages'], ['app-1-1.noarch', 'dep-1-1.noarch'])
        self.assertEqual(events[0]['dependencies'], 1)
        self.assertFalse(base.sack_options['load_available_repos'])

    def test_batch_uses_one_transaction(self):
        base, events = self.run_model(removal=('app', 'browser', 'dep'),
                                      targets=('app', 'browser'))
        self.assertTrue(base.executed)
        self.assertEqual(base.targets, ['app', 'browser'])
        self.assertEqual(events[0]['targets'], ['app', 'browser'])
        self.assertEqual(events[0]['primary'], ['app-1-1.noarch', 'browser-1-1.noarch'])
        self.assertEqual(events[0]['dependencies'], 1)

    def test_batch_blocks_protected_dependency(self):
        base, events = self.run_model(removal=('app', 'browser', 'systemd'),
                                      targets=('app', 'browser'))
        self.assertFalse(base.executed)
        self.assertEqual(events, [{'type': 'rejected'}])

    def test_preview_cannot_commit_even_with_confirmation(self):
        base, events = self.run_model(preview=True)
        self.assertFalse(base.executed)
        self.assertEqual([e['type'] for e in events], ['plan'])
        self.assertEqual(events[0]['primary'], ['app-1-1.noarch'])

    def test_cancel_eof_invalid(self):
        for response in (b'CANCEL\n', b'', b'yes\n', b'CONFIRM other\n'):
            with self.subTest(response=response):
                base, events = self.run_model(response)
                self.assertFalse(base.executed)
                self.assertEqual(events[-1]['type'], 'cancelled')

    def test_timeout(self):
        base, events = self.run_model(ready=False)
        self.assertFalse(base.executed)
        self.assertEqual(events[-1]['type'], 'cancelled')

    def test_changed_database(self):
        base, events = self.run_model(changed=True)
        self.assertFalse(base.executed)
        self.assertEqual(events[-1]['type'], 'rejected')

    def test_transitive_block_before_plan(self):
        base, events = self.run_model(removal=('app', 'systemd'))
        self.assertFalse(base.executed)
        self.assertEqual(events, [{'type': 'rejected'}])

    def test_critical_owner_before_plan(self):
        base, events = self.run_model(removal=('app', 'custom-runtime'), critical=('custom-runtime',))
        self.assertFalse(base.executed)
        self.assertEqual(events, [{'type': 'rejected'}])


if __name__ == '__main__':
    unittest.main()
