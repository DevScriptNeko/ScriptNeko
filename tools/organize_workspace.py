"""Reversible relocation of inactive generated workspace directories.

Read-only by default. This never deletes data or reorganizes application sources.
Requires the exact Git worktree root, including supported .git-file worktrees.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ('audit', 'build', 'design-previews', '.ruff_cache', '__pycache__')
HISTORY = Path('.artifacts/workspace-history')
ID_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')


class HousekeepingError(ValueError):
    """An unsafe or inconsistent workspace relocation was refused."""


def _root(value):
    path = Path(os.path.abspath(value))
    if not path.is_dir() or os.path.normcase(str(path.resolve())) != os.path.normcase(str(path)):
        raise HousekeepingError('Workspace must be an existing plain absolute directory')
    _plain(path, path)
    return path


def _plain(root, path):
    """Reject escaping paths, links, junctions and other reparse points."""
    try:
        parts = path.relative_to(root).parts
        path.resolve().relative_to(root)
    except ValueError as exc:
        raise HousekeepingError('Path escapes the workspace') from exc
    current = root
    for part in ('', *parts):
        if part:
            current = current / part
        try:
            details = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(details.st_mode) or getattr(details, 'st_file_attributes', 0) & 0x400:
            raise HousekeepingError(f'Links and reparse points are forbidden: {current}')


def _tracked(root):
    # On Windows, restoring an empty value via putenv may remove it from
    # the process environment. Keep Git's indexed config pairs together.
    environment = os.environ.copy()
    identity = subprocess.run(['git', '-C', str(root), 'rev-parse', '--is-inside-work-tree', '--show-prefix'],
                              capture_output=True, check=False, env=environment)
    # Git discovery walks ancestors. A successful ls-files from a child directory
    # does not prove that the requested directory is this workspace's root.
    # Prefix checks avoid parsing/quoting absolute Unicode paths and also work
    # with legitimate worktrees whose .git metadata is an ordinary pointer file.
    if identity.returncode or identity.stdout.splitlines() != [b'true', b'']:
        raise HousekeepingError('Exact Git workspace root is required')
    result = subprocess.run(['git', '-C', str(root), 'ls-files', '--cached', '-z'],
                            capture_output=True, check=False, env=environment)
    if result.returncode:
        raise HousekeepingError('Cannot verify tracked files; Git workspace is required')
    return [name.decode('utf-8', 'surrogateescape').replace('\\', '/').casefold()
            for name in result.stdout.split(b'\0') if name]


def _inventory(root, directory):
    _plain(root, directory)
    if not directory.is_dir():
        raise HousekeepingError(f'Expected a directory: {directory}')
    entries = []
    files = size = directories = 0
    pending = [directory]
    while pending:
        current = pending.pop()
        _plain(root, current)
        for child in current.iterdir():
            _plain(root, child)
            if child.name.casefold() == '.git':
                raise HousekeepingError(f'Nested Git metadata is forbidden: {child}')
            details = child.lstat()
            relative = child.relative_to(directory).as_posix()
            if stat.S_ISDIR(details.st_mode):
                directories += 1
                entries.append(('directory', relative))
                pending.append(child)
            elif stat.S_ISREG(details.st_mode):
                files += 1
                size += details.st_size
                entries.append(('file', relative, details.st_size, details.st_mtime_ns))
            else:
                raise HousekeepingError(f'Unsupported filesystem entry: {child}')
    # Hash metadata only; do not read or publish file contents or private filenames.
    fingerprint = hashlib.sha256(json.dumps(sorted(entries), ensure_ascii=True).encode()).hexdigest()
    return {'files': files, 'directories': directories, 'bytes': size,
            'metadata_sha256': fingerprint}


def plan(root=ROOT):
    root = _root(root)
    tracked = _tracked(root)
    _plain(root, root / HISTORY)
    if (root / HISTORY).exists() and not (root / HISTORY).is_dir():
        raise HousekeepingError('History location is not a directory')
    items = []
    for name in TARGETS:
        source = root / name
        _plain(root, source)
        if not source.exists():
            continue
        prefix = name.casefold()
        if any(path == prefix or path.startswith(prefix + '/') for path in tracked):
            raise HousekeepingError(f'Tracked files prevent relocating: {name}')
        items.append({'name': name, 'source': name, 'archived': 'items/' + name,
                      'metadata': _inventory(root, source), 'status': 'pending'})
    return {'format': 1, 'workspace': str(root), 'state': 'planned', 'items': items,
            'scope': 'inactive generated directories only; no files are deleted'}


def _write(root, receipt, value):
    _plain(root, receipt)
    temporary = receipt.with_name('receipt-' + uuid.uuid4().hex + '.tmp')
    with temporary.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, indent=2, ensure_ascii=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, receipt)


def apply(root=ROOT, *, receipt_id=None):
    root = _root(root)
    value = plan(root)
    if not value['items']:
        return value
    if receipt_id is None:
        receipt_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:8]
    if not ID_PATTERN.fullmatch(receipt_id):
        raise HousekeepingError('Invalid receipt identifier')
    destination = root / HISTORY / receipt_id
    _plain(root, destination)
    if destination.exists():
        raise HousekeepingError('Receipt destination already exists')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.mkdir(mode=0o700)
    (destination / 'items').mkdir()
    receipt = destination / 'receipt.json'
    value.update(receipt_id=receipt_id, state='moving',
                 created_utc=datetime.now(timezone.utc).isoformat(),
                 rollback_command=f'python tools/organize_workspace.py --root "{root}" rollback "{receipt}"')
    _write(root, receipt, value)
    try:
        for item in value['items']:
            source, target = root / item['source'], destination / item['archived']
            _plain(root, target)
            if target.exists():
                raise HousekeepingError('Refusing to overwrite an archive destination')
            if _inventory(root, source) != item['metadata']:
                raise HousekeepingError(f'Directory changed after planning: {item["name"]}')
            # Repeat the Git check immediately before each move.
            prefix = item['name'].casefold()
            if any(path == prefix or path.startswith(prefix + '/') for path in _tracked(root)):
                raise HousekeepingError(f'Tracked files prevent relocating: {item["name"]}')
            source.rename(target)
            item['status'] = 'archived'
            _write(root, receipt, value)
    except Exception:
        value['state'] = 'incomplete'
        _write(root, receipt, value)
        raise
    value['state'] = 'applied'
    _write(root, receipt, value)
    return {**value, 'receipt': str(receipt)}


def rollback(receipt, *, root=ROOT):
    root = _root(root)
    receipt = Path(os.path.abspath(receipt))
    _plain(root, receipt)
    if (receipt.name != 'receipt.json' or receipt.parent.parent != root / HISTORY
            or not ID_PATTERN.fullmatch(receipt.parent.name)):
        raise HousekeepingError('Use the exact workspace-history receipt.json path')
    if receipt.stat().st_size > 1_000_000:
        raise HousekeepingError('Receipt is unexpectedly large')
    value = json.loads(receipt.read_text(encoding='utf-8'))
    if (value.get('format') != 1 or value.get('workspace') != str(root)
            or value.get('receipt_id') != receipt.parent.name
            or value.get('state') not in {'moving', 'incomplete', 'applied', 'rolling_back', 'rolled_back'}):
        raise HousekeepingError('Receipt does not describe this workspace')
    items = value.get('items')
    if not isinstance(items, list) or len(items) > len(TARGETS):
        raise HousekeepingError('Invalid receipt items')
    seen = set()
    moves = []
    tracked = _tracked(root)
    for item in items:
        if not isinstance(item, dict):
            raise HousekeepingError('Invalid receipt item')
        name = item.get('name')
        if (name not in TARGETS or name in seen or item.get('source') != name
                or item.get('archived') != 'items/' + name):
            raise HousekeepingError('Receipt contains an unauthorized path')
        seen.add(name)
        source, archived = root / name, receipt.parent / item['archived']
        _plain(root, source)
        _plain(root, archived)
        if source.exists() and archived.exists():
            raise HousekeepingError(f'Refusing to overwrite restored directory: {name}')
        if any(path == name.casefold() or path.startswith(name.casefold() + '/') for path in tracked):
            raise HousekeepingError(f'Tracked files prevent restoring: {name}')
        current = archived if archived.exists() else source
        if not current.exists() or _inventory(root, current) != item.get('metadata'):
            raise HousekeepingError(f'Directory metadata no longer matches receipt: {name}')
        if archived.exists():
            moves.append((item, archived, source))
    value['state'] = 'rolling_back'
    _write(root, receipt, value)
    try:
        for item, archived, source in moves:
            _plain(root, source)
            if source.exists():
                raise HousekeepingError(f'Refusing to overwrite restored directory: {item["name"]}')
            archived.rename(source)
            item['status'] = 'restored'
            _write(root, receipt, value)
    except Exception:
        # The journal remains usable for completing an interrupted rollback.
        _write(root, receipt, value)
        raise
    value['state'] = 'rolled_back'
    _write(root, receipt, value)
    return {**value, 'receipt': str(receipt)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    sub = parser.add_subparsers(dest='command')
    sub.add_parser('plan', help='Read-only metadata inventory (default)')
    apply_parser = sub.add_parser('apply', help='Move the allowlisted generated directories')
    apply_parser.add_argument('--receipt-id')
    rollback_parser = sub.add_parser('rollback', help='Restore exactly the recorded directories')
    rollback_parser.add_argument('receipt', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'apply':
            value = apply(args.root, receipt_id=args.receipt_id)
        elif args.command == 'rollback':
            value = rollback(args.receipt, root=args.root)
        else:
            value = plan(args.root)
    except (HousekeepingError, OSError, json.JSONDecodeError) as exc:
        parser.exit(1, f'Refused: {exc}\n')
    print(json.dumps(value, indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
