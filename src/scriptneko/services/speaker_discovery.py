"""Administrator-reviewed source speakers, without indexing or project writes."""

import json
import re
from threading import BoundedSemaphore

from scriptneko.formats import FormatError
from .edits import EditError, EditService
from .projects import ProjectError
from .speakers import speaker_id

MAX_SPEAKERS = 10000
MAX_DIALOGUES = 1_000_000
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_SAMPLES = 3
MAX_SAMPLE_TEXT = 180


class Inventory:
    def __init__(self):
        self.speakers, self.dialogues, self.unknown = {}, 0, 0

    def consume(self, file_key, units):
        # Validate the whole document before counting it, so a failed file can
        # never leave a partially accepted speaker inventory.
        for unit in units:
            if unit.speaker is not None and (
                    not isinstance(unit.speaker, str) or len(unit.speaker) > 512):
                raise FormatError('speaker', 'Source speaker must be text up to 512 characters')
            try:
                unit.source.encode('utf-8')
                if unit.speaker is not None:
                    unit.speaker.encode('utf-8')
            except UnicodeError as error:
                raise FormatError('speaker', 'Source dialogue and speaker must be Unicode') from error
        if self.dialogues + len(units) > MAX_DIALOGUES:
            raise EditError('too_large', 'Project exceeds discovery dialogue limits')
        names = {unit.speaker for unit in units if unit.speaker is not None}
        if len(set(self.speakers) | names) > MAX_SPEAKERS:
            raise EditError('too_large', 'Project exceeds discovery speaker limits')
        self.dialogues += len(units)
        for unit in units:
            name = unit.speaker
            if name is None:
                self.unknown += 1
                continue
            row = self.speakers.setdefault(name, dict(id=speaker_id(name), speaker=name, count=0,
                                                    file_count=0, samples=[]))
            row['count'] += 1
            if len(row['samples']) < MAX_SAMPLES:
                row['samples'].append(dict(file_key=file_key, source=unit.source[:MAX_SAMPLE_TEXT]))
        for name in names:
            self.speakers[name]['file_count'] += 1

    def rows(self):
        return [self.speakers[name] for name in sorted(self.speakers, key=lambda name: (name.casefold(), name))]


class SpeakerDiscovery:
    def __init__(self, configuration, sources):
        self.configuration, self.sources = configuration, sources
        self.slots = BoundedSemaphore(2)

    @staticmethod
    def request(body):
        if (not isinstance(body, dict) or set(body) - {'recipe_names', 'expected_revision', 'expected_source_revision'}
                or not {'recipe_names', 'expected_revision'} <= set(body)):
            raise EditError('invalid', 'Format recipe names and configuration revision required')
        names = body['recipe_names']
        if (not isinstance(names, list) or not 1 <= len(names) <= 100
                or any(not isinstance(name, str) or not name or len(name) > 256 for name in names)
                or len(set(names)) != len(names)):
            raise EditError('invalid', 'Select 1–100 unique format recipe names')
        try:
            for name in names:
                name.encode('utf-8')
        except UnicodeError as error:
            raise EditError('invalid', 'Recipe names must be Unicode') from error
        for key in ('expected_revision', 'expected_source_revision'):
            if key in body and (not isinstance(body[key], str) or not re.fullmatch('[a-f0-9]{64}', body[key])):
                raise EditError('invalid', 'Expected revisions must contain 64 lowercase hex digits')
        return names

    def read_configuration(self, actor, project_id):
        try:
            self.configuration.require_modules(actor.user_id, project_id, 'characters', 'dialogues')
            return self.configuration.read(actor.user_id, project_id, admin=True)
        except ProjectError as error:
            raise EditError('forbidden' if error.code == 'unauthenticated' else error.code, str(error)) from error

    def discover(self, actor, project_id, body):
        EditService.validate_actor(actor)
        names = self.request(body)
        before = self.read_configuration(actor, project_id)
        if before['revision'] != body['expected_revision']:
            raise EditError('conflict', 'Project configuration changed; reload it before mapping speakers')
        if not self.slots.acquire(blocking=False):
            raise EditError('unavailable', 'Source discovery is busy; retry shortly')
        try:
            inventory = Inventory()
            snapshot = self.sources(before, names, inventory.consume)
            after = self.read_configuration(actor, project_id)
            if after['revision'] != before['revision']:
                raise EditError('conflict', 'Project configuration changed during discovery')
            if 'expected_source_revision' in body and body['expected_source_revision'] != snapshot['source_revision']:
                raise EditError('conflict', 'Source files or format recipes changed; review speaker mappings again')
            result = dict(success=True, project_id=project_id, configuration_revision=before['revision'],
                          source_revision=snapshot['source_revision'], recipe_names=names,
                          speakers=inventory.rows(), files=snapshot['files'], summary=dict(
                              files_total=len(snapshot['files']),
                              files_parsed=sum(row['status'] == 'parsed' for row in snapshot['files']),
                              files_failed=sum(row['status'] == 'error' for row in snapshot['files']),
                              dialogues_total=inventory.dialogues, unknown_speaker_dialogues=inventory.unknown))
            if len(json.dumps(result, ensure_ascii=False).encode('utf-8')) > MAX_RESPONSE_BYTES:
                raise EditError('too_large', 'Speaker inventory exceeds 2 MiB; select fewer format recipes')
            return result
        finally:
            self.slots.release()
