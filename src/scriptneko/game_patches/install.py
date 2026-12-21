"""Offline delta reconstruction feeding the existing recoverable native engine."""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

from scriptneko.game_application.native import NativeGameApplication, GameApplicationError, _journal
from scriptneko.game_library.paths import GameLibraryPathError, validated_local_root, pinned_directory, read_scope
from .delta import decode as decode_blocks, BLOCK, MAX_BYTES
from . import short_stock_delta
from .errors import PatchError
from .reader import checked_stream, hash_stream, load_release, package_lease, require, strict_json, MAX_JSON


def _hash(root, relative, checkpoint=None, *, reader=None):
    with (reader.open(relative) if reader is not None else checked_stream(root, relative, {})) as source:
        return hash_stream(source, checkpoint=checkpoint)


def _originals(root, manifest, items, checkpoint=None, *, reader=None, observed=None):
    """Match original bytes, reading each completed receipt at most once."""
    found = {}
    missing = {}
    for item in items:
        if checkpoint:
            checkpoint()
        actual = observed[item['name']] if observed is not None else _hash(root, item['path'], checkpoint, reader=reader)
        if actual == item['original']:
            found[item['name']] = item['path']
        else:
            missing[item['name']] = item
    if not missing:
        return found
    operations = root / '.scriptneko' / 'operations'
    try:
        with pinned_directory(operations):
            candidates = []
            for candidate in operations.iterdir():
                require(len(candidates) < 1024, 'backup_limit')
                if re.fullmatch('[a-f0-9]{32}', candidate.name):
                    candidates.append(candidate.name)
            for identity in sorted(candidates):
                if checkpoint:
                    checkpoint()
                prefix = '.scriptneko/operations/' + identity
                try:
                    with (reader.open(prefix + '/receipt.json') if reader is not None else
                          checked_stream(root, prefix + '/receipt.json', {})) as stream:
                        raw = stream.read(MAX_JSON + 1)
                    require(len(raw) <= MAX_JSON, 'invalid_backup')
                    receipt = _journal(strict_json(raw), manifest['plan'])
                    if (receipt['phase'] != 'completed' or not receipt['backup']
                            or receipt['operation_id'] != identity):
                        continue
                except (GameApplicationError, GameLibraryPathError, OSError, PatchError):
                    continue
                for entry in receipt['entries']:
                    item = missing.get(entry['name'])
                    if not item or 'kind' in entry or entry['before'] != item['original']:
                        continue
                    relative = prefix + '/originals/' + str(entry['index']) + '.bin'
                    try:
                        actual = _hash(root, relative, checkpoint, reader=reader)
                    except (GameLibraryPathError, OSError, PatchError) as error:
                        if getattr(error, 'code', None) == 'aborted':
                            raise
                        continue
                    if actual == item['original']:
                        found[item['name']] = relative
                        del missing[item['name']]
                        if not missing:
                            return found
    except (GameLibraryPathError, FileNotFoundError):
        pass
    raise PatchError('baseline_unavailable')


def _baseline(root, manifest, item, checkpoint=None, *, reader=None):
    """Single-file interface also used by optional projections."""
    return _originals(root, manifest, [item], checkpoint, reader=reader)[item['name']]


def _safe(action):
    try:
        return action()
    except (GameApplicationError, GameLibraryPathError, OSError) as error:
        code = getattr(error, 'code', 'filesystem_error')
        raise PatchError(code, differences=getattr(error, 'differences', ())) from error


@contextmanager
def _safe_read_scope(root):
    try:
        with read_scope(root) as reader:
            yield reader
    except (GameApplicationError, GameLibraryPathError, OSError) as error:
        raise PatchError(getattr(error, 'code', 'filesystem_error')) from error


def inspect_release(package_dir, game_dir):
    manifest = load_release(package_dir)
    return _safe(lambda: NativeGameApplication().inspect(Path(game_dir), manifest['plan']))


def recover_release(package_dir, game_dir, on_progress=None):
    manifest = load_release(package_dir)
    return _safe(lambda: NativeGameApplication().recover(Path(game_dir), manifest['plan'], on_progress))


def _apply(root, manifest, outputs, backup, on_progress, checkpoint, *, extras=None, restore_extras=False):
    committing = False

    def guard(phase):
        nonlocal committing
        if not committing and checkpoint:
            checkpoint()
        if phase == 'committing':
            committing = True
            if on_progress:
                on_progress({'phase': phase, 'done': 0, 'total': 0, 'cancellable': False})

    def report(value):
        if on_progress:
            on_progress(dict(value, cancellable=not committing and value['phase'] not in
                             ('rolling_back', 'recovery_required', 'completed')))

    engine = NativeGameApplication()
    result = _safe(lambda: engine.run(root, manifest['plan'], outputs, uuid4().hex,
                                     backup, report, checkpoint=guard,
                                     extras=extras, restore_extras=restore_extras))
    if restore_extras:
        return result
    # A previous install may have retained originals despite the current
    # checkbox, or the user's first install may have discarded them. Check
    # through the same receipt and hash path that Restore actually uses.
    available = False
    if not result.get('cleanupPending'):
        try:
            with engine._locked(root, write=True) as fs:
                state, pending = engine._metadata(fs, manifest['plan'])
                require(pending is None, 'recovery_required')
                observed = None
                if state:
                    require(engine._matches(fs, state), 'source_changed')
                    engine._extra_backups(fs, manifest['plan'], state.get('extras', []))
                    observed = {item['name']: item['applied'] for item in state['files']}
                _originals(root, manifest, manifest['files'], reader=fs.reader, observed=observed)
                available = True
        except (GameApplicationError, GameLibraryPathError, OSError, PatchError):
            # Installation already committed. Never report failed installation
            # or promise a restore when its evidence cannot be verified.
            pass
    return dict(result, backupRequested=backup, backupCreated=result['backup'], restoreAvailable=available)


