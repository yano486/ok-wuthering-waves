"""Apply and validate the fork's small, repeatable application customization."""

import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


APP_NAME = 'Genshin'
REPOSITORY = 'https://github.com/yano486/ok-wuthering-waves'
# A new upstream release starts at .1.  For a deliberate, larger
# customization release against the same upstream tag, set this to 2 (or a
# higher number) for that run.  select_revision() resets to .1 when upstream
# moves forward and keeps the existing suffix for ordinary maintenance pushes.
REVISION = 1


def select_revision(upstream_tag, previous_state):
    """Choose the custom suffix without rebuilding an unchanged release.

    A new upstream tag always starts at ``.1``.  When the upstream tag is
    unchanged, a value greater than one in ``REVISION`` is an explicit request
    for a same-upstream customization release.  The default value of one
    preserves the suffix recorded in upstream.json, so changing the workflow
    itself does not create a lower, duplicate release such as .1 after .3.
    """
    if not re.fullmatch(r'v\d+\.\d+\.\d+', upstream_tag):
        raise ValueError(f'Invalid upstream version: {upstream_tag}')
    if not isinstance(previous_state, dict):
        raise ValueError('Previous upstream state must be an object')
    if not isinstance(REVISION, int) or isinstance(REVISION, bool) or REVISION < 1:
        raise ValueError(f'Invalid customization revision: {REVISION!r}')
    if previous_state.get('upstream_tag') != upstream_tag:
        return 1
    previous_tag = previous_state.get('custom_tag', '')
    match = re.fullmatch(rf'Genshin-{re.escape(upstream_tag)}\.(\d+)', str(previous_tag))
    previous_revision = int(match.group(1)) if match else 1
    if REVISION > 1:
        if REVISION <= previous_revision:
            raise ValueError(
                f'Customization revision {REVISION} would not advance the existing '
                f'{previous_tag}; use a larger revision or wait for a new upstream tag'
            )
        return REVISION
    return previous_revision


def _rebrand_visible_text(text, replacements):
    for old, new in replacements:
        text = text.replace(old, new)
    return text


def _offset(text, line, column):
    lines = text.splitlines(keepends=True)
    return sum(map(len, lines[:line - 1])) + len(lines[line - 1].encode('utf-8')[:column].decode('utf-8'))


def _replace_nodes(text, replacements):
    spans = [(_offset(text, node.lineno, node.col_offset),
              _offset(text, node.end_lineno, node.end_col_offset), repr(value))
             for node, value in replacements]
    for start, end, value in sorted(spans, reverse=True):
        text = text[:start] + value + text[end:]
    ast.parse(text)
    return text


def _assignment(tree, name):
    matches = [node.value for node in tree.body
               if isinstance(node, ast.Assign)
               and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)]
    if len(matches) != 1:
        raise ValueError(f'Expected one {name} assignment; upstream schema changed')
    return matches[0]


def _dict_value(dictionary, key):
    if not isinstance(dictionary, ast.Dict):
        raise ValueError(f'Expected a literal dictionary containing {key}')
    matches = [value for name, value in zip(dictionary.keys, dictionary.values)
               if isinstance(name, ast.Constant) and name.value == key]
    if len(matches) != 1:
        raise ValueError(f'Expected one config key {key}; upstream schema changed')
    return matches[0]


def _sub_once(pattern, replacement, text, label):
    result, count = re.subn(pattern, replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f'Expected one {label}; upstream schema changed ({count} matches)')
    return result


