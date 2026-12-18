import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


SCRIPT = Path(__file__).with_name('customize.py')


def load_customizer():
    spec = importlib.util.spec_from_file_location('genshin_customizer', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CustomizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.customizer = load_customizer() if SCRIPT.exists() else None

    def fixture(self):
        files = {
            'config.py': '''version = "dev"
config = {
    'gui_title': 'OK-WW',
    'log_file': 'logs/ok-ww.log',
    'error_log_file': 'logs/ok-ww_error.log',
    'launcher_log_file': 'logs/launcher.log',
    'launcher_error_log_file': 'logs/launcher_error.log',
    'windows': {'exe': 'Client-Win64-Shipping.exe', 'hwnd_class': 'UnrealWindow'},
    'game_name': 'Wuthering Waves',
    'about': 'Copyright ok-oldking; free open source software',
    'links': {'default': {'github': 'https://github.com/ok-oldking/ok-wuthering-waves', 'faq': 'https://ok-script.com/ok-ww'}},
    'update_pyappify': {'zip_url': 'https://upstream.invalid/ok-ww.zip'},
}
''',
            'pyappify.yml': '''name: "ok-ww"
website: "http://ok-script.com/ok-ww"
profiles:
  - name: "China"
    git_url: "https://cnb.cool/ok-oldking/ok-ww-update2.git"
    admin: true
    main_script: "main.py"
    requires_python: "3.12"
    use_pythonw: true
''',
            'pyproject.toml': '[project]\nname = "ok-ww"\nversion = "0.0.1"\n',
            'setup.py': 'import setuptools\nsetuptools.setup(name="ok-ww", author="ok-oldking")\n',
            'main.py': "if __name__ == '__main__':\n    from config import config\n    print(config)\n",
            'deploy.txt': 'src\nassets\nconfig.py\nmain.py\nrequirements.txt\nicons\ni18n\npyappify.yml\nok\npyappify\nok-ww.exe\n',
            'requirements.txt': 'ok-script==3.0.15b2\n',
            'LICENSE.txt': 'Copyright ok-oldking\nGNU AFFERO GENERAL PUBLIC LICENSE\n',
            'genshin_identity.py': 'def install_identity():\n    return None\n',
            'genshin_updates.py': 'def install_updates():\n    return None\n',
            'GENSHIN.md': 'Genshin portable build\n',
            'README.md': '<img alt="ok-ww logo">\n    ok-ww\nhttps://ok-script.com/ok-ww\n在 ok-ww 的设置中使用最新版本的 `ok-ww`。在 `ok-ww` 设置中继续操作。\n[ok-ww-characters](.agents/skills/ok-ww-characters/SKILL.md)\nhttps://ok-script.com/community/?project=ok-ww\n',
            'CHANGELOG.md': '- ok-ww update\n',
            'src/char/BaseChar.py': "message = 'ok-ww settings'\n",
            'src/task/EnhanceEchoTask.py': "message = '游戏与okww语言'\n",
            'src/task/FiveToOneTask.py': "message = '游戏与okww语言'\n",
            'src/__init__.py': '',
            'assets/template.txt': 'game template',
            'icons/icon.png': 'icon fixture',
            'i18n/zh_CN/test.txt': 'original translations',
        }
        for name, content in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')

    def test_customization_changes_app_identity_but_preserves_game_and_attribution(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        self.fixture()
        self.customizer.customize(self.root, 'Genshin-v3.8.18.1')
        namespace = {}
        exec((self.root / 'config.py').read_text(encoding='utf-8'), namespace)
        config = namespace['config']
        self.assertEqual(config['gui_title'], 'Genshin')
        self.assertEqual(config['log_file'], 'logs/Genshin.log')
        self.assertEqual(config['windows'], {'exe': 'Client-Win64-Shipping.exe', 'hwnd_class': 'UnrealWindow'})
        self.assertEqual(config['game_name'], 'Wuthering Waves')
        self.assertEqual(config['about'], 'Copyright ok-oldking; free open source software')
        self.assertEqual(config['update_pyappify'], {})
        self.assertEqual(namespace['version'], 'Genshin-v3.8.18.1')
        self.assertEqual(config['links']['default']['github'], 'https://github.com/yano486/ok-wuthering-waves')
        self.assertEqual(config['links']['default']['faq'], 'https://github.com/yano486/ok-wuthering-waves/releases')
        self.assertIn('author="ok-oldking"', (self.root / 'setup.py').read_text())
        readme = (self.root / 'README.md').read_text(encoding='utf-8')
        self.assertIn('Genshin', readme)
        self.assertNotIn('alt="ok-ww logo"', readme)
        self.assertNotIn('\n    ok-ww\n', readme)
        self.assertNotIn('在 ok-ww 的', readme)
        self.assertNotIn('`ok-ww` 的', readme)
        self.assertNotIn('最新版本的 `ok-ww`', readme)
        self.assertNotIn('在 `ok-ww` 设置', readme)
        self.assertNotIn('project=ok-ww', readme)
        self.assertNotIn('ok-ww', (self.root / 'CHANGELOG.md').read_text(encoding='utf-8'))
        self.assertNotIn('okww', (self.root / 'src/task/EnhanceEchoTask.py').read_text(encoding='utf-8'))
        self.assertNotIn('okww', (self.root / 'src/task/FiveToOneTask.py').read_text(encoding='utf-8'))
        self.assertNotIn('ok-ww', (self.root / 'src/char/BaseChar.py').read_text(encoding='utf-8'))

    def test_customization_keeps_full_package_updates_on_the_genshin_fork(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        self.fixture()
        path = self.root / 'pyappify.yml'
        path.write_text('''name: "ok-ww"
website: "https://ok-script.com/ok-ww"
profiles:
  - name: "China"
    git_url: "https://github.com/ok-oldking/ok-wuthering-waves.git"
    update:
      sources:
        - type: mirrorchyan
          rid: "okww"
        - type: github
          repo: "ok-oldking/ok-wuthering-waves"
  - name: "Global"
    git_url: "https://github.com/ok-oldking/ok-wuthering-waves.git"
    update:
      sources:
        - type: github
          repo: "ok-oldking/ok-wuthering-waves"
''', encoding='utf-8')

        self.customizer.customize(self.root, 'Genshin-v3.8.25.3')

        result = path.read_text(encoding='utf-8')
        self.assertNotIn('mirrorchyan', result)
        self.assertNotIn('rid: "okww"', result)
        self.assertNotIn('repo: "ok-oldking/ok-wuthering-waves"', result)
        self.assertEqual(result.count('repo: "yano486/ok-wuthering-waves"'), 2)
        self.assertEqual(result.count('git_url: "https://github.com/yano486/ok-wuthering-waves.git"'), 2)

    def test_running_customizer_twice_is_idempotent(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        self.fixture()
        self.customizer.customize(self.root, 'Genshin-v3.8.18.1')
        first = {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        self.customizer.customize(self.root, 'Genshin-v3.8.18.1')
        second = {str(path.relative_to(self.root)): path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        self.assertEqual(first, second)

    def test_upstream_schema_change_fails_before_writing_any_file(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        self.fixture()
        path = self.root / 'config.py'
        path.write_text(path.read_text().replace("'gui_title'", "'renamed_gui_title'"), encoding='utf-8')
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with self.assertRaisesRegex(ValueError, 'gui_title'):
            self.customizer.customize(self.root)
        after = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_stage_contains_runtime_and_license_but_no_development_files(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        self.fixture()
        (self.root / 'secret.env').write_text('DO_NOT_SHIP')
        self.customizer.customize(self.root)
        target = self.root / 'stage'
        self.customizer.stage(self.root, target)
        self.assertTrue((target / 'src/__init__.py').exists())
        self.assertTrue((target / 'genshin_identity.py').exists())
        self.assertTrue((target / 'genshin_updates.py').exists())
        self.assertEqual((target / 'LICENSE.txt').read_text(), (self.root / 'LICENSE.txt').read_text())
        self.assertFalse((target / 'secret.env').exists())
        self.assertFalse((target / '.git').exists())

    def test_customized_entry_point_initializes_portable_updates(self):
        self.fixture()
        # This is the entry point shape introduced by upstream v3.8.34.  The
        # customizer must retain its portable launcher setup and add the fork's
        # identity/update hooks around it.
        (self.root / 'main.py').write_text("""if __name__ == '__main__':
    import logging
    import pyappify

    if hasattr(pyappify, 'install_portable_launcher') and pyappify.is_package_install():
        try:
            pyappify.install_portable_launcher()
        except (OSError, RuntimeError, ValueError) as error:
            logging.warning('Unable to install the portable launcher. %s', error)

    from config import config
    from ok import OK

    ok = OK(config)
    ok.start()
""", encoding='utf-8')
        self.customizer.customize(self.root)
        with patch.dict(sys.modules, {}):
            import runpy
            from types import ModuleType
            identity = ModuleType('genshin_identity')
            updates = ModuleType('genshin_updates')
            initialized = []
            identity.install_identity = lambda: initialized.append('identity')
            updates.install_updates = lambda: initialized.append('updates')
            configuration = ModuleType('config')
            configuration.config = {}
            pyappify = ModuleType('pyappify')
            pyappify.is_package_install = lambda: False
            ok_module = ModuleType('ok')

            class DummyOK:
                def __init__(self, config):
                    self.config = config

                def start(self):
                    initialized.append('start')

            ok_module.OK = DummyOK
            sys.modules.update(genshin_identity=identity, genshin_updates=updates,
                               config=configuration, pyappify=pyappify, ok=ok_module)
            runpy.run_path(str(self.root / 'main.py'), run_name='__main__')
        self.assertEqual(initialized, ['identity', 'updates', 'start'])

    def test_stage_fails_on_an_unknown_missing_deploy_entry(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        self.fixture()
        with (self.root / 'deploy.txt').open('a') as stream:
            stream.write('new-required-runtime-file.py\n')
        with self.assertRaisesRegex(FileNotFoundError, 'new-required-runtime-file'):
            self.customizer.stage(self.root, self.root / 'stage')

    def test_merge_resolution_keeps_upstream_config_for_recustomization(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        ours = self.root / 'ours'
        upstream = self.root / 'upstream'
        ours.mkdir()
        upstream.mkdir()
        subprocess.run(['git', '-C', str(ours), 'init'], check=True, capture_output=True, text=True)
        subprocess.run(['git', '-C', str(ours), 'config', 'user.name', 'Test'], check=True)
        subprocess.run(['git', '-C', str(ours), 'config', 'user.email', 'test@example.invalid'], check=True)
        (ours / 'config.py').write_text(
            "version = 'dev'\nconfig = {'gui_title': 'OK-WW', 'upstream_option': 'base'}\n",
            encoding='utf-8')
        subprocess.run(['git', '-C', str(ours), 'add', 'config.py'], check=True)
        subprocess.run(['git', '-C', str(ours), 'commit', '-m', 'base'], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', 'clone', str(ours), str(upstream)], check=True,
                       capture_output=True, text=True)
        for directory in (upstream,):
            subprocess.run(['git', '-C', str(directory), 'config', 'user.name', 'Test'], check=True)
            subprocess.run(['git', '-C', str(directory), 'config', 'user.email', 'test@example.invalid'], check=True)
        (ours / 'config.py').write_text(
            "version = 'Genshin-v3.8.21.3'\nconfig = {'gui_title': 'Genshin', 'upstream_option': 'old'}\n",
            encoding='utf-8')
        (upstream / 'config.py').write_text(
            "version = 'dev'\nconfig = {'gui_title': 'OK-WW', 'upstream_option': 'new'}\n",
            encoding='utf-8')
        for directory in (ours, upstream):
            subprocess.run(['git', '-C', str(directory), 'add', 'config.py'], check=True)
            subprocess.run(['git', '-C', str(directory), 'commit', '-m', 'config'], check=True,
                           capture_output=True, text=True)
        subprocess.run(['git', '-C', str(upstream), 'remote', 'remove', 'origin'], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', '-C', str(ours), 'remote', 'add', 'upstream', str(upstream)], check=True)
        subprocess.run(['git', '-C', str(ours), 'fetch', 'upstream'], check=True,
                       capture_output=True, text=True)
        merge = subprocess.run(['git', '-C', str(ours), 'merge', '--no-commit', '--no-ff', 'upstream/master'],
                               capture_output=True, text=True)
        self.assertNotEqual(merge.returncode, 0)

        self.customizer.resolve_merge(ours)

        resolved = (ours / 'config.py').read_text(encoding='utf-8')
        self.assertIn("'upstream_option': 'new'", resolved)
        self.assertNotIn('<<<<<<<', resolved)
        self.assertEqual(subprocess.run(['git', '-C', str(ours), 'diff', '--name-only', '--diff-filter=U'],
                                        check=True, capture_output=True, text=True).stdout, '')

    def test_merge_resolution_preserves_fork_readme_and_workflows_with_upstream_config(self):
        ours = self.root / 'ours'
        upstream = self.root / 'upstream'
        ours.mkdir()
        subprocess.run(['git', '-C', str(ours), 'init', '-b', 'master'], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', '-C', str(ours), 'config', 'user.name', 'Test'], check=True)
        subprocess.run(['git', '-C', str(ours), 'config', 'user.email', 'test@example.invalid'], check=True)
        base = {
            'config.py': "config = {'upstream_option': 'base'}\n",
            'README.md': 'Original application README\n',
            '.github/workflows/issue-triage.md': 'Original upstream triage\n',
            'main.py': "if __name__ == '__main__':\n    from config import config\n    print(config)\n",
        }
        for name, content in base.items():
            path = ours / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        subprocess.run(['git', '-C', str(ours), 'add', '.'], check=True)
        subprocess.run(['git', '-C', str(ours), 'commit', '-m', 'base'], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', 'clone', str(ours), str(upstream)], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', '-C', str(upstream), 'config', 'user.name', 'Test'], check=True)
        subprocess.run(['git', '-C', str(upstream), 'config', 'user.email', 'test@example.invalid'], check=True)
        fork = {
            'config.py': "config = {'upstream_option': 'old', 'gui_title': 'Genshin'}\n",
            'README.md': '自用喵\n',
            '.github/workflows/issue-triage.md': 'Fork-owned triage\n',
            'main.py': "if __name__ == '__main__':\n    from genshin_identity import install_identity\n    install_identity()\n    from config import config\n    print(config)\n",
        }
        updated = {
            'config.py': "config = {'upstream_option': 'new'}\n",
            'README.md': 'Updated upstream README\n',
            '.github/workflows/issue-triage.md': 'Updated upstream triage\n',
            'main.py': "if __name__ == '__main__':\n    import logging\n    import pyappify\n    from config import config\n    from ok import OK\n    ok = OK(config)\n    ok.start()\n",
            'src.py': "value = 'new upstream functionality'\n",
        }
        for directory, files in ((ours, fork), (upstream, updated)):
            for name, content in files.items():
                (directory / name).write_text(content, encoding='utf-8')
            subprocess.run(['git', '-C', str(directory), 'add', '.'], check=True)
            subprocess.run(['git', '-C', str(directory), 'commit', '-m', 'change'], check=True,
                           capture_output=True, text=True)
        subprocess.run(['git', '-C', str(ours), 'fetch', str(upstream), 'master'], check=True,
                       capture_output=True, text=True)
        merge = subprocess.run(['git', '-C', str(ours), 'merge', '--no-commit', '--no-ff', 'FETCH_HEAD'],
                               capture_output=True, text=True)
        self.assertNotEqual(merge.returncode, 0)

        self.customizer.resolve_merge(ours)

        self.assertEqual((ours / 'config.py').read_text(encoding='utf-8'), updated['config.py'])
        self.assertEqual((ours / 'README.md').read_text(encoding='utf-8'), '自用喵\n')
        self.assertEqual((ours / '.github/workflows/issue-triage.md').read_text(encoding='utf-8'),
                         'Fork-owned triage\n')
        self.assertEqual((ours / 'main.py').read_text(encoding='utf-8'), updated['main.py'])
        self.assertEqual((ours / 'src.py').read_text(encoding='utf-8'),
                         "value = 'new upstream functionality'\n")
        unresolved = subprocess.run(['git', '-C', str(ours), 'diff', '--name-only', '--diff-filter=U'],
                                    check=True, capture_output=True, text=True).stdout
        self.assertEqual(unresolved, '')

    def test_merge_resolution_rejects_unrelated_conflicts(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        ours = self.root / 'ours'
        upstream = self.root / 'upstream'
        ours.mkdir()
        upstream.mkdir()
        subprocess.run(['git', '-C', str(ours), 'init'], check=True, capture_output=True, text=True)
        subprocess.run(['git', '-C', str(ours), 'config', 'user.name', 'Test'], check=True)
        subprocess.run(['git', '-C', str(ours), 'config', 'user.email', 'test@example.invalid'], check=True)
        (ours / 'config.py').write_text("config = {'gui_title': 'OK-WW'}\n", encoding='utf-8')
        (ours / 'src.py').write_text("value = 'base'\n", encoding='utf-8')
        subprocess.run(['git', '-C', str(ours), 'add', '.'], check=True)
        subprocess.run(['git', '-C', str(ours), 'commit', '-m', 'base'], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', 'clone', str(ours), str(upstream)], check=True,
                       capture_output=True, text=True)
        for directory in (upstream,):
            subprocess.run(['git', '-C', str(directory), 'config', 'user.name', 'Test'], check=True)
            subprocess.run(['git', '-C', str(directory), 'config', 'user.email', 'test@example.invalid'], check=True)
        (ours / 'config.py').write_text("config = {'gui_title': 'Genshin'}\n", encoding='utf-8')
        (ours / 'src.py').write_text("value = 'ours-change'\n", encoding='utf-8')
        subprocess.run(['git', '-C', str(ours), 'add', '.'], check=True)
        subprocess.run(['git', '-C', str(ours), 'commit', '-m', 'ours'], check=True,
                       capture_output=True, text=True)
        (upstream / 'config.py').write_text("config = {'gui_title': 'OK-WW-upstream'}\n", encoding='utf-8')
        (upstream / 'src.py').write_text("value = 'upstream-change'\n", encoding='utf-8')
        subprocess.run(['git', '-C', str(upstream), 'add', '.'], check=True)
        subprocess.run(['git', '-C', str(upstream), 'commit', '-m', 'upstream'], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', '-C', str(upstream), 'remote', 'remove', 'origin'], check=True,
                       capture_output=True, text=True)
        subprocess.run(['git', '-C', str(ours), 'remote', 'add', 'upstream', str(upstream)], check=True)
        subprocess.run(['git', '-C', str(ours), 'fetch', 'upstream'], check=True,
                       capture_output=True, text=True)
        merge = subprocess.run(['git', '-C', str(ours), 'merge', '--no-commit', '--no-ff', 'upstream/master'],
                               capture_output=True, text=True)
        self.assertNotEqual(merge.returncode, 0)

        before = {name: (ours / name).read_bytes() for name in ('config.py', 'src.py')}
        with self.assertRaisesRegex(RuntimeError, 'src.py'):
            self.customizer.resolve_merge(ours)
        self.assertEqual({name: (ours / name).read_bytes() for name in before}, before)

    def test_patch_launch_command_preserves_elevation_and_arguments(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        command = '@echo off\r\nfltmc >nul 2>&1\r\npowershell -Command "Start-Process -Verb RunAs"\r\nstart "" "%~dp0data\\apps\\Genshin\\python\\pythonw.exe" "%~dp0main.py" %*\r\n'
        result = self.customizer.rename_launch_command(command)
        self.assertIn('\\python\\Genshin.exe"', result)
        self.assertIn('Start-Process -Verb RunAs', result)
        self.assertIn('%*', result)
        self.assertNotIn('\\python\\pythonw.exe', result)

    def test_patch_launch_command_rejects_an_unknown_launcher(self):
        self.assertIsNotNone(self.customizer, 'customization script is not implemented')
        with self.assertRaisesRegex(ValueError, 'interpreter'):
            self.customizer.rename_launch_command('@echo off\nunknown-launcher main.py\n')

    def release_fixture(self):
        return {
            'tag_name': 'Genshin-v3.8.18.1',
            'draft': False,
            'assets': [
                {'name': 'Genshin-win32-China-3.8.18.1.zip', 'state': 'uploaded', 'size': 200},
                {'name': 'Genshin-win32-Global-3.8.18.1.zip', 'state': 'uploaded', 'size': 200},
                {'name': 'SHA256SUMS.txt', 'state': 'uploaded', 'size': 140},
                {'name': 'build-verification.json', 'state': 'uploaded', 'size': 160},
            ],
        }

    def test_a_complete_published_release_is_skipped(self):
        self.assertTrue(hasattr(self.customizer, 'release_complete'), 'release validation is not implemented')
        self.assertTrue(self.customizer.release_complete(self.release_fixture(), 'Genshin-v3.8.18.1'))

    def test_a_draft_release_is_not_mistaken_for_a_published_build(self):
        self.assertTrue(hasattr(self.customizer, 'release_complete'), 'release validation is not implemented')
        release = self.release_fixture()
        release['draft'] = True
        self.assertFalse(self.customizer.release_complete(release, 'Genshin-v3.8.18.1'))

    def test_missing_or_incomplete_assets_are_retried(self):
        self.assertTrue(hasattr(self.customizer, 'release_complete'), 'release validation is not implemented')
        release = self.release_fixture()
        release['assets'].pop()
        self.assertFalse(self.customizer.release_complete(release, 'Genshin-v3.8.18.1'))
        release = self.release_fixture()
        release['assets'][0]['state'] = 'starter'
        self.assertFalse(self.customizer.release_complete(release, 'Genshin-v3.8.18.1'))

    def test_revision_resets_to_one_when_upstream_changes(self):
        self.assertEqual(self.customizer.REVISION, 1)
        state = {'upstream_tag': 'v3.8.34', 'custom_tag': 'Genshin-v3.8.34.3'}
        self.assertEqual(self.customizer.select_revision('v3.8.35', state), 1)

    def test_revision_keeps_existing_suffix_for_same_upstream_by_default(self):
        state = {'upstream_tag': 'v3.8.34', 'custom_tag': 'Genshin-v3.8.34.3'}
        self.assertEqual(self.customizer.select_revision('v3.8.34', state), 3)

    def test_revision_two_is_explicit_for_same_upstream_customization(self):
        state = {'upstream_tag': 'v3.8.34', 'custom_tag': 'Genshin-v3.8.34.3'}
        with patch.object(self.customizer, 'REVISION', 2):
            self.assertEqual(self.customizer.select_revision('v3.8.35', state), 1)
            with self.assertRaisesRegex(ValueError, 'would not advance'):
                self.customizer.select_revision('v3.8.34', state)

        state['custom_tag'] = 'Genshin-v3.8.34.1'
        with patch.object(self.customizer, 'REVISION', 2):
            self.assertEqual(self.customizer.select_revision('v3.8.34', state), 2)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows junction-path regression')
    def test_finishing_accepts_a_windows_temporary_directory_alias(self):
        import _winapi

        physical = self.root / 'physical'
        physical.mkdir()
        alias = self.root / 'alias'
        _winapi.CreateJunction(str(physical), str(alias))
        self.addCleanup(alias.rmdir)
        distribution = self.root / 'distribution'
        distribution.mkdir()
        archive = distribution / 'Genshin-fixture.zip'
        with zipfile.ZipFile(archive, 'w') as package:
            package.writestr('Genshin/Genshin.cmd', 'start "" "%~dp0data\\apps\\Genshin\\python\\pythonw.exe" main.py %*\n')
            package.writestr('Genshin/data/apps/Genshin/python/pythonw.exe', b'interpreter fixture')
            package.writestr('Genshin/data/apps/Genshin/working/main.py', '')

        def successful_smoke(command, **kwargs):
            self.assertEqual(Path(command[0]).name, 'Genshin.exe')
            self.assertTrue(kwargs['check'])
            Path(command[-1]).write_text('{}', encoding='utf-8')

        with patch.object(self.customizer.tempfile, 'TemporaryDirectory') as temporary:
            temporary.return_value.__enter__.return_value = str(alias)
            with patch.object(self.customizer.subprocess, 'run', side_effect=successful_smoke):
                try:
                    self.customizer.finish(distribution, self.root / 'finished')
                except ValueError as error:
                    self.fail(f'A safe ZIP entry was rejected through a Windows directory alias: {error}')
        with zipfile.ZipFile(self.root / 'finished' / archive.name) as package:
            self.assertEqual(package.read('Genshin/data/apps/Genshin/python/Genshin.exe'), b'interpreter fixture')
            self.assertIn(b'\\python\\Genshin.exe', package.read('Genshin/Genshin.cmd'))

    def test_finishing_still_rejects_a_real_zip_directory_escape(self):
        distribution = self.root / 'distribution'
        distribution.mkdir()
        with zipfile.ZipFile(distribution / 'Genshin-unsafe.zip', 'w') as package:
            package.writestr('../outside.txt', 'must not be extracted')
        with self.assertRaisesRegex(ValueError, 'escapes extraction directory'):
            self.customizer.finish(distribution, self.root / 'finished')


if __name__ == '__main__':
    unittest.main(verbosity=2)
