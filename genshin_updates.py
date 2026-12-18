"""Connect portable packages to PyAppify's existing standalone updater.

The fork also contains the upstream project's tags. Only compatible Genshin
tags may be fetched into the managed portable repository.
"""

import os
from pathlib import Path
import re
import subprocess


REPOSITORY = 'https://github.com/yano486/ok-wuthering-waves.git'
TAG_PREFIX = b'refs/tags/'
VERSION = re.compile(r'Genshin-v(\d+)\.(\d+)\.(\d+)\.(\d+)\Z')
_installed = False


def create_update_repository(source, destination, version):
    """Bundle a shallow, credential-free copy of the exact tested source HEAD."""
    if VERSION.fullmatch(version) is None:
        raise ValueError(f'Invalid Genshin version: {version}')
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(f'Update repository already exists: {destination}')
    subprocess.run(['git', '-C', str(source), 'diff', '--quiet', 'HEAD', '--'], check=True)
    subprocess.run([
        'git', 'clone', '--bare', '--depth', '1', '--no-tags', '--single-branch',
        '--', source.as_uri(), str(destination),
    ], check=True, capture_output=True, text=True)
    for arguments in (
        ['remote', 'set-url', 'origin', REPOSITORY],
        ['config', 'remote.origin.fetch', '+refs/tags/Genshin-v*:refs/tags/Genshin-v*'],
        ['config', 'pyappify.keepreleases', '30'],
        ['tag', version, 'HEAD'],
    ):
        subprocess.run(['git', '-C', str(destination), *arguments], check=True, capture_output=True, text=True)


def _version_key(version):
    match = VERSION.fullmatch(version)
    return tuple(map(int, match.groups())) if match else None


def fetch_tags(repo_path, progress=None):
    """Fetch only compatible custom tags, without downloading upstream history."""
    from dulwich.client import get_transport_and_path
    from pyappify import standalone

    if not standalone.is_launcher_layout(repo_path):
        raise ValueError('Genshin updates require the portable managed repository')
    with standalone.open_repo(repo_path) as repo:
        origin = standalone.remote_url(repo)
        if origin != REPOSITORY:
            raise ValueError(f'Unexpected Genshin update origin: {origin}')
        current = standalone.head_version(repo)
        client, remote_path = get_transport_and_path(origin, config=repo.get_config_stack())

        def wanted_tags(refs):
            tags = {}
            current_key = _version_key(current)
            for ref, sha in refs.items():
                if not ref.startswith(TAG_PREFIX) or ref.endswith(b'^{}'):
                    continue
                name = ref[len(TAG_PREFIX):].decode('utf-8')
                key = _version_key(name)
                # Historical revisions 1 and 2 predate update integration.
                # New builds at any suffix contain it.  Keep older .1/.2 tags
                # hidden, while allowing a newer upstream or same-upstream
                # revision to use the new suffix policy.
                newer_version = current_key is not None and key is not None and key > current_key
                if sha and key and (key[-1] >= 3 or name == current or newer_version):
                    tags[name] = sha
            newest = sorted(tags, key=_version_key, reverse=True)[:30]
            if current in tags and current not in newest:
                newest.append(current)
            return {name: tags[name] for name in newest}

        def determine_wants(refs, *_args, **_kwargs):
            return list({sha for sha in wanted_tags(refs).values() if sha not in repo.object_store})

        result = client.fetch(
            remote_path, repo, determine_wants=determine_wants, depth=1,
            progress=progress, ref_prefix=[b'refs/tags/Genshin-v'],
        )
        remote = wanted_tags(result.refs)
        local = repo.refs.as_dict(TAG_PREFIX)
        updated, pruned = [], []
        for name, sha in remote.items():
            encoded = name.encode('utf-8')
            if name == current and local.get(encoded) not in (None, sha):
                raise ValueError(f'The published Genshin version tag changed: {name}')
            if local.get(encoded) != sha:
                repo.refs[TAG_PREFIX + encoded] = sha
                updated.append(name)
        for name in local:
            decoded = name.decode('utf-8')
            if decoded != current and decoded not in remote:
                del repo.refs[TAG_PREFIX + name]
                pruned.append(decoded)
        return updated, pruned


def install_updates():
    """Enable the existing update UI only for the packaged managed layout."""
    global _installed
    if _installed:
        return
    working = Path(__file__).resolve().parent
    if working.name != 'working' or working.parent.name != 'Genshin':
        return  # A source checkout uses PyAppify's normal development behavior.
    repository = working.parent / 'repo'
    os.environ['PYAPPIFY_REPO_PATH'] = str(repository)
    import pyappify
    from pyappify import changelog, standalone

    if not standalone.is_launcher_layout(str(repository)):
        raise RuntimeError(f'The Genshin portable update repository is missing: {repository}')
    standalone.fetch_tags = fetch_tags
    get_versions = pyappify.get_version_list
    update_version = pyappify.update_to_version
    compare_versions = pyappify.is_greater_version
    changelog_key = changelog.version_key
    calculate_notes = pyappify.calculate_update_notes

    def changelog_version_key(version):
        # Custom revisions share the upstream release's localized changelog.
        # Only note lookup ignores the revision; update ordering keeps it.
        match = VERSION.fullmatch(str(version).strip().strip('[]').strip())
        if match:
            version = 'v' + '.'.join(match.groups()[:3])
        return changelog_key(version)

    def calculate_update_notes(versions, current_version, target_version, language=None):
        notes = calculate_notes(versions, current_version, target_version, language=language)
        # Switching custom revisions of the same upstream version must not
        # repeat that release's notes in the update card.
        return list(dict.fromkeys(notes))

    def is_greater_version(left, right):
        left_key, right_key = _version_key(left or ''), _version_key(right or '')
        if left_key is not None and right_key is not None:
            return left_key > right_key
        return compare_versions(left, right)

    def get_version_list(number_versions=10, release_only=True, timeout=120, exit_event=None):
        versions = get_versions(number_versions, release_only, timeout, exit_event)
        # Shallow release commits have no ancestry between them. Compare their
        # version numbers in the UI rather than treating them as unrelated branches.
        return [{key: value for key, value in item.items() if key != 'relation'} for item in versions]

    def update_to_version(version, timeout=300, exit_event=None, language=None):
        key = _version_key(version)
        if key is None:
            raise ValueError('Only Genshin versions with portable update support can be installed')
        return update_version(version, timeout, exit_event, language)

    pyappify.get_version_list = get_version_list
    pyappify.get_versions = get_version_list
    pyappify.update_to_version = update_to_version
    changelog.version_key = changelog_version_key
    pyappify.calculate_update_notes = calculate_update_notes
    # PyAppify 1.0.21's UI comparison only accepts v-prefixed numeric versions.
    # Keep the fork's public Genshin tag names in both update and startup UI.
    pyappify.is_greater_version = is_greater_version
    _installed = True