def resolve_merge(root):
    """Resolve conflicts with explicit ownership rules for the fork.

    Keep the fork's README and workflows.  Upstream owns game and framework
    settings in ``config.py`` and the application entry point in ``main.py``;
    ``customize`` restores branding and runtime hooks afterwards.  Refuse any
    other conflict before changing files so source conflicts cannot be hidden
    by an otherwise supported documentation or branding conflict.
    """
    root = Path(root).resolve()
    result = subprocess.run(
        ['git', '-C', str(root), 'diff', '--name-only', '--diff-filter=U'],
        capture_output=True, text=True, check=True,
    )
    conflicts = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    upstream_owned = {'config.py', 'main.py'}
    unsupported = [path for path in conflicts
                   if path not in upstream_owned | {'README.md'}
                   and not path.startswith('.github/workflows/')]
    if not conflicts or unsupported:
        raise RuntimeError(
            'Automatic merge resolution only supports config.py, main.py, README.md and .github/workflows; '
            f'unresolved paths: {", ".join(conflicts) or "none"}'
        )
    retained = []
    if 'README.md' in conflicts:
        retained.append('README.md')
    if any(path.startswith('.github/workflows/') for path in conflicts):
        retained.append('.github/workflows')
    if retained:
        subprocess.run(['git', '-C', str(root), 'restore', '--source=HEAD',
                        '--staged', '--worktree', '--', *retained],
                       check=True, capture_output=True, text=True)
    upstream_files = [path for path in ('config.py', 'main.py') if path in conflicts]
    if upstream_files:
        subprocess.run(['git', '-C', str(root), 'checkout', '--theirs', '--', *upstream_files],
                       check=True, capture_output=True, text=True)
        subprocess.run(['git', '-C', str(root), 'add', '--', *upstream_files],
                       check=True, capture_output=True, text=True)
    remaining = subprocess.run(
        ['git', '-C', str(root), 'diff', '--name-only', '--diff-filter=U'],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    if remaining:
        raise RuntimeError(f'Merge conflicts remain after resolving supported files: {remaining}')


def customize(root, version=None):
    root = Path(root)
    changes = {}
    config_path = root / 'config.py'
    text = config_path.read_text(encoding='utf-8')
    tree = ast.parse(text)
    config = _assignment(tree, 'config')
    values = {
        'gui_title': APP_NAME,
        'log_file': f'logs/{APP_NAME}.log',
        'error_log_file': f'logs/{APP_NAME}_error.log',
        'launcher_log_file': f'logs/{APP_NAME}_launcher.log',
        'launcher_error_log_file': f'logs/{APP_NAME}_launcher_error.log',
        # Offline builds must never download the original upstream launcher.
        'update_pyappify': {},
    }
    replacements = [(_dict_value(config, key), value) for key, value in values.items()]
    links = _dict_value(config, 'links')
    github_links = []
    faq_links = []
    for node in ast.walk(links):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if not isinstance(key, ast.Constant):
                    continue
                if key.value == 'github':
                    github_links.append((value, REPOSITORY))
                elif key.value == 'faq':
                    faq_links.append((value, f'{REPOSITORY}/releases'))
    if not github_links:
        raise ValueError('Expected application github links; upstream schema changed')
    replacements.extend(github_links + faq_links)
    if version is not None:
        if not re.fullmatch(r'Genshin-v\d+\.\d+\.\d+\.\d+', version):
            raise ValueError(f'Invalid Genshin version: {version}')
        replacements.append((_assignment(tree, 'version'), version))
    changes[config_path] = _replace_nodes(text, replacements)

    path = root / 'pyappify.yml'
    text = path.read_text(encoding='utf-8')
    text = _sub_once(r'^name:\s*[^\r\n]+', f'name: "{APP_NAME}"', text, 'PyAppify application name')
    text = _sub_once(r'^website:\s*[^\r\n]+', f'website: "{REPOSITORY}/releases"', text, 'PyAppify website')
    text, count = re.subn(r'^(\s+git_url:)\s*[^\r\n]+', rf'\1 "{REPOSITORY}.git"', text, flags=re.MULTILINE)
    if count < 1:
        raise ValueError('Expected PyAppify git_url profiles; upstream schema changed')
    # Full-package updates must resolve to this fork too. MirrorChyan serves
    # the upstream project and its CDK, so remove that source from each profile.
    text = re.sub(
        r'(?m)^([ \t]*)-\s*type:\s*mirrorchyan\s*\r?\n'
        r'(?:\1[ \t]+[^\r\n]*(?:\r?\n|$))*',
        '', text,
    )
    fork_repository = REPOSITORY.removeprefix('https://github.com/')
    text = re.sub(
        r'(?m)^(\s*repo:\s*)["\']?ok-oldking/ok-wuthering-waves["\']?\s*$',
        rf'\1"{fork_repository}"', text,
    )
    changes[path] = text

    path = root / 'pyproject.toml'
    text = path.read_text(encoding='utf-8')
    text = _sub_once(r'(^\[project\]\s*\nname\s*=\s*)["\'][^"\']+["\']',
                     rf'\1"{APP_NAME}"', text, 'project name')
    changes[path] = text

    path = root / 'setup.py'
    text = path.read_text(encoding='utf-8')
    calls = [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == 'setup']
    names = [keyword.value for node in calls for keyword in node.keywords if keyword.arg == 'name']
    if len(names) != 1:
        raise ValueError('Expected one setup name; upstream schema changed')
    changes[path] = _replace_nodes(text, [(names[0], APP_NAME)])

    for name in ('main.py', 'main_debug.py', 'main_web.py', 'main_web_debug.py', 'main_updater.py'):
        path = root / name
        if not path.exists():
            if name == 'main.py':
                raise FileNotFoundError(path)
            continue  # Upstream has not always shipped every optional entry point.
        text = path.read_text(encoding='utf-8')
        if '    install_identity()' not in text:
            text = _sub_once(r'^(if __name__ == ["\']__main__["\']:\s*\n)',
                             r'\1    from genshin_identity import install_identity\n\n    install_identity()\n',
                             text, f'{name} main guard')
        if '    install_updates()' not in text:
            text = _sub_once(r'^(    install_identity\(\)\s*\n)',
                             r'\1    from genshin_updates import install_updates\n\n    install_updates()\n',
                             text, f'{name} update initialization')
        ast.parse(text)
        changes[path] = text

    path = root / 'deploy.txt'
    text = path.read_text(encoding='utf-8')
    entries = text.splitlines()
    entries = ['Genshin.exe' if entry == 'ok-ww.exe' else entry for entry in entries]
    if 'genshin_identity.py' not in entries:
        entries.append('genshin_identity.py')
    if 'genshin_updates.py' not in entries:
        entries.append('genshin_updates.py')
    changes[path] = '\n'.join(entries) + '\n'

    visible_files = {
        'README.md': (
            ('https://ok-script.com/ok-ww', f'{REPOSITORY}/releases'),
            ('https://ok-script.com/community/?project=ok-ww', 'https://discord.gg/vVyCatEBgA'),
            ('alt="ok-ww logo"', 'alt="Genshin logo"'),
            ('\n    ok-ww\n', '\n    Genshin\n'),
            ('在 ok-ww 的', '在 Genshin 的'),
            ('`ok-ww` 的', '`Genshin` 的'),
            ('最新的 `ok-ww`', '最新的 `Genshin`'),
            ('最新版本的 `ok-ww`', '最新版本的 `Genshin`'),
            ('在 `ok-ww` 设置', '在 `Genshin` 设置'),
            ('[ok-ww-characters]', '[Genshin character skills]'),
        ),
        'src/char/BaseChar.py': (
            ('ok-ww settings', 'Genshin settings'),
        ),
        'src/task/EnhanceEchoTask.py': (
            ('游戏与okww语言', '游戏与Genshin语言'),
        ),
        'src/task/FiveToOneTask.py': (
            ('游戏与okww语言', '游戏与Genshin语言'),
        ),
    }
    for name, replacements in visible_files.items():
        path = root / name
        if path.exists():
            changes[path] = _rebrand_visible_text(path.read_text(encoding='utf-8'), replacements)

    for path in sorted(root.glob('CHANGELOG*.md')):
        text = path.read_text(encoding='utf-8')
        changes[path] = re.sub(r'(?i)ok[-_ ]?ww', APP_NAME, text)

    # Validate every input before writing, so upstream schema drift cannot leave
    # a partially customized application.
    for path, text in changes.items():
        path.write_text(text, encoding='utf-8', newline='\n')
    return list(changes)


def stage(root, destination):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(f'Staging destination already exists: {destination}')
    optional = {'ok', 'pyappify', 'ok-ww.exe', 'Genshin.exe'}
    entries = {line.strip() for line in (root / 'deploy.txt').read_text(encoding='utf-8').splitlines()
               if line.strip() and not line.lstrip().startswith('#')}
    entries.update(('genshin_identity.py', 'genshin_updates.py', 'LICENSE.txt', 'GENSHIN.md'))
    for name in entries:
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f'Deploy entry escapes the source directory: {name}')
        if not path.exists() and name not in optional:
            raise FileNotFoundError(f'Required deploy entry is missing: {name}')
    destination.mkdir(parents=True)
    for name in sorted(entries):
        source = root / name
        if not source.exists():
            continue
        target = destination / name
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def rename_launch_command(text):
    pattern = r'(?i)\\python\\pythonw?\.exe'
    result, count = re.subn(pattern, r'\\python\\Genshin.exe', text)
    if count != 1:
        raise ValueError(f'Expected one Python interpreter in launch command, found {count}')
    return result


