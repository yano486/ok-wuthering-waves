"""Exercise the portable updater against real local Git repositories."""

import importlib.util
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'genshin_updates.py'


class PortableUpdateTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.exists(), 'The portable update integration is missing')
        spec = importlib.util.spec_from_file_location('genshin_updates_test', SCRIPT)
        self.updates = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.updates)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / 'source'
        self.source.mkdir()
        self.git('init', str(self.source))
        self.git('-C', str(self.source), 'config', 'user.name', 'Update test')
        self.git('-C', str(self.source), 'config', 'user.email', 'update-test@example.invalid')
        self.write_version('Genshin-v3.8.18.3', 'first')
        self.app = self.base / 'Genshin'
        self.environment = self.app / 'data/apps/Genshin'
        self.working = self.environment / 'working'
        self.working.mkdir(parents=True)
        self.git('-C', str(self.source), 'archive', '--format=tar', '-o', str(self.base / 'source.tar'), 'HEAD')
        import tarfile
        with tarfile.open(self.base / 'source.tar') as archive:
            archive.extractall(self.working, filter='data')

    def git(self, *args):
        result = subprocess.run(['git', *args], check=True, capture_output=True, text=True)
        return result.stdout.strip()

    def write_version(self, version, content):
        (self.source / 'main.py').write_text(content, encoding='utf-8')
        (self.source / 'pyappify.yml').write_text('name: Genshin\nprofiles:\n  - name: China\n    main_script: main.py\n', encoding='utf-8')
        self.git('-C', str(self.source), 'add', '.')
        self.git('-C', str(self.source), 'commit', '-m', version)
        self.git('-C', str(self.source), 'tag', version)

    def prepare(self):
        self.updates.create_update_repository(self.source, self.environment / 'repo', 'Genshin-v3.8.18.3')
        self.git('-C', str(self.environment / 'repo'), 'remote', 'set-url', 'origin', self.source.as_uri())

    def test_prepared_package_has_a_real_managed_repository_at_its_version(self):
        from pyappify import standalone

        self.prepare()
        repo_path = standalone.find_repo_path(str(self.working), environ={})
        self.assertEqual(Path(repo_path), self.environment / 'repo')
        self.assertTrue(standalone.is_launcher_layout(repo_path))
        with standalone.open_repo(repo_path) as repo:
            self.assertEqual(standalone.head_version(repo), 'Genshin-v3.8.18.3')
        self.assertEqual(self.git('-C', repo_path, 'rev-parse', 'HEAD'), self.git('-C', str(self.source), 'rev-parse', 'HEAD'))

    def test_versions_exclude_upstream_and_incompatible_old_portable_tags(self):
        from pyappify import standalone

        self.prepare()
        self.write_version('v99.0.0', 'original upstream')
        self.write_version('Genshin-v3.8.18.2', 'old portable without the updater')
        self.write_version('Genshin-v3.8.19.3', 'second')
        repo_path = str(self.environment / 'repo')
        with patch.object(self.updates, 'REPOSITORY', self.source.as_uri()):
            self.updates.fetch_tags(repo_path)
        versions = standalone.list_versions(repo_path, 10, True)
        self.assertEqual([item['version'] for item in versions], ['Genshin-v3.8.19.3', 'Genshin-v3.8.18.3'])
        self.assertEqual(self.git('-C', repo_path, 'tag', '--list'), 'Genshin-v3.8.18.3\nGenshin-v3.8.19.3')

    def test_new_dot_one_release_is_updateable_without_offering_historical_dot_one(self):
        from pyappify import standalone

        self.prepare()
        self.write_version('Genshin-v3.8.17.1', 'historical package without updater')
        self.write_version('Genshin-v3.8.19.1', 'new package with updater')
        repo_path = str(self.environment / 'repo')
        with patch.object(self.updates, 'REPOSITORY', self.source.as_uri()):
            self.updates.fetch_tags(repo_path)
        versions = standalone.list_versions(repo_path, 10, True)
        self.assertEqual([item['version'] for item in versions],
                         ['Genshin-v3.8.19.1', 'Genshin-v3.8.18.3'])

    def test_new_dot_one_release_can_be_installed(self):
        self.prepare()
        self.write_version('Genshin-v3.8.19.1', 'new upstream release with updater')
        from pyappify import standalone, standalone_updater

        repo_path = str(self.environment / 'repo')
        with patch.object(self.updates, 'REPOSITORY', self.source.as_uri()), patch.object(standalone, 'fetch_tags', self.updates.fetch_tags):
            job = standalone.prepare_update_job('Genshin-v3.8.19.1', repo_path=repo_path,
                                                app_version='Genshin-v3.8.18.3', app_profile='China')
        self.assertTrue(standalone_updater.run_job(job, logging.getLogger('genshin-update-test')))
        self.assertEqual((self.working / 'main.py').read_text(encoding='utf-8'),
                         'new upstream release with updater')

    def test_real_update_and_rollback_preserve_user_configuration(self):
        from pyappify import standalone, standalone_updater

        self.prepare()
        self.write_version('Genshin-v3.8.19.3', 'second')
        settings = self.working / 'configs/account.json'
        settings.parent.mkdir()
        settings.write_text('{"account": "private fixture", "language": "zh_CN"}', encoding='utf-8')
        before = settings.read_bytes()
        repo_path = str(self.environment / 'repo')
        previous = self.git('-C', repo_path, 'rev-parse', 'HEAD')
        with patch.object(self.updates, 'REPOSITORY', self.source.as_uri()), patch.object(standalone, 'fetch_tags', self.updates.fetch_tags):
            job = standalone.prepare_update_job('Genshin-v3.8.19.3', repo_path=repo_path, app_version='Genshin-v3.8.18.3', app_profile='China')
        self.assertEqual(job['previous_commit'], previous)
        log = logging.getLogger('genshin-update-test')
        self.assertTrue(standalone_updater.run_job(job, log))
        self.assertEqual((self.working / 'main.py').read_text(), 'second')
        self.assertEqual(settings.read_bytes(), before)
        self.assertTrue(standalone_updater.rollback(repo_path, previous, log))
        self.assertEqual((self.working / 'main.py').read_text(), 'first')
        self.assertEqual(settings.read_bytes(), before)

    def test_unauthorized_update_origin_fails_before_fetching(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'origin'):
            self.updates.fetch_tags(str(self.environment / 'repo'))

    def test_package_finishing_replaces_offline_metadata_and_fixed_version(self):
        spec = importlib.util.spec_from_file_location('genshin_finish_test', ROOT / '.github/genshin/customize.py')
        customizer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(customizer)
        (self.source / 'genshin_updates.py').write_bytes(SCRIPT.read_bytes())
        self.git('-C', str(self.source), 'add', '.')
        self.git('-C', str(self.source), 'commit', '-m', 'Portable update support')
        metadata = self.environment / 'app.json'
        metadata.write_text('{"name":"Genshin","profiles":[{"name":"China","git_url":"","admin":true}]}', encoding='utf-8')
        command = '@echo off\r\nset "PYAPPIFY_APP_VERSION=Genshin-v3.8.18.2"\r\nset "PYAPPIFY_APP_STARTING_VERSION=Genshin-v3.8.18.2"\r\nstart "" Genshin.exe %*\r\n'
        result = customizer.prepare_portable_updates(self.environment, command, self.source, 'Genshin-v3.8.18.3')
        import json
        config = json.loads(metadata.read_text())
        self.assertEqual(config['profiles'], [{'name': 'China', 'git_url': 'https://github.com/yano486/ok-wuthering-waves.git', 'admin': True}])
        self.assertNotIn('=Genshin-v3.8.18.2', result)
        self.assertIn('Genshin.exe %*', result)
        self.assertEqual((self.working / 'pyappify.yml').read_bytes(), (self.source / 'pyappify.yml').read_bytes())
        self.assertEqual(self.git('-C', str(self.environment / 'repo'), 'remote', 'get-url', 'origin'), 'https://github.com/yano486/ok-wuthering-waves.git')

    def test_update_snapshot_contains_only_deployed_files_and_is_repeatable(self):
        spec = importlib.util.spec_from_file_location('genshin_snapshot_test', ROOT / '.github/genshin/customize.py')
        customizer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(customizer)
        self.assertTrue(hasattr(customizer, 'prepare_update_source'), 'A deployment-only update snapshot is missing')
        (self.source / 'development-only.bin').write_bytes(b'do not ship')
        snapshots = [self.base / 'snapshot-one', self.base / 'snapshot-two']
        for snapshot in snapshots:
            customizer.prepare_update_source(self.working, snapshot, self.source, 'Genshin-v3.8.18.3')
            self.assertEqual(self.git('-C', str(snapshot), 'ls-tree', '-r', '--name-only', 'HEAD'), 'main.py\npyappify.yml')
            self.assertIn(self.git('-C', str(self.source), 'rev-parse', 'HEAD'), self.git('-C', str(snapshot), 'log', '-1', '--format=%B'))
            self.assertEqual(self.git('-C', str(snapshot), 'tag', '--list'), 'Genshin-v3.8.18.3')
        self.assertEqual(self.git('-C', str(snapshots[0]), 'rev-parse', 'HEAD'), self.git('-C', str(snapshots[1]), 'rev-parse', 'HEAD'))

    def test_relaunch_version_is_read_from_updated_repository(self):
        self.prepare()
        self.write_version('Genshin-v3.8.19.3', 'second')
        from pyappify import standalone, standalone_updater

        repo_path = str(self.environment / 'repo')
        with patch.object(self.updates, 'REPOSITORY', self.source.as_uri()):
            self.updates.fetch_tags(repo_path)
        standalone_updater.apply_version(repo_path, 'Genshin-v3.8.19.3', 'China', logging.getLogger('genshin-update-test'))
        environment = os.environ.copy()
        for key in ('PYAPPIFY_APP_VERSION', 'PYAPPIFY_APP_STARTING_VERSION', 'PYAPPIFY_VERSION', 'PYAPPIFY_EXECUTABLE', 'PYAPPIFY_REPO_PATH'):
            environment.pop(key, None)
        result = subprocess.run([sys.executable, '-c', 'import pyappify; print(pyappify.app_version)'], cwd=self.working, env=environment, capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), 'Genshin-v3.8.19.3')

    def test_application_api_and_update_button_recognize_newer_custom_release(self):
        import json
        self.prepare()
        self.write_version('Genshin-v3.8.19.3', 'second')
        (self.working / 'genshin_updates.py').write_bytes(SCRIPT.read_bytes())
        environment = os.environ.copy()
        for key in ('PYAPPIFY_APP_VERSION', 'PYAPPIFY_APP_STARTING_VERSION', 'PYAPPIFY_VERSION', 'PYAPPIFY_EXECUTABLE', 'PYAPPIFY_REPO_PATH'):
            environment.pop(key, None)
        environment['QT_QPA_PLATFORM'] = 'offscreen'
        code = f'''import json, genshin_updates, pyappify
genshin_updates.REPOSITORY = {self.source.as_uri()!r}
genshin_updates.install_updates()
versions = pyappify.get_version_list()
assert pyappify.is_greater_version('Genshin-v3.8.19.3', 'Genshin-v3.8.18.3')
assert not pyappify.is_greater_version('Genshin-v3.8.18.3', 'Genshin-v3.8.19.3')
from PySide6.QtWidgets import QApplication
from ok.ui.qt.about.UpdateCard import UpdateCard
app = QApplication([])
card = UpdateCard(pyappify.app_version, pyappify)
card._apply_versions((True, versions))
assert card.update_button.isEnabled(), 'The newer Genshin version cannot be selected for update'
try:
    pyappify.update_to_version('v99.0.0')
except ValueError:
    pass
else:
    raise AssertionError('The upstream version was accepted')
print(json.dumps(versions))
'''
        result = subprocess.run([sys.executable, '-c', code], cwd=self.working, env=environment, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        versions = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual([item['version'] for item in versions], ['Genshin-v3.8.19.3', 'Genshin-v3.8.18.3'])
        self.assertTrue(all('relation' not in item for item in versions))

    def test_update_card_shows_localized_upstream_notes_for_custom_versions(self):
        self.prepare()
        (self.source / 'CHANGELOG.md').write_text(
            '# Changelog\n\n## v3.8.19 (2026-12-01)\n'
            '- Fixed combat stalling.\n- Improved reward recognition.\n', encoding='utf-8')
        (self.source / 'CHANGELOG.zh-CN.md').write_text(
            '# Changelog\n\n## v3.8.19 (2026-12-01)\n'
            '- 修复战斗卡顿。\n- 改善奖励识别。\n', encoding='utf-8')
        self.write_version('Genshin-v3.8.19.3', 'new upstream release')
        self.write_version('Genshin-v3.8.19.4', 'same upstream, new customization')
        (self.working / 'genshin_updates.py').write_bytes(SCRIPT.read_bytes())
        environment = os.environ.copy()
        for key in ('PYAPPIFY_APP_VERSION', 'PYAPPIFY_APP_STARTING_VERSION', 'PYAPPIFY_VERSION', 'PYAPPIFY_EXECUTABLE', 'PYAPPIFY_REPO_PATH'):
            environment.pop(key, None)
        environment['QT_QPA_PLATFORM'] = 'offscreen'
        code = f'''from unittest.mock import patch
import genshin_updates, pyappify
genshin_updates.REPOSITORY = {self.source.as_uri()!r}
genshin_updates.install_updates()
versions = pyappify.get_version_list()
expected_english = ['Fixed combat stalling.', 'Improved reward recognition.']
expected_chinese = ['修复战斗卡顿。', '改善奖励识别。']
for version in ('Genshin-v3.8.19.3', 'Genshin-v3.8.19.4'):
    entry = next(item for item in versions if item['version'] == version)
    assert pyappify.entry_notes(entry, 'zh_CN') == expected_chinese, entry
    assert pyappify.entry_notes(entry, 'en_US') == expected_english, entry
    assert pyappify.entry_notes(entry, 'ja_JP') == expected_english, entry
notes = pyappify.calculate_update_notes(versions, 'Genshin-v3.8.19.3', 'Genshin-v3.8.19.4', language='zh_CN')
assert notes == expected_chinese, notes
from PySide6.QtWidgets import QApplication
from ok.ui.qt.about.UpdateCard import UpdateCard
app = QApplication([])
with patch('ok.ui.qt.about.UpdateCard._ui_locale', return_value='zh_CN'):
    card = UpdateCard('Genshin-v3.8.19.3', pyappify)
    card._apply_versions((True, versions))
    assert card.notes_edit.toPlainText() == '• 修复战斗卡顿。\\n• 改善奖励识别。', card.notes_edit.toPlainText()
    assert card.update_button.isEnabled()
    card.version_combo.setCurrentIndex(1)
    assert card.notes_edit.toPlainText() == '• 修复战斗卡顿。\\n• 改善奖励识别。', card.notes_edit.toPlainText()
    assert not card.update_button.isEnabled()
'''
        result = subprocess.run([sys.executable, '-c', code], cwd=self.working, env=environment,
                                capture_output=True, text=True, encoding='utf-8', timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
