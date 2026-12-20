"""Authorized canonical character images with CAS, receipts and atomic bytes."""
from hashlib import sha256
import json
import re

from .characters import identity
from .edits import EditError
from .project_configuration import configuration
from .project_covers import MAX_BYTES, ProjectCovers
from .project_info import ProjectInfo
from .projects import ProjectError


def portrait_revision(project_id, character_id, row):
    return sha256(json.dumps([project_id, character_id, row['version'] if row else 0,
                             row['digest'] if row else None]).encode()).hexdigest()


def portrait_descriptor(project_id, character_id, row):
    if not row or row['mime'] is None:
        return None
    return dict(revision=portrait_revision(project_id, character_id, row), mime=row['mime'],
                size=row['size'], sha256=row['digest'])


def snapshot(project_id, character_id, row):
    return dict(success=True, project_id=project_id, character_id=character_id,
                revision=portrait_revision(project_id, character_id, row),
                portrait=portrait_descriptor(project_id, character_id, row))


class CharacterPortraits:
    def __init__(self, work, validate_image, thumbnails):
        self.work, self.validate_image, self.thumbnails = work, validate_image, thumbnails

    @staticmethod
    def authorize(work, actor, project_id, character_id, *, write=False):
        project = ProjectInfo.authorize(work, actor, project_id, write=write, module='characters')
        try:
            identity(character_id)
            rows = configuration(project)['characters']
        except ProjectError as error:
            raise EditError(error.code, str(error)) from error
        if not any(row['id'] == character_id for row in rows):
            raise EditError('not_found', 'Character not found')
        return project

    def read(self, actor, project_id, character_id):
        with self.work() as work:
            self.authorize(work, actor, project_id, character_id)
            return snapshot(project_id, character_id, work.portraits.get(project_id, character_id))

    def list(self, actor, project_id):
        with self.work() as work:
            project = ProjectInfo.authorize(work, actor, project_id, module='characters')
            try:
                rows = configuration(project)['characters']
            except ProjectError as error:
                raise EditError(error.code, str(error)) from error
            images = {row['character_id']: row for row in work.portraits.list(project_id)}
            characters = [row | {'portrait': portrait_descriptor(project_id, row['id'], images.get(row['id']))} for row in rows]
            revision = sha256(json.dumps([project_id, characters, list(images.values())], sort_keys=True).encode()).hexdigest()
            return dict(success=True, project_id=project_id, characters=characters, revision=revision)

    def upload(self, actor, project_id, character_id, values, stream):
        ProjectCovers.command(values)
        with self.work() as work:
            self.authorize(work, actor, project_id, character_id, write=True)
        data = stream.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise EditError('too_large' if data else 'invalid', 'Portrait must contain 1 byte to 5 MiB')
        mime = self.validate_image(data)
        self.thumbnails(data, 'portrait', validated=True)
        return self._write(actor, project_id, character_id, values, data, mime)

    def remove(self, actor, project_id, character_id, values):
        ProjectCovers.command(values)
        return self._write(actor, project_id, character_id, values, None, None)

    def _write(self, actor, project_id, character_id, values, data, mime):
        digest = sha256(data).hexdigest() if data is not None else None
        fingerprint = sha256(json.dumps([project_id, character_id, values['revision'], digest, mime]).encode()).hexdigest()
        with self.work(write=True) as work:
            self.authorize(work, actor, project_id, character_id, write=True)
            receipt = work.portraits.operation(actor.user_id, values['operation_id'])
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'Portrait operation belongs to a different command')
                return json.loads(receipt['result'])
            before = work.portraits.get(project_id, character_id)
            if values['revision'] != portrait_revision(project_id, character_id, before):
                raise EditError('conflict', 'Portrait changed; reload before saving')
            if (before['digest'] if before else None) != digest:
                work.portraits.set(project_id, character_id, (before['version'] if before else 0) + 1, data, mime, digest)
            result = snapshot(project_id, character_id, work.portraits.get(project_id, character_id)) | {'operation_id': values['operation_id']}
            work.portraits.finish(actor.user_id, values['operation_id'], project_id, fingerprint, result)
            work.commit()
            return result

    def content(self, actor, project_id, character_id, revision=None):
        if revision is not None and (not isinstance(revision, str) or not re.fullmatch(r'[a-f0-9]{64}', revision)):
            raise EditError('invalid', 'Valid portrait revision required')
        with self.work() as work:
            self.authorize(work, actor, project_id, character_id)
            row = work.portraits.get(project_id, character_id, content=True)
            if not row or row['content'] is None:
                raise EditError('not_found', 'Portrait not found')
            current = portrait_revision(project_id, character_id, row)
            if revision and revision != current:
                raise EditError('conflict', 'Portrait changed; reload its metadata')
            return row['content'], row['mime'], current

    def thumbnail(self, actor, project_id, character_id, revision=None):
        data, _, _ = self.content(actor, project_id, character_id, revision)
        return self.thumbnails(data, 'portrait')
