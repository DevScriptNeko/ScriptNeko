"""Publication intents for ZIP imports; accessed under the project writer lock.

The database receipt is authoritative after commit. Before commit, an intent
permits adopting only the original directory with exactly the uploaded content.
No recovery path deletes or overwrites a published directory.
"""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from scriptneko.paths import within
from scriptneko.services.projects import ProjectError
from .format_files import atomic_write
from .integrity_json import read_evidence


def conflict():
    return ProjectError('conflict', 'Interrupted import does not match this upload or its files; preserve files and review recovery')


def identity(path):
    info = path.stat()
    if not path.is_dir() or not info.st_ino:
        raise conflict()
    return [info.st_dev, info.st_ino]


def inventory(root, expected=None):
    """Compare exact names/types/sizes before hashing; never follow links."""
    result, pending = {}, [root]
    def files():
        while pending:
            directory = pending.pop()
            for child in directory.iterdir():
                key = child.relative_to(root).as_posix()
                child = within(root, key)
                if expected is not None and key not in expected:
                    raise conflict()
                if child.is_dir():
                    if expected is not None and expected[key] != ['directory']:
                        raise conflict()
                    result[key] = ['directory']
                    pending.append(child)
                elif child.is_file():
                    size = child.stat().st_size
                    if expected is not None and expected[key][:2] != ['file', size]:
                        raise conflict()
                    yield key, child, size
                else:
                    raise conflict()

    def digest(item):
        key, child, size = item
        with child.open('rb') as stream:
            return key, ['file', size, hashlib.file_digest(stream, 'sha256').hexdigest()]

    # Disk-open latency dominated the measured retry. Keep at most four readers
    # and eight queued results; no unbounded future list or file buffering.
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix='import-hash') as pool:
        for key, value in pool.map(digest, files(), buffersize=8):
            if expected is not None and value != expected[key]:
                raise conflict()
            result[key] = value
    if expected is not None and result != expected:
        raise conflict()
    return result


class ImportPublication:
    def __init__(self, root, folder, receipt):
        self.root, self.folder, self.receipt = root, folder, receipt
        directory = within(root.parent, 'import-recovery')
        key = hashlib.sha256(folder.casefold().encode('utf-8')).hexdigest()
        self.path = within(directory, key + '.json')
        self.record = None

    def read(self):
        if not self.path.exists():
            return None
        try:
            if self.path.stat().st_size > 16384:
                raise conflict()
            data = read_evidence(self.path.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or set(data) != {'version', 'folder', 'receipt', 'directory_id'} or \
                    type(data.get('version')) is not int or data['version'] != 1 or \
                    data.get('folder') != self.folder or data.get('receipt') != self.receipt:
                raise conflict()
            directory_id = data['directory_id']
            if not isinstance(directory_id, list) or len(directory_id) != 2 or \
                    any(type(value) is not int or value < 0 for value in directory_id) or not directory_id[1]:
                raise conflict()
            return data
        except (ValueError, UnicodeError) as exc:
            raise conflict() from exc

    def prepare(self, content, *, expected=None):
        target = within(self.root, self.folder)
        previous = self.read()
        matches = [child for child in self.root.iterdir() if child.name.casefold() == self.folder.casefold()]
        if matches:
            if not previous or len(matches) != 1 or matches[0].name != self.folder or \
                    previous.get('directory_id') != identity(target):
                raise conflict()
            # The ZIP extractor already hashes each decoded byte while writing
            # private staging. Reuse that snapshot instead of reopening every file.
            inventory(target, inventory(content) if expected is None else expected)
            self.record = previous
            return True
        self.record = {'version': 1, 'folder': self.folder, 'receipt': self.receipt,
                       'directory_id': identity(content)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, json.dumps(self.record, ensure_ascii=False).encode('utf-8'))
        return False

    def forget(self):
        # Cleanup is optional after the authoritative DB commit. A stale intent
        # can be removed on the next matching replay without touching project files.
        try:
            if self.read() == self.record:
                self.path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass

    def acknowledge(self):
        try:
            self.record = self.read()
            if self.record is not None:
                self.forget()
        except (OSError, ValueError):
            pass
