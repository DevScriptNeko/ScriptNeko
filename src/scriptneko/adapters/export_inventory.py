"""Read-only inventory of derived export copies; never authorizes deletion."""
from hashlib import sha256
import os
from pathlib import Path
import re
import stat

from scriptneko.paths import within


def digest(path, maximum=64 * 1024**2):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('unsafe')
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        if before.st_size > maximum:
            raise ValueError('oversized')
        result, size = sha256(), 0
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            if size > maximum:
                raise ValueError('oversized')
            result.update(chunk)
        after = path.stat()
        if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                or size != before.st_size):
            raise ValueError('changed')
        return result.hexdigest(), size


def _allocation(exports, issues):
    """Measure the cache's charged regular files without reading their bytes."""
    count, size, unsafe = 0, 0, set()
    def failed(error):
        issues.append({'path': 'exports', 'kind': 'allocation_requires_review'})
    for parent, directories, files in os.walk(exports, onerror=failed, followlinks=False):
        safe_directories = []
        for name in directories:
            relative = (Path(parent) / name).relative_to(exports).as_posix()
            try:
                path = within(parent, name)
                if not stat.S_ISDIR(path.lstat().st_mode):
                    raise ValueError('unsafe')
                safe_directories.append(name)
            except (OSError, ValueError):
                unsafe.add(relative)
                issues.append({'path': relative, 'kind': 'unknown_or_unsafe_directory'})
        directories[:] = safe_directories
        for name in files:
            relative = (Path(parent) / name).relative_to(exports).as_posix()
            try:
                path = within(parent, name)
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode):
                    raise ValueError('unsafe')
                count += 1
                size += info.st_size
            except (OSError, ValueError):
                unsafe.add(relative)
                issues.append({'path': relative, 'kind': 'file_requires_review'})
    return count, size, unsafe


def inventory(data, connection):
    """Metadata and filesystem snapshot under the caller's offline data lease.

    The only runtime artifact consumers currently receive detached bytes, not
    historical paths. Metadata remains provenance, not proof a file may be
    discarded. Unknown/missing/mismatching files are reported and preserved.
    """
    records = {row['id']: dict(row) for row in connection.execute(
        'SELECT id,document_id,output_hash,created_at FROM export_artifacts ORDER BY document_id,id')}
    shared = {}
    for record in records.values():
        shared.setdefault((record['document_id'], record['output_hash']), []).append(record)
    locations = {row['id']: dict(row) for row in connection.execute(
        '''SELECT d.id,d.file_key,p.folder,p.metadata IS NULL AS retired
           FROM documents d JOIN projects p ON p.id=d.project_id''')}
    projections, issues, items, seen = {}, [], [], set()
    for identity, location in locations.items():
        if location['retired']:
            continue  # A reused folder is not the retired project's projection.
        try:
            output = within(data, 'projects', location['folder'], 'output', location['file_key'])
            if output.exists():
                projections[identity] = digest(output)[0]
        except (OSError, ValueError):
            issues.append({'document_id': identity, 'kind': 'projection_requires_review'})
    allocated_files, allocated_bytes, unsafe = 0, 0, set()
    try:
        exports = within(data, 'exports')
        if not exports.exists():
            issues.append({'path': 'exports', 'kind': 'export_cache_missing'})
            exports = None
        elif not stat.S_ISDIR(exports.lstat().st_mode):
            raise ValueError('unsafe')
    except (OSError, ValueError):
        issues.append({'path': 'exports', 'kind': 'export_cache_requires_review'})
        exports = None
    if exports is not None:
        allocated_files, allocated_bytes, unsafe = _allocation(exports, issues)
        for directory in sorted(exports.iterdir()):
            if directory.name in unsafe:
                continue
            try:
                directory = within(exports, directory.name)
                if not directory.is_dir() or not re.fullmatch('[a-f0-9]{32}', directory.name):
                    raise ValueError('unknown')
            except (OSError, ValueError):
                issues.append({'path': directory.name, 'kind': 'unknown_or_unsafe_directory'})
                continue
            for allocated in sorted(directory.iterdir()):
                name = directory.name + '/' + allocated.name
                if name in unsafe:
                    continue
                try:
                    path = within(directory, allocated.name)
                    if not path.is_file():
                        raise ValueError('unknown')
                    fingerprint, size = digest(path)
                    matches = shared.get((directory.name, path.stem[5:]), []) if path.stem.startswith('blob-') else []
                    record = matches[-1] if matches else records.get(path.stem)
                    if record and record['document_id'] == directory.name:
                        seen.update(item['id'] for item in matches) if matches else seen.add(record['id'])
                        state = 'verified' if fingerprint == record['output_hash'] else 'hash_mismatch'
                    else:
                        record, state = None, 'untracked'
                    items.append({'path': name, 'bytes': size, 'state': state,
                                  'artifact_id': record['id'] if record else None,
                                  'artifact_ids': [item['id'] for item in matches] if matches else ([record['id']] if record else []),
                                  'document_id': directory.name,
                                  'matches_current_projection': fingerprint == projections.get(directory.name)})
                except (OSError, ValueError):
                    issues.append({'path': name, 'kind': 'file_requires_review'})
    missing = [{'artifact_id': identity, 'document_id': record['document_id']}
               for identity, record in records.items() if identity not in seen]
    return {'version': 1, 'mode': 'inventory_only', 'deletion_enabled': False,
            'metadata_records': len(records), 'measured_files': len(items),
            'measured_bytes': sum(item['bytes'] for item in items),
            'allocated_files': allocated_files, 'allocated_bytes': allocated_bytes,
            'files': items, 'missing_records': missing, 'issues': issues}