def prepare_update_source(deployment, destination, source, version):
    """Make a reproducible release commit containing only the tested deploy files."""
    deployment, destination, source = Path(deployment).resolve(), Path(destination).resolve(), Path(source).resolve()
    if destination.is_relative_to(deployment):
        raise ValueError('The update snapshot must be outside the deployment directory')
    if not re.fullmatch(r'Genshin-v\d+\.\d+\.\d+\.\d+', version):
        raise ValueError(f'Invalid Genshin version: {version}')
    commit = subprocess.run(['git', '-C', str(source), 'rev-parse', 'HEAD'],
                            capture_output=True, text=True, check=True).stdout.strip()
    date = subprocess.run(['git', '-C', str(source), 'show', '-s', '--format=%cI', 'HEAD'],
                          capture_output=True, text=True, check=True).stdout.strip()
    shutil.copytree(deployment, destination)
    environment = os.environ.copy()
    environment.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    for arguments in (
        ['init'],
        ['config', 'core.autocrlf', 'false'],
        ['add', '.'],
        ['-c', 'user.name=github-actions[bot]', '-c', 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
         'commit', '-m', f'{version}\n\nTested source: {REPOSITORY}/commit/{commit}'],
        ['tag', version],
    ):
        subprocess.run(['git', '-C', str(destination), *arguments], env=environment,
                       capture_output=True, text=True, check=True)


