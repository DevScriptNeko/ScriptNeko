"""Explicit avatar adoption with durable intents and create-only publication.

Run under the installation lease. Originals are never removed or overwritten.
After a process crash, a pending intent recognizes only its own exact bytes.
"""
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import tempfile

from scriptneko.adapters.image_validation import EXTENSIONS, validate_upload
from scriptneko.adapters.persistence.avatar_adoption import AvatarImports
from scriptneko.adapters.persistence.speakers import SpeakersRepository
from scriptneko.adapters.speaker_avatars import destination, MAX_BYTES
from scriptneko.paths import within
from scriptneko.services.edits import EditError
from scriptneko.services.speakers import speaker_id


def legacy_name(speaker):
    return re.sub(r'[^A-Za-z0-9_\- ]', '_', speaker).strip() or 'unknown'


def bounded_read(path):
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('Avatar must be a regular file')
    with path.open('rb') as stream:
        return stream.read(MAX_BYTES + 1)


def valid_image(path):
    data = bounded_read(path)
    if len(data) > MAX_BYTES:
        raise EditError('too_large', 'Avatar exceeds 5 MiB')
    validate_upload(data)
    return data


def inventory(directory):
    try:
        root = within(directory, 'postacie')
        if not root.exists():
            return {}
        children = []
        for child in root.iterdir():
            if child.suffix.lower() in EXTENSIONS:
                if len(children) >= 10000:
                    raise RuntimeError('Avatar inventory exceeds 10000 images; review before adoption')
                children.append(child)
    except (OSError, ValueError):
        return {'': dict(issue='avatar_directory_unavailable')}
    found = {}
    for child in children:
        try:
            path = within(root, child.name)
            data = bounded_read(path)
            found[child.name] = dict(read_sha256=sha256(data).hexdigest(), oversized=len(data) > MAX_BYTES,
                                    issue='too_large' if len(data) > MAX_BYTES else None)
        except (OSError, ValueError):
            found[child.name] = dict(issue='source_unavailable')
    return found


def plans(directory, names, found):
    aliases = {}
    for name in names:
        aliases.setdefault(legacy_name(name).casefold(), []).append(name)
    sources = {}
    for source in found:
        sources.setdefault(Path(source).stem.casefold(), []).append(source)
    result = []
    for source, original in found.items():
        owners = aliases.get(Path(source).stem.casefold(), []) if source else []
        evidence = original | {'candidates': [speaker_id(name) for name in owners]}
        issue = original['issue']
        name = owners[0] if len(owners) == 1 else None
        state, digest = 'blocked', None
        if not issue:
            if not owners:
                issue = 'unknown_speaker'
            elif len(owners) > 1:
                issue = 'ambiguous_speaker'
            elif len(sources[Path(source).stem.casefold()]) > 1:
                issue = 'ambiguous_source'
            else:
                try:
                    root = within(directory, 'postacie')
                    current = destination(root, name)
                    if current.exists():
                        evidence['current_sha256'] = sha256(valid_image(current)).hexdigest()
                        state = 'kept'
                    else:
                        data = valid_image(within(root, source))
                        digest = sha256(data).hexdigest()
                        if digest != original['read_sha256']:
                            raise RuntimeError('Avatar source changed during capture')
                        state = 'pending'
                except (OSError, ValueError) as error:
                    issue = error.code if isinstance(error, EditError) else 'image_unavailable'
        result.append((source, evidence, state, issue, name, digest))
    return result


def capture_project(work, project, directory, *, names):
    """Also used by ZIP import; new drafts have no imported speakers yet."""
    found = inventory(directory)
    prepared = plans(directory, names, found)
    if inventory(directory) != found:
        raise RuntimeError('Avatar sources changed during capture; stop external writers')
    repo = AvatarImports(work.connection)
    for source, evidence, state, issue, name, digest in prepared:
        repo.capture(project.id, source, evidence, state, issue, name, digest)


def publish_new(target, data, identity):
    """A hard link publishes complete fsynced bytes atomically without replacing."""
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f'.avatar-import-{identity}-', dir=target.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, target)
    finally:
        os.unlink(temporary)


def finish(work_factory, projects, identity):
    with work_factory() as work:
        row = AvatarImports(work.connection).get(identity)
        if row is None or row['state'] != 'pending':
            return
        project = work.projects.get(row['project_id'])
        names = SpeakersRepository(work.connection).names(project.id) if project else []
    issue = None
    try:
        if project is None or row['speaker'] not in names:
            issue = 'speaker_unavailable'
        else:
            root = within(projects, project.folder, 'postacie')
            target = destination(root, row['speaker'])
            # A crash after publication is recognized without requiring the old source.
            if target.exists():
                if sha256(valid_image(target)).hexdigest() != row['expected_sha256']:
                    issue = 'destination_changed'
            else:
                data = valid_image(within(root, row['source_name']))
                if sha256(data).hexdigest() != row['expected_sha256']:
                    issue = 'source_changed'
                else:
                    publish_new(target, data, identity)
    except (OSError, ValueError) as error:
        issue = error.code if isinstance(error, EditError) else 'publication_unavailable'
    with work_factory(write=True) as work:
        repo = AvatarImports(work.connection)
        if repo.get(identity) != row:
            raise RuntimeError('Avatar intent changed during publication')
        repo.transition(identity, 'blocked' if issue else 'published', issue, action='publish')
        work.commit()


def migrate_avatars(work_factory, projects):
    with work_factory() as work:
        captured = work.connection.execute('SELECT captured FROM avatar_adoption WHERE version=1').fetchone()[0]
        catalog = work.projects.list(None, -1, 0)[0] if not captured else []
        names = {project.id: SpeakersRepository(work.connection).names(project.id) for project in catalog}
    # Decoder work occurs before taking the writer lock. The installation lease
    # excludes other server processes; the snapshot is checked before commit.
    prepared = []
    for project in catalog:
        directory = within(projects, project.folder)
        found = inventory(directory)
        prepared.append((project, found, plans(directory, names[project.id], found)))
    if not captured:
        with work_factory(write=True) as work:
            repo = AvatarImports(work.connection)
            for project, found, rows in prepared:
                if work.projects.get(project.id) != project or SpeakersRepository(work.connection).names(project.id) != names[project.id]:
                    raise RuntimeError('Project speakers changed during avatar capture')
                if inventory(within(projects, project.folder)) != found:
                    raise RuntimeError('Avatar sources changed during capture')
                for source, evidence, state, issue, name, digest in rows:
                    repo.capture(project.id, source, evidence, state, issue, name, digest)
            work.connection.execute('UPDATE avatar_adoption SET captured=1 WHERE version=1')
            work.commit()
    with work_factory() as work:
        pending = [row[0] for row in work.connection.execute("SELECT id FROM avatar_imports WHERE state='pending' ORDER BY id")]
    for identity in pending:
        finish(work_factory, projects, identity)
