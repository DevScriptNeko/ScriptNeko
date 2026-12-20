"""One-time adoption of historical speaker files into canonical SQLite images.

Old files remain migration evidence, never a live portrait read/write surface.
The installation lease owns this operation; every project commits its context,
validated images and report together. Repeat runs consult only the DB marker.
"""
from hashlib import sha256
import json

from scriptneko.adapters.image_validation import validate_upload
from scriptneko.adapters.speaker_avatars import SpeakerImages
from scriptneko.services.characters import source_character_id, validate_characters
from scriptneko.services.project_configuration import configuration
from scriptneko.services.edits import EditError
from scriptneko.services.projects import ProjectError


def migrate_character_portraits(work_factory, projects_root, *, project_id=None):
    """Bootstrap/import bridge after old-avatar adoption; no production fallback."""
    images = SpeakerImages(projects_root)
    with work_factory() as work:
        projects = [work.projects.get(project_id)] if project_id else work.projects.list(None, -1, 0)[0]
        pending = []
        for project in projects:
            if project and not work.connection.execute('SELECT 1 FROM character_portrait_adoptions WHERE project_id=?', (project.id,)).fetchone():
                try:
                    configuration(project)
                except ProjectError:
                    # Context adoption deliberately isolates invalid projects.
                    # An operator's later explicit retry can make this eligible.
                    continue
                pending.append((project, work.speakers.names(project.id)))
    for original, names in pending:
        captured, issues = {}, []
        for name in names:
            try:
                if images.exists(original.folder, name):
                    data, _ = images.read(original.folder, name)
                    captured[name] = dict(data=data, mime=validate_upload(data), digest=sha256(data).hexdigest())
            except EditError as error:
                issues.append(dict(speaker_sha256=sha256(name.encode()).hexdigest(), reason=error.code))
        with work_factory(write=True) as work:
            if work.connection.execute('SELECT 1 FROM character_portrait_adoptions WHERE project_id=?', (original.id,)).fetchone():
                continue
            project = work.projects.get(original.id)
            if project is None or project.folder != original.folder or project.metadata != original.metadata:
                raise RuntimeError('Project changed during character portrait adoption')
            context = configuration(project)
            rows = context['characters']
            adopted, kept = [], []
            for name, asset in captured.items():
                mapped = [row for row in rows if name in row['speakers']]
                if mapped:
                    char = mapped[0]
                else:
                    candidates = [row for row in rows if row['name'] == name]
                    if len(candidates) == 1:
                        char = candidates[0]
                        char['speakers'].append(name)
                    else:
                        char = dict(id=source_character_id(project.id, 'historical-speaker', name), name=name,
                                    gender='N', desc='', aliases=[], speakers=[name], external_refs=[])
                        rows.append(char)
                        if candidates:
                            issues.append(dict(speaker_sha256=sha256(name.encode()).hexdigest(), reason='ambiguous_character_name',
                                               preserved_character_ids=[candidate['id'] for candidate in candidates]))
                before = work.portraits.get(project.id, char['id'])
                if before:
                    # Even a deleted portrait is an explicit canonical decision.
                    kept.append(char['id'])
                    continue
                work.portraits.set(project.id, char['id'], 1, asset['data'], asset['mime'], asset['digest'])
                adopted.append(dict(character_id=char['id'], sha256=asset['digest']))
            validate_characters(rows)
            work.projects.patch(project.id, {'_configuration': dict(version=3, **context)})
            evidence = dict(adopted=adopted, kept=kept, issues=issues)
            work.connection.execute('INSERT INTO character_portrait_adoptions(project_id,evidence) VALUES (?,?)',
                                    (project.id, json.dumps(evidence)))
            if issues:
                work.connection.execute('INSERT INTO character_migration_reports(project_id,kind,evidence) VALUES (?,?,?)',
                                        (project.id, 'portrait_adoption', json.dumps(issues)))
            work.commit()