def prepare_portable_updates(environment, command, source, version):
    """Keep the built runtime, adding the tested source repo for future updates."""
    spec = importlib.util.spec_from_file_location('genshin_package_updates', source / 'genshin_updates.py')
    updates = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(updates)
    updates.create_update_repository(source, environment / 'repo', version)
    # The local-source packager strips git_url and keep_releases. Restore this
    # tested source file so the installed profile and future updates agree.
    shutil.copy2(source / 'pyappify.yml', environment / 'working' / 'pyappify.yml')
    metadata = environment / 'app.json'
    config = json.loads(metadata.read_text(encoding='utf-8'))
    for profile in config['profiles']:
        profile['git_url'] = updates.REPOSITORY
    metadata.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # Let PyAppify detect the actual tag at HEAD, including after later restarts.
    for variable in ('PYAPPIFY_APP_VERSION', 'PYAPPIFY_APP_STARTING_VERSION'):
        command = _sub_once(rf'^set "{variable}=[^\r\n]*"', f'set "{variable}="', command, variable)
    return command


def required_release_assets(tag):
    match = re.fullmatch(r'Genshin-v(\d+\.\d+\.\d+\.\d+)', tag)
    if not match:
        raise ValueError(f'Invalid custom release tag: {tag}')
    version = match.group(1)
    return {
        f'Genshin-win32-China-{version}.zip',
        f'Genshin-win32-Global-{version}.zip',
        'SHA256SUMS.txt',
        'build-verification.json',
    }


