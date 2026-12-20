"""Authorized project cover commands. Revisions prevent stale writes and ABA."""
from hashlib import sha256
import json
import re

from .edits import EditError
from .project_info import ProjectInfo

MAX_BYTES = 5 * 1024 * 1024


def cover_revision(project_id, row):
    return sha256(json.dumps([project_id, row['version'] if row else 0,
                             row['digest'] if row else None]).encode()).hexdigest()


def cover_descriptor(project_id, row):
    if not row or row['mime'] is None:
        return None
    return dict(revision=cover_revision(project_id, row), mime=row['mime'], size=row['size'], sha256=row['digest'])


def snapshot(project_id, row):
    return dict(success=True, project_id=project_id, revision=cover_revision(project_id, row),
                cover=cover_descriptor(project_id, row))


class ProjectCovers:
    def __init__(self, work, validate_image, thumbnails):
        self.work, self.validate_image, self.thumbnails = work, validate_image, thumbnails

    def read(self, actor, project_id):
        with self.work() as work:
            ProjectInfo.authorize(work, actor, project_id, module=None)
            return snapshot(project_id, work.covers.get(project_id))

    @staticmethod
    def command(values):
        if (not isinstance(values, dict) or set(values) != {'revision', 'operation_id'}
                or not isinstance(values['revision'], str)
                or not re.fullmatch(r'[a-f0-9]{64}', values['revision'])
                or not isinstance(values['operation_id'], str)
                or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', values['operation_id'])):
            raise EditError('invalid', 'Cover revision and operation_id required')

    def upload(self, actor, project_id, values, stream):
        self.command(values)
        with self.work() as work:
            ProjectInfo.authorize(work, actor, project_id, write=True, module=None)
        data = stream.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise EditError('too_large' if data else 'invalid', 'Cover must contain 1 byte to 5 MiB')
        mime = self.validate_image(data)
        self.thumbnails(data, 'cover', validated=True)
        return self._write(actor, project_id, values, data, mime)

    def remove(self, actor, project_id, values):
        self.command(values)
        return self._write(actor, project_id, values, None, None)

    def _write(self, actor, project_id, values, data, mime):
        digest = sha256(data).hexdigest() if data is not None else None
        fingerprint = sha256(json.dumps([project_id, values['revision'], digest, mime]).encode()).hexdigest()
        with self.work(write=True) as work:
            ProjectInfo.authorize(work, actor, project_id, write=True, module=None)
            receipt = work.covers.operation(actor.user_id, values['operation_id'])
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'Cover operation belongs to a different command')
                return json.loads(receipt['result'])
            before = work.covers.get(project_id)
            if values['revision'] != cover_revision(project_id, before):
                raise EditError('conflict', 'Cover changed; reload before saving')
            # Same content is a confirmed no-op; still bind the command receipt.
            if (before['digest'] if before else None) != digest:
                work.covers.set(project_id, (before['version'] if before else 0) + 1, data, mime, digest)
            result = snapshot(project_id, work.covers.get(project_id)) | {'operation_id': values['operation_id']}
            work.covers.finish(actor.user_id, values['operation_id'], project_id, fingerprint, result)
            work.commit()
            return result

    def content(self, actor, project_id, revision):
        if revision is not None and (not isinstance(revision, str) or not re.fullmatch('[a-f0-9]{64}', revision)):
            raise EditError('invalid', 'Valid cover content revision required')
        with self.work() as work:
            ProjectInfo.authorize(work, actor, project_id, module=None)
            row = work.covers.get(project_id, content=True)
            if not row or row['content'] is None:
                raise EditError('not_found', 'Cover not found')
            if revision and revision != cover_revision(project_id, row):
                raise EditError('conflict', 'Cover changed; reload its metadata')
            return row['content'], row['mime'], cover_revision(project_id, row)

    def thumbnail(self, actor, project_id, revision):
        data, _, _ = self.content(actor, project_id, revision)
        return self.thumbnails(data, 'cover')