def capture_project_character_portraits(work, project, content):
    """Explicit ZIP-context import inside its existing unpublished-project UOW.

    Archive capture is bounded and local; it does not call plugins or create a
    nested transaction. Known character names are available even before script
    documents are published. Unknown/ambiguous files remain migration evidence.
    """
    from scriptneko.bootstrap.avatar_migration import inventory, plans, valid_image
    from scriptneko.adapters.speaker_avatars import destination
    from scriptneko.paths import within
    from scriptneko.adapters.persistence.speakers import SpeakersRepository
    from scriptneko.adapters.persistence.project_enrichment import PortraitRepository

    speakers = SpeakersRepository(work.connection)
    portraits = PortraitRepository(work.connection)
    context = configuration(project)
    rows = context['characters']
    names = list(dict.fromkeys([*speakers.names(project.id),
                               *(name for row in rows for name in row['speakers']),
                               *(row['name'] for row in rows)]))
    found = inventory(content)
    planned = plans(content, names, found)
    captured, issues = {}, []
    root = within(content, 'postacie')
    for name in names:
        canonical = destination(root, name)
        if canonical.exists():
            try:
                data = valid_image(canonical)
                captured[name] = dict(data=data, mime=validate_upload(data), digest=sha256(data).hexdigest())
            except (OSError, ValueError) as error:
                issues.append(dict(speaker_sha256=sha256(name.encode()).hexdigest(), reason=getattr(error, 'code', 'invalid_image')))
    for source, evidence, state, issue, name, expected_digest in planned:
        # plans() validates and uniquely binds sanitized legacy filenames.
        if state not in {'pending', 'kept'}:
            issues.append(dict(source=source, reason=issue or 'unassigned_image'))
            continue
        if name is None or name in captured:
            continue
        data = valid_image(within(root, source))
        if expected_digest and sha256(data).hexdigest() != expected_digest:
            raise RuntimeError('Archive portrait changed during capture')
        captured[name] = dict(data=data, mime=validate_upload(data), digest=sha256(data).hexdigest())
    adopted = []
    for name, asset in captured.items():
        mapped = next((row for row in rows if name in row['speakers']), None)
        candidates = [row for row in rows if row['name'] == name]
        if mapped is None and len(candidates) == 1:
            mapped = candidates[0]
            mapped['speakers'].append(name)
        if mapped is None:
            issues.append(dict(speaker_sha256=sha256(name.encode()).hexdigest(), reason='ambiguous_character_name'))
            continue
        if portraits.get(project.id, mapped['id']):
            continue
        portraits.set(project.id, mapped['id'], 1, asset['data'], asset['mime'], asset['digest'])
        adopted.append(dict(character_id=mapped['id'], sha256=asset['digest']))
    validate_characters(rows)
    updated = work.projects.patch(project.id, {'_configuration': dict(version=3, **context)})
    evidence = dict(adopted=adopted, issues=issues, source='explicit_project_archive')
    work.connection.execute('INSERT INTO character_migration_reports(project_id,kind,evidence) VALUES (?,?,?)',
                            (project.id, 'archive_portrait_capture', json.dumps(evidence)))
    return updated


def adopt_resolved_portrait(work_factory, projects_root, project_id, name, *, import_id):
    """Explicit offline operator assignment after the once-only migration.

    Canonical portraits and tombstones are always retained. This command adopts
    a uniquely chosen historical image for an owner with no canonical decision;
    replacing a published portrait belongs to the ordinary CAS portrait API.
    """
    with work_factory() as work:
        project = work.projects.get(project_id)
        if not project or name not in work.speakers.names(project_id):
            raise ValueError('Choose an active project speaker')
        context = configuration(project)
    data, _ = SpeakerImages(projects_root).read(project.folder, name)
    mime, checksum = validate_upload(data), sha256(data).hexdigest()
    with work_factory(write=True) as work:
        current = work.projects.get(project_id)
        if current != project or name not in work.speakers.names(project_id):
            raise ValueError('Project changed during explicit portrait adoption')
        rows = context['characters']
        mapped = next((row for row in rows if name in row['speakers']), None)
        if mapped is None:
            candidates = [row for row in rows if row['name'] == name]
            if len(candidates) == 1:
                mapped = candidates[0]
                mapped['speakers'].append(name)
            else:
                mapped = dict(id=source_character_id(project_id, 'historical-speaker', name), name=name,
                              gender='N', desc='', aliases=[], speakers=[name], external_refs=[])
                rows.append(mapped)
        existing = work.portraits.get(project_id, mapped['id'])
        created = existing is None
        if created:
            validate_characters(rows)
            work.projects.patch(project_id, {'_configuration': dict(version=3, **context)})
            work.portraits.set(project_id, mapped['id'], 1, data, mime, checksum)
        evidence = dict(import_id=import_id, character_id=mapped['id'], sha256=checksum,
                        action='adopt' if created else 'keep_canonical')
        prior = work.connection.execute('''SELECT 1 FROM character_migration_reports
            WHERE project_id=? AND kind='explicit_portrait_assignment' AND evidence=?''',
            (project_id, json.dumps(evidence))).fetchone()
        if not prior:
            work.connection.execute('INSERT INTO character_migration_reports(project_id,kind,evidence) VALUES (?,?,?)',
                                    (project_id, 'explicit_portrait_assignment', json.dumps(evidence)))
        work.commit()
        return evidence