def decode(original, payload, output, *, original_size, output_size, algorithm, checkpoint=None, progress=None):
    if algorithm != short_stock_delta.ALGORITHM:
        return decode_blocks(original, payload, output, original_size=original_size, output_size=output_size,
                             algorithm=algorithm, checkpoint=checkpoint, progress=progress)
    if checkpoint:
        checkpoint()
    raw = original.read(BLOCK)
    require(len(raw) == original_size, 'source_changed')
    revised = short_stock_delta.decode(raw, payload.read(short_stock_delta.MAX_WIRE + 1), output_size=output_size)
    output.write(revised)
    if progress:
        progress(len(revised))
    return {'size': len(revised), 'sha256': sha256(revised).hexdigest()}


def install_release(package_dir, game_dir, backup=True, on_progress=None, checkpoint=None):
    """No game writes occur before every delta and output hash is verified."""
    require(type(backup) is bool, 'invalid_operation')
    package_dir, root = Path(package_dir), _safe(lambda: validated_local_root(Path(game_dir)))
    manifest = load_release(package_dir)
    pending = _safe(lambda: NativeGameApplication().inspect(root, manifest['plan']))
    require(not pending['pending'], 'recovery_required')
    required = (sum(item['output']['size'] for item in manifest['files'] if item['payload'])
                + sum(item['output']['size'] for item in manifest.get('extras', [])))
    outputs, extras = [], []
    with TemporaryDirectory(prefix='sn-patch-') as temporary:
        stage = Path(temporary)
        require(shutil.disk_usage(stage).free >= required + 128 * 1024**2, 'storage_full')
        with ExitStack() as leases:
            # Pin package and installation roots while all delta sources are read.
            leases.enter_context(package_lease(package_dir))
            reader = leases.enter_context(_safe_read_scope(root))
            observed = {}
            outstanding = []
            for item in manifest['files']:
                if checkpoint:
                    checkpoint()
                current = _safe(lambda: _hash(root, item['path'], checkpoint, reader=reader))
                observed[item['name']] = current
                if current != item['output']:
                    outstanding.append(item)
            sources = _originals(root, manifest, outstanding, checkpoint, reader=reader, observed=observed)
            for index, item in enumerate(manifest['files']):
                if checkpoint:
                    checkpoint()
                if item['name'] not in sources:
                    output = root.joinpath(*item['path'].split('/'))
                else:
                    baseline = sources[item['name']]
                    if item['payload'] is None:
                        output = root.joinpath(*baseline.split('/'))
                    else:
                        payload = item['payload']
                        output = stage / str(index)
                        with reader.open(baseline) as original, checked_stream(
                                package_dir, payload['path'], payload) as delta, output.open('xb') as target:
                            require(hash_stream(delta, payload['size'], checkpoint) ==
                                    {k: payload[k] for k in ('size', 'sha256')}, 'payload_changed')
                            delta.seek(0)
                            require(hash_stream(original, item['original']['size'], checkpoint) == item['original'], 'source_changed')
                            original.seek(0)

                            def report(done):
                                if on_progress:
                                    on_progress({'phase': 'decoding', 'done': done, 'total': item['output']['size'],
                                                 'file': item['path'], 'cancellable': True})
                            result = decode(original, delta, target, original_size=item['original']['size'],
                                            output_size=item['output']['size'], algorithm=payload['algorithm'],
                                            checkpoint=checkpoint, progress=report)
                            require(result == item['output'], 'output_mismatch')
                            target.flush()
                            os.fsync(target.fileno())
                outputs.append({'name': item['name'], 'path': output, **item['output']})
            for index, item in enumerate(manifest.get('extras', [])):
                payload = item['payload']
                output = stage / f'extra-{index}'
                digest, size = sha256(), 0
                with checked_stream(package_dir, payload['path'], payload) as source, output.open('xb') as target:
                    while raw := source.read(1024**2):
                        if checkpoint:
                            checkpoint()
                        size += len(raw)
                        require(size <= item['output']['size'], 'payload_changed')
                        digest.update(raw)
                        target.write(raw)
                        if on_progress:
                            on_progress({'phase': 'decoding', 'done': size, 'total': item['output']['size'],
                                         'file': item['path'], 'cancellable': True})
                    require({'size': size, 'sha256': digest.hexdigest()} == item['output'], 'payload_changed')
                    target.flush()
                    os.fsync(target.fileno())
                extras.append({'path': item['path'], 'source': output, **item['output']})
        # The native engine reacquires/checks installed state under its cross-
        # process lock; no earlier path check substitutes for that authority.
        return _apply(root, manifest, outputs, backup, on_progress, checkpoint, extras=extras)


def restore_originals(package_dir, game_dir, on_progress=None, checkpoint=None):
    manifest = load_release(package_dir)
    root = _safe(lambda: validated_local_root(Path(game_dir)))
    outputs = []
    with _safe_read_scope(root) as reader:
        sources = _originals(root, manifest, manifest['files'], checkpoint, reader=reader)
        for item in manifest['files']:
            baseline = sources[item['name']]
            outputs.append({'name': item['name'], 'path': root.joinpath(*baseline.split('/')), **item['original']})
    # Retain the currently applied patch too; a failed restore has the same
    # rollback guarantees and never consumes the only copy of the originals.
    return _apply(root, manifest, outputs, True, on_progress, checkpoint, restore_extras=True)