def release_complete(release, tag):
    if release.get('tag_name') != tag or release.get('draft', True):
        return False
    uploaded = {asset['name'] for asset in release.get('assets', [])
                if asset.get('state') == 'uploaded' and asset.get('size', 0) > 0}
    return required_release_assets(tag).issubset(uploaded)


SMOKE_PROGRAM = '''
import json, pathlib, sys, threading
from genshin_identity import install_identity, current_thread_description, thread_description
install_identity()
ready, release = threading.Event(), threading.Event()
def work():
    ready.set()
    release.wait(15)
worker = threading.Thread(target=work)
worker.start()
try:
    assert ready.wait(10)
    result = dict(executable=pathlib.Path(sys.executable).name, main=threading.current_thread().name,
                  main_native=current_thread_description(), worker=worker.name,
                  worker_native=thread_description(worker.native_id))
finally:
    release.set()
    worker.join(10)
assert result == dict(executable='Genshin.exe', main='Genshin', main_native='Genshin',
                      worker='Genshin', worker_native='Genshin'), result
pathlib.Path(sys.argv[1]).write_text(json.dumps(result), encoding='utf-8')
'''


UPDATE_SMOKE_PROGRAM = '''
import json, os, pathlib, sys
from genshin_updates import install_updates
install_updates()
import pyappify
from pyappify import standalone
repo_path = standalone.find_repo_path()
with standalone.open_repo(repo_path) as repo:
    version = standalone.head_version(repo)
    origin = standalone.remote_url(repo)
assert standalone.is_launcher_layout(repo_path)
assert version == sys.argv[2], (version, sys.argv[2])
assert pyappify.app_version == version, (pyappify.app_version, version)
assert origin == 'https://github.com/yano486/ok-wuthering-waves.git', origin
result = dict(managed_repository=True, version=version, origin=origin)
pathlib.Path(sys.argv[1]).write_text(json.dumps(result), encoding='utf-8')
'''


