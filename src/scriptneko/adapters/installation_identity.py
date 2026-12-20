"""Persisted, non-secret installation identity, independent of port and secrets."""
from uuid import UUID, uuid4


def installation_id(data_root):
    path = data_root / 'installation-id'
    if not path.exists():
        try:
            with path.open('x', encoding='ascii') as stream:
                stream.write(str(uuid4()))
        except FileExistsError:
            pass
    return str(UUID(path.read_text(encoding='ascii').strip()))
