"""Apply and validate the fork's small, repeatable application customization."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


APP_NAME = 'Genshin'
REPOSITORY = 'https://github.com/yano486/ok-wuthering-waves'
REVISION = 2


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
        ast.parse(text)
        changes[path] = text

    path = root / 'deploy.txt'
    text = path.read_text(encoding='utf-8')
    entries = text.splitlines()
    entries = ['Genshin.exe' if entry == 'ok-ww.exe' else entry for entry in entries]
    if 'genshin_identity.py' not in entries:
        entries.append('genshin_identity.py')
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
    entries.update(('genshin_identity.py', 'LICENSE.txt', 'GENSHIN.md'))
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


def finish(distribution, destination, version=None):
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
            with command.open('w', encoding='utf-8', newline='') as stream:
                stream.write(launch_text)
            report = unpacked / 'smoke.json'
            subprocess.run([str(interpreter), '-c', SMOKE_PROGRAM, str(report)],
                           cwd=environment / 'working', check=True, timeout=45)
            reports[archive.name] = json.loads(report.read_text(encoding='utf-8'))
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
    complete = commands.add_parser('finish')
    complete.add_argument('--distribution', type=Path, required=True)
    complete.add_argument('--destination', type=Path, required=True)
    complete.add_argument('--version')
    check = commands.add_parser('check-release')
    check.add_argument('--releases', type=Path, required=True)
    check.add_argument('--tag', required=True)
    args = parser.parse_args()
    if args.command == 'apply':
        customize(args.root, args.version)
    elif args.command == 'stage':
        stage(args.root, args.destination)
    elif args.command == 'finish':
        finish(args.distribution, args.destination, args.version)
    else:
        releases = json.loads(args.releases.read_text(encoding='utf-8-sig'))
        print(str(any(release_complete(release, args.tag) for release in releases)).lower())


if __name__ == '__main__':
    main()
