"""Identity-scoped native preferences, with explicit legacy recovery."""
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import uuid4

from scriptneko.settings import DeviceSettings


def identity_key(identity):
    return hashlib.sha256(json.dumps([identity['server_id'], identity['project_id'],
                                     identity['actor_id']]).encode()).hexdigest()[:32]


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode('utf-8')


def _publish_new(path, content):
    """Publish complete bytes without replacing an existing preference/draft."""
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        with temporary.open('xb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class Preferences:
    def __init__(self, identity, *, root=None):
        base = Path(root or os.environ.get('SCRIPTNEKO_DATA_DIR') or
                    Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'GTRTranslator')
        self.path = base / 'devices' / ('native_overlay_' + identity_key(identity) + '.json')
        self.import_path = self.path.with_suffix('.import.json')
        self.warning = ''

    def ensure_ready(self):
        if self.import_path.exists():
            raise ValueError('Unfinished preferences import; repeat --import-preferences with the same source')

    def load(self, defaults):
        self.ensure_ready()
        result = dict(defaults)
        try:
            loaded = json.loads(self.path.read_text(encoding='utf-8'))
            DeviceSettings.parse(loaded)
            # Proofreading is owned by account-wide Global Settings. Old device
            # fields cannot override it or return to the saved native config.
            loaded = {key: value for key, value in loaded.items()
                      if key not in {'spellcheck', 'spellcheck_language'}}
            result.update(loaded)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError):
            self.warning = 'native.preferencesInvalid'
        return result

    def save(self, settings):
        self.ensure_ready()
        settings = {key: value for key, value in settings.items()
                    if key not in {'spellcheck', 'spellcheck_language'}}
        DeviceSettings.parse(settings)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + '.' + uuid4().hex + '.tmp')
        try:
            temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def import_legacy(self, path):
        """Resume an explicit import after failure; never merge or replace data.

        The journal gates normal use until both files have been published. The
        launcher holds the identity's single-instance lease before entering here.
        Source files and any differing destination bytes are always preserved.
        """
        path = Path(path)
        raw = path.read_bytes()
        loaded = json.loads(raw.decode('utf-8'))
        DeviceSettings.parse(loaded)
        source_drafts = path.with_suffix('.drafts.json')
        target_drafts = self.path.with_suffix('.drafts.json')
        records = {}
        draft_bytes = None
        if source_drafts.exists():
            draft_bytes = source_drafts.read_bytes()
            source_records = json.loads(draft_bytes.decode('utf-8'))
            if not isinstance(source_records, dict):
                raise ValueError('Invalid legacy drafts')
            for key, record in source_records.items():
                if (not re.fullmatch(r'[1-9][0-9]*', key) or not isinstance(record, dict)
                        or not isinstance(record.get('content'), str)):
                    raise ValueError('Invalid legacy draft')
                # Old revision/request/remote fields cannot establish ownership.
                # Keep only the text; explicit comparison obtains current state.
                records[key] = dict(content=record['content'], revision=0, unverified=True)
        journal = dict(version=1, source=hashlib.sha256(raw).hexdigest(),
                       drafts_source=hashlib.sha256(draft_bytes).hexdigest() if draft_bytes is not None else None,
                       settings=loaded, drafts=records)
        if self.import_path.exists():
            if self.import_path.read_bytes() != _encode(journal):
                raise ValueError('Unfinished import has a different source; restore the original import files')
        else:
            if self.path.exists():
                raise ValueError('Identity already has preferences')
            if target_drafts.exists():
                raise ValueError('Identity already has drafts')
            self.path.parent.mkdir(parents=True, exist_ok=True)
            _publish_new(self.import_path, _encode(journal))

        outputs = [(target_drafts, _encode(records) if records else None), (self.path, _encode(loaded))]
        # Check the entire pair before publishing either missing member.
        for target, content in outputs:
            if target.exists() and (content is None or target.read_bytes() != content):
                raise ValueError('Imported files changed; refusing to overwrite preferences or drafts')
        for target, content in outputs:
            if content is not None and not target.exists():
                _publish_new(target, content)
        self.import_path.unlink()
