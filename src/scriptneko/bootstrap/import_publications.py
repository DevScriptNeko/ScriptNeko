"""Transfer publication ownership only inside an exclusive, private data copy."""
import json
import re
from scriptneko.paths import components, within
from scriptneko.adapters.project_import_recovery import ImportPublication, identity, inventory
from scriptneko.adapters.format_files import atomic_write
from scriptneko.adapters.integrity_json import read_evidence
from scriptneko.domain.project_intake import valid_source_import_receipt


def publication(data_root, relative):
    """Invalid/unknown evidence is retained, never promoted to ownership."""
    try:
        if not isinstance(relative, str) or not re.fullmatch(r'import-recovery/[a-f0-9]{64}\.json', relative):
            return None
        path = within(data_root, relative)
        if path.stat().st_size > 16384:
            return None
        data = read_evidence(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or len(components(data.get('folder'))) != 1:
            return None
        receipt = data.get('receipt')
        if not valid_source_import_receipt(receipt):
            return None
        result = ImportPublication(data_root / 'projects', data['folder'], receipt)
        if result.path != path:
            return None
        result.record = result.read()
        return result
    except (OSError, ValueError, TypeError):
        return None


def bind(copied, target):
    record = copied.record | {'directory_id': identity(target)}
    atomic_write(copied.path, json.dumps(record, ensure_ascii=False).encode('utf-8'))


def transfer(source, destination):
    """Caller holds the source lease; destination is its unpublished staging."""
    directory = within(source, 'import-recovery')
    if not directory.exists():
        return []
    transferred = []
    for path in sorted(directory.glob('*.json')):
        relative = path.relative_to(source).as_posix()
        original = publication(source, relative)
        if original is None:
            continue
        target = within(source / 'projects', original.folder)
        if not target.exists() or identity(target) != original.record['directory_id']:
            continue
        copied = publication(destination, relative)
        if copied is None or copied.record != original.record:
            raise ValueError('Publication evidence changed during data copy')
        new_target = within(destination / 'projects', original.folder)
        inventory(new_target, inventory(target))
        bind(copied, new_target)
        transferred.append(relative)
    return transferred


def restore(data_root, claims, files, directories):
    """Only format-2 verified backup claims authorize rebinding a copied inode."""
    for relative in claims:
        copied = publication(data_root, relative)
        if copied is None:
            raise ValueError('Invalid publication evidence in backup')
        prefix = 'data/projects/' + copied.folder
        if prefix not in directories:
            raise ValueError('Publication directory missing from backup')
        prefix += '/'
        expected = {name[len(prefix):]: ['directory'] for name in directories if name.startswith(prefix)}
        expected.update({name[len(prefix):]: ['file', record['size'], record['sha256']]
                         for name, record in files.items() if name.startswith(prefix)})
        target = within(data_root / 'projects', copied.folder)
        inventory(target, expected)
        bind(copied, target)