def finish(distribution, destination, version=None, source_root=None):
    distribution, destination = Path(distribution).resolve(), Path(destination).resolve()
    archives = sorted(distribution.glob('Genshin-*.zip'))
    if not archives:
        raise FileNotFoundError(f'No Genshin portable ZIP packages in {distribution}')
    if version is not None:
        expected = {name for name in required_release_assets(version) if name.endswith('.zip')}
        if {path.name for path in archives} != expected:
            raise ValueError(f'Unexpected portable package names; expected {sorted(expected)}')
    destination.mkdir(parents=True, exist_ok=True)
    checksums, reports = [], {}
    for archive in archives:
        with tempfile.TemporaryDirectory(prefix='Genshin-package-') as directory:
            unpacked = Path(directory).resolve()
            with zipfile.ZipFile(archive) as source:
                for item in source.infolist():
                    if not (unpacked / item.filename).resolve().is_relative_to(unpacked):
                        raise ValueError(f'Package entry escapes extraction directory: {item.filename}')
                source.extractall(unpacked)
            app = unpacked / APP_NAME
            environment = app / 'data' / 'apps' / APP_NAME
            interpreter = environment / 'python' / 'Genshin.exe'
            shutil.copy2(environment / 'python' / 'pythonw.exe', interpreter)
            command = app / 'Genshin.cmd'
            with command.open(encoding='utf-8', newline='') as stream:
                launch_text = rename_launch_command(stream.read())
            if source_root is not None:
                if version is None:
                    raise ValueError('The package version is required to prepare portable updates')
                launch_text = prepare_portable_updates(environment, launch_text, Path(source_root).resolve(), version)
            with command.open('w', encoding='utf-8', newline='') as stream:
                stream.write(launch_text)
            report = unpacked / 'smoke.json'
            subprocess.run([str(interpreter), '-c', SMOKE_PROGRAM, str(report)],
                           cwd=environment / 'working', check=True, timeout=45)
            reports[archive.name] = json.loads(report.read_text(encoding='utf-8'))
            if source_root is not None:
                update_report = unpacked / 'update-smoke.json'
                smoke_environment = os.environ.copy()
                for variable in ('PYAPPIFY_APP_VERSION', 'PYAPPIFY_APP_STARTING_VERSION', 'PYAPPIFY_VERSION', 'PYAPPIFY_EXECUTABLE', 'PYAPPIFY_REPO_PATH'):
                    smoke_environment.pop(variable, None)
                subprocess.run([str(interpreter), '-c', UPDATE_SMOKE_PROGRAM, str(update_report), version],
                               cwd=environment / 'working', env=smoke_environment, check=True, timeout=45)
                reports[archive.name]['updates'] = json.loads(update_report.read_text(encoding='utf-8'))
            target = destination / archive.name
            with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6,
                                 allowZip64=True) as output:
                for path in sorted(app.rglob('*')):
                    if path.is_file():
                        compression = zipfile.ZIP_STORED if path.suffix.lower() in {'.onnx', '.bin', '.zip', '.whl'} else zipfile.ZIP_DEFLATED
                        output.write(path, path.relative_to(unpacked).as_posix(), compress_type=compression)
            with zipfile.ZipFile(target) as output:
                damaged = output.testzip()
                if damaged:
                    raise ValueError(f'Corrupt file in final package: {damaged}')
            with target.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            checksums.append(f'{digest}  {target.name}')
    (destination / 'SHA256SUMS.txt').write_text('\n'.join(checksums) + '\n', encoding='utf-8')
    (destination / 'build-verification.json').write_text(json.dumps(reports, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    apply = commands.add_parser('apply')
    apply.add_argument('--root', type=Path, default=Path('.'))
    apply.add_argument('--version')
    prepare = commands.add_parser('stage')
    prepare.add_argument('--root', type=Path, default=Path('.'))
    prepare.add_argument('--destination', type=Path, required=True)
    snapshot = commands.add_parser('update-source')
    snapshot.add_argument('--deployment', type=Path, required=True)
    snapshot.add_argument('--destination', type=Path, required=True)
    snapshot.add_argument('--root', type=Path, default=Path('.'))
    snapshot.add_argument('--version', required=True)
    complete = commands.add_parser('finish')
    complete.add_argument('--distribution', type=Path, required=True)
    complete.add_argument('--destination', type=Path, required=True)
    complete.add_argument('--version')
    complete.add_argument('--source-root', type=Path)
    check = commands.add_parser('check-release')
    check.add_argument('--releases', type=Path, required=True)
    check.add_argument('--tag', required=True)
    resolve = commands.add_parser('resolve-merge')
    resolve.add_argument('--root', type=Path, default=Path('.'))
    revision = commands.add_parser('select-revision')
    revision.add_argument('--upstream-tag', required=True)
    revision.add_argument('--state', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'apply':
        customize(args.root, args.version)
    elif args.command == 'stage':
        stage(args.root, args.destination)
    elif args.command == 'update-source':
        prepare_update_source(args.deployment, args.destination, args.root, args.version)
    elif args.command == 'finish':
        finish(args.distribution, args.destination, args.version, args.source_root)
    elif args.command == 'resolve-merge':
        resolve_merge(args.root)
    elif args.command == 'select-revision':
        state = json.loads(args.state.read_text(encoding='utf-8-sig')) if args.state.exists() else {}
        print(select_revision(args.upstream_tag, state))
    else:
        releases = json.loads(args.releases.read_text(encoding='utf-8-sig'))
        print(str(any(release_complete(release, args.tag) for release in releases)).lower())


if __name__ == '__main__':
    main()
