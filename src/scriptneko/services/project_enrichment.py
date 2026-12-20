"""Reviewed, actor-bound imports into one canonical project transaction.

Providers prepare source-neutral proposals. The host owns identities, conflict
rules, staged bytes and receipts; no plugin callbacks or network execute here.
"""
from copy import deepcopy
from hashlib import sha256
import json
import re
from time import time
from urllib.parse import urlsplit
from uuid import uuid4

from scriptneko.languages import LanguagePair
from scriptneko.domain.module_access import require_module
from .characters import source_character_id, validate_characters, text
from .character_portraits import portrait_descriptor
from .edits import EditError
from .glossary import Glossary, validate_terms
from .project_configuration import (ProjectConfiguration, configuration, configuration_value,
                                    revision as configuration_revision)
from .project_covers import snapshot as cover_snapshot
from .project_info import ProjectInfo
from .projects import ProjectError
from .speakers import speaker_id

MAX_IMAGE = 5 * 1024 * 1024
MAX_ASSETS = 32 * 1024 * 1024
PREVIEW_SECONDS = 24 * 60 * 60


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def url(value):
    text(value, 2048)
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
    except ValueError as error:
        raise EditError('invalid', 'Invalid source URL') from error
    if parts.scheme != 'https' or not hostname or parts.username or parts.password:
        raise EditError('invalid', 'Source links must be absolute HTTPS URLs')
    return value


class ProjectEnrichment:
    def __init__(self, work, validate_image, thumbnails):
        self.work, self.validate_image, self.thumbnails = work, validate_image, thumbnails
        self.glossary = Glossary(work)

    def _revision(self, work, project):
        # Bind all core context plus monotonic image versions. Unrelated metadata
        # changes fail safely; a provider must prepare a fresh reviewed proposal.
        return digest(dict(project_id=project.id, metadata=project.metadata,
                           context_version=work.projects.context_version(project.id),
                           cover=work.covers.get(project.id), portraits=work.portraits.list(project.id)))

    def _read(self, work, actor, project_id, *, write=False):
        project = ProjectInfo.authorize(work, actor, project_id, write=write, module='characters')
        require_module(work.connection, actor.user_id, project_id, 'glossary', metadata=project.metadata)
        context = configuration(project)
        rows = context['characters']
        mappings = {speaker: row for row in rows for speaker in row['speakers']}
        portraits = {row['character_id']: row for row in work.portraits.list(project_id)}
        speakers = []
        for name in work.speakers.names(project_id):
            character = mappings.get(name)
            portrait = portrait_descriptor(project_id, character['id'], portraits.get(character['id'])) if character else None
            speakers.append(dict(id=speaker_id(name), speaker=name, character_id=character['id'] if character else None,
                                 has_avatar=portrait is not None, portrait=portrait))
        pair = LanguagePair.from_metadata(project.metadata)
        glossary_state = self.glossary.state(work, project, pair)
        glossary = self.glossary.response(project, pair, glossary_state)
        configured = configuration_value(work, project, self.glossary, pair, glossary_state)
        if work.projects.user(actor.user_id)['role'] != 'admin':
            configured, _ = ProjectConfiguration.scoped_value(work, project, actor.user_id, configured)
        return dict(success=True, project_id=project_id, revision=self._revision(work, project),
                    configuration_revision=configuration_revision(configured),
                    characters=rows, story_context=context['story_context'], speakers=speakers,
                    glossary=glossary, cover=cover_snapshot(project_id, work.covers.get(project_id)),
                    provenance=work.enrichment.provenance(project_id))

    def read(self, actor, project_id):
        try:
            with self.work() as work:
                return self._read(work, actor, project_id)
        except ProjectError as error:
            raise EditError(error.code, str(error)) from error

    @staticmethod
    def _proposal(proposal):
        if (not isinstance(proposal, dict) or set(proposal) - {'source', 'characters', 'story_context', 'glossary', 'cover', 'portraits', 'replace'}
                or not {'source', 'characters'} <= set(proposal)):
            raise EditError('invalid', 'Expected a source and selected canonical character proposals')
        source = proposal['source']
        if not isinstance(source, dict) or set(source) != {'namespace', 'id', 'url', 'label', 'license', 'snapshot_sha256'}:
            raise EditError('invalid', 'Source identity, URL, label, license and snapshot hash required')
        if not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', text(source['namespace'], 64)) or not text(source['id'], 256).strip():
            raise EditError('invalid', 'Invalid source identity')
        url(source['url'])
        text(source['label'], 512)
        text(source['license'], 4096)
        if not isinstance(source['snapshot_sha256'], str) or not re.fullmatch(r'[a-f0-9]{64}', source['snapshot_sha256']):
            raise EditError('invalid', 'Source snapshot SHA-256 required')
        rows = proposal['characters']
        if not isinstance(rows, list) or len(rows) > 500:
            raise EditError('too_large', 'Import up to 500 selected characters')
        ids = set()
        for row in rows:
            if (not isinstance(row, dict) or set(row) - {'source_id', 'target_id', 'name', 'gender', 'desc', 'aliases', 'speakers', 'selected_fields'}
                    or not {'source_id', 'target_id', 'name', 'gender', 'desc', 'aliases', 'speakers'} <= set(row)):
                raise EditError('invalid', 'Invalid character proposal fields')
            fields = row.get('selected_fields', ['name', 'gender', 'desc', 'aliases', 'speakers'])
            if (not isinstance(fields, list) or len(fields) > 5
                    or any(not isinstance(field, str) or field not in {'name', 'gender', 'desc', 'aliases', 'speakers'} for field in fields)
                    or len(set(fields)) != len(fields)):
                raise EditError('invalid', 'Unsupported selected character fields')
            external = text(row['source_id'], 256)
            if not external.strip() or external in ids:
                raise EditError('invalid', 'Unique source character IDs required')
            ids.add(external)
            target = row['target_id']
            if target is not None and (not isinstance(target, str) or not re.fullmatch(r'[a-f0-9]{32}', target)):
                raise EditError('invalid', 'Invalid target character ID')
            validate_characters([dict(id='0' * 32, name=row['name'], gender=row['gender'], desc=row['desc'],
                                      aliases=row['aliases'], speakers=row['speakers'], external_refs=[])])
            if not row['name'].strip():
                raise EditError('invalid', 'Imported characters need a name')
        replace = proposal.get('replace', [])
        allowed = {'cover', 'story_context'} | {f'character:{row["source_id"]}:{field}' for row in rows
                                                for field in ('name', 'gender', 'desc', 'aliases', 'speakers', 'portrait')}
        terms = proposal.get('glossary', [])
        if not isinstance(terms, list) or len(terms) > 10000:
            raise EditError('too_large', 'Too many glossary proposals')
        for row in terms:
            if not isinstance(row, dict) or set(row) != {'term', 'translation', 'notes'}:
                raise EditError('invalid', 'Glossary proposals need term, translation and notes')
            for value in row.values():
                text(value)
            if not row['term'].strip():
                raise EditError('invalid', 'Glossary term cannot be empty')
            allowed.add('glossary:' + row['term'])
        if len({row['term'] for row in terms}) != len(terms):
            raise EditError('invalid', 'Duplicate glossary term proposal')
        if not isinstance(replace, list) or any(not isinstance(key, str) or key not in allowed for key in replace) or len(set(replace)) != len(replace):
            raise EditError('invalid', 'Unsupported explicit replacement selection')
        if 'story_context' in proposal:
            text(proposal['story_context'])
        # Binary assets are budgeted separately; textual proposal must also fit.
        textual = {key: value for key, value in proposal.items() if key not in {'cover', 'portraits'}}
        if len(json.dumps(textual, ensure_ascii=False).encode()) > 4 * 1024 * 1024:
            raise EditError('too_large', 'Import text exceeds 4 MiB')

    def _assets(self, proposal):
        assets = {}
        if 'cover' in proposal:
            assets['cover'] = proposal['cover']
        portraits = proposal.get('portraits', [])
        if not isinstance(portraits, list) or len(portraits) > 500:
            raise EditError('too_large', 'Too many selected portraits')
        source_ids = {row['source_id'] for row in proposal['characters']}
        for row in portraits:
            if (not isinstance(row, dict) or set(row) != {'source_id', 'data', 'source_url'}
                    or not isinstance(row['source_id'], str) or row['source_id'] not in source_ids):
                raise EditError('invalid', 'Portrait must belong to a selected character')
            key = 'source:' + row['source_id']
            if key in assets:
                raise EditError('invalid', 'Duplicate portrait proposal')
            assets[key] = dict(data=row['data'], source_url=row['source_url'])
        total, result = 0, {}
        for key, row in assets.items():
            if not isinstance(row, dict) or set(row) != {'data', 'source_url'}:
                raise EditError('invalid', 'An image needs bytes and a source URL')
            data = row['data']
            if not isinstance(data, bytes) or not data or len(data) > MAX_IMAGE:
                raise EditError('too_large', 'Each image must contain 1 byte to 5 MiB')
            total += len(data)
            if total > MAX_ASSETS:
                raise EditError('too_large', 'Import images exceed 32 MiB')
            source_url = url(row['source_url'])
            mime = self.validate_image(data)
            self.thumbnails(data, 'cover' if key == 'cover' else 'portrait', validated=True)
            result[key] = dict(data=data, mime=mime, digest=sha256(data).hexdigest(), source_url=source_url)
        return result

    def preview(self, actor, project_id, plugin_id, proposal):
        try:
            return self._preview(actor, project_id, plugin_id, proposal)
        except ProjectError as error:
            raise EditError(error.code, str(error)) from error

    def _preview(self, actor, project_id, plugin_id, proposal):
        if not isinstance(plugin_id, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', plugin_id):
            raise EditError('invalid', 'Plugin identity required')
        with self.work() as work:
            self._read(work, actor, project_id, write=True)
        self._proposal(proposal)
        assets = self._assets(proposal)  # Decode before taking a write lock.
        with self.work(write=True) as work:
            before = self._read(work, actor, project_id, write=True)
            source = deepcopy(proposal['source'])
            prior = next((row for row in before['provenance'] if row['namespace'] == source['namespace'] and row['source_id'] == source['id']), None)
            baseline = deepcopy(prior['baseline']) if prior else {}
            changes, conflicts = [], []
            selected = set(proposal.get('replace', []))

            def choose(key, current, incoming, empty=False, force_key=None):
                if current == incoming:
                    baseline[key] = deepcopy(incoming)
                    return current
                force = (force_key or key) in selected
                previous = baseline.get(key)
                if force or (key in baseline and current == previous) or (key not in baseline and empty):
                    changes.append(dict(field=key, before=deepcopy(current), after=deepcopy(incoming)))
                    baseline[key] = deepcopy(incoming)
                    return deepcopy(incoming)
                conflicts.append(dict(field=key, reason='local_change' if key in baseline else 'existing_value',
                                      current=deepcopy(current), incoming=deepcopy(incoming)))
                return current

            def list_state(source_values, owned_values, approved_values):
                return dict(source_values=deepcopy(source_values), owned_values=deepcopy(owned_values),
                            approved_values=deepcopy(approved_values))

            def owned_by_other_sources(key):
                owned = set()
                for imported in before['provenance']:
                    if imported['namespace'] == source['namespace'] and imported['source_id'] == source['id']:
                        continue
                    state = imported['baseline'].get(key)
                    if isinstance(state, dict) and isinstance(state.get('owned_values'), list):
                        owned.update(state['owned_values'])
                return owned

            def choose_list(key, current, incoming, force_key):
                """Keep local list values distinct from this source's contribution.

                Approved values are the three-way local-edit guard; owned values
                alone may be removed by a later source update. Equal preexisting
                local values never silently become source-owned. Full replacement
                is an explicit reviewed command, including clearing the list.
                """
                previous = baseline.get(key)
                force = force_key in selected
                if previous is not None and (
                    not isinstance(previous, dict)
                    or set(previous) != {'source_values', 'owned_values', 'approved_values'}
                    or any(not isinstance(values, list) or any(not isinstance(value, str) for value in values)
                           for values in previous.values())
                    or any(len(set(values)) != len(values) for values in previous.values())
                    or not set(previous['owned_values']) <= set(previous['source_values']) & set(previous['approved_values'])
                ):
                    raise EditError('unavailable', 'Character list import provenance requires review')
                if force:
                    approved = deepcopy(incoming)
                    owned = deepcopy(incoming)
                elif previous is not None and current != previous['approved_values']:
                    conflicts.append(dict(field=key, reason='local_change', current=deepcopy(current),
                                          incoming=deepcopy(incoming)))
                    return current
                else:
                    protected = owned_by_other_sources(key)
                    retained = (current if previous is None else
                                [value for value in current if value not in previous['owned_values'] or value in protected])
                    approved = list(dict.fromkeys([*retained, *incoming]))
                    owned = [value for value in incoming if value not in retained or value in protected]
                if approved != current:
                    changes.append(dict(field=key, before=deepcopy(current), after=deepcopy(approved)))
                baseline[key] = list_state(incoming, owned, approved)
                return approved

            characters = deepcopy(before['characters'])
            existing = {row['id']: row for row in characters}
            refs = {(ref['namespace'], ref['id']): row['id'] for row in characters for ref in row['external_refs']}
            destinations = {}
            speaker_names = set(work.speakers.names(project_id))
            for row in proposal['characters']:
                selected_fields = set(row.get('selected_fields', ['name', 'gender', 'desc', 'aliases', 'speakers']))
                if set(row['speakers']) - speaker_names:
                    raise EditError('invalid', 'Import speaker mappings must refer to actual project speakers')
                ref = (source['namespace'], row['source_id'])
                referenced = refs.get(ref)
                target = row['target_id'] or referenced
                if referenced and target != referenced:
                    raise EditError('conflict', 'External character identity already belongs to another local character')
                if target and target not in existing:
                    raise EditError('not_found', 'Selected target character no longer exists')
                if target and target in destinations.values():
                    raise EditError('invalid', 'Each source character needs a distinct local target')
                if not target:
                    target = source_character_id(project_id, *ref)
                    if target in existing:
                        raise EditError('conflict', 'Character identity collision')
                    current = dict(id=target, name=row['name'], gender=row['gender'] if 'gender' in selected_fields else 'N',
                                   desc=row['desc'] if 'desc' in selected_fields else '',
                                   aliases=deepcopy(row['aliases']) if 'aliases' in selected_fields else [],
                                   speakers=deepcopy(row['speakers']) if 'speakers' in selected_fields else [],
                                   external_refs=[dict(namespace=ref[0], id=ref[1])])
                    characters.append(current)
                    existing[target] = current
                    changes.append(dict(field='character:' + target, before=None, after=deepcopy(current)))
                    for field in selected_fields | {'name'}:
                        baseline[f'character:{target}:{field}'] = (
                            list_state(current[field], current[field], current[field])
                            if field in {'aliases', 'speakers'} else deepcopy(current[field]))
                else:
                    current = existing[target]
                    for field in ('name', 'gender', 'desc', 'aliases', 'speakers'):
                        if field not in selected_fields:
                            continue
                        incoming = row[field]
                        key = f'character:{target}:{field}'
                        if field in ('aliases', 'speakers'):
                            current[field] = choose_list(key, current[field], incoming, f'character:{row["source_id"]}:{field}')
                        else:
                            current[field] = choose(key, current[field], incoming,
                                                    not current[field] or (field == 'gender' and current[field] == 'N'),
                                                    f'character:{row["source_id"]}:{field}')
                    reference = dict(namespace=ref[0], id=ref[1])
                    if reference not in current['external_refs']:
                        current['external_refs'].append(reference)
                        changes.append(dict(field=f'character:{target}:external_refs', before=None, after=reference))
                refs[ref] = target
                destinations[row['source_id']] = target
            validate_characters(characters)
            story = before['story_context']
            if 'story_context' in proposal:
                story = choose('story_context', story, proposal['story_context'], not story)
            terms = deepcopy(before['glossary']['terms'])
            term_map = {row['term']: row for row in terms}
            project = work.projects.get(project_id)
            pair = LanguagePair.from_metadata(project.metadata)
            for row in proposal.get('glossary', []):
                key = 'glossary:' + row['term']
                current = term_map.get(row['term'])
                proposed = dict(id=current['id'] if current else self.glossary.identity(project, pair, row['term']), **row)
                if current is None:
                    terms.append(proposed)
                    term_map[row['term']] = proposed
                    changes.append(dict(field=key, before=None, after=deepcopy(proposed)))
                    for field in ('translation', 'notes'):
                        baseline[key + ':' + field] = proposed[field]
                else:
                    for field in ('translation', 'notes'):
                        current[field] = choose(key + ':' + field, current[field], proposed[field], not current[field], key)
            validate_terms(terms)
            approved_assets = {}
            for asset_key, asset in assets.items():
                if asset_key == 'cover':
                    current = work.covers.get(project_id)
                    key, force_key = 'cover', 'cover'
                    target_key = 'cover'
                else:
                    source_id = asset_key[len('source:'):]
                    target = destinations[source_id]
                    current = work.portraits.get(project_id, target)
                    key, force_key = 'portrait:' + target, 'character:' + source_id + ':portrait'
                    target_key = key
                current_digest = current['digest'] if current else None
                approved = choose(key, current_digest, asset['digest'], not current_digest, force_key)
                if approved == asset['digest'] and approved != current_digest:
                    approved_assets[target_key] = asset
                if approved == asset['digest']:
                    baseline['asset_source:' + target_key] = dict(url=asset['source_url'], sha256=asset['digest'])
            preview_id = uuid4().hex
            expiry = time() + PREVIEW_SECONDS
            result = dict(success=True, preview_id=preview_id, project_id=project_id, expires_at=expiry,
                          changes=changes, conflicts=conflicts, characters=characters, source=source)
            plan = dict(characters=characters, story_context=story, terms=terms, baseline=baseline, source=source,
                        changes=changes, source_snapshot=source['snapshot_sha256'])
            work.enrichment.stage(preview_id, actor.user_id, project_id, plugin_id, before['revision'], plan, result, expiry, approved_assets)
            work.commit()
            return result

    def apply(self, actor, project_id, plugin_id, preview_id, operation_id):
        if (not isinstance(preview_id, str) or not re.fullmatch(r'[a-f0-9]{32}', preview_id)
                or not isinstance(operation_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', operation_id)):
            raise EditError('invalid', 'Preview ID and stable operation_id required')
        fingerprint = digest([project_id, plugin_id, preview_id])
        try:
            with self.work(write=True) as work:
                self._read(work, actor, project_id, write=True)
                receipt = work.enrichment.operation(actor.user_id, operation_id)
                if receipt:
                    if receipt['fingerprint'] != fingerprint:
                        raise EditError('operation_conflict', 'Operation belongs to a different project import')
                    return json.loads(receipt['result'])
                preview = work.enrichment.preview(preview_id)
                if (not preview or preview['actor_id'] != actor.user_id or preview['project_id'] != project_id
                        or preview['plugin_id'] != plugin_id):
                    raise EditError('not_found', 'Import preview not found')
                if preview['expires_at'] < time():
                    raise EditError('conflict', 'Import preview expired; prepare it again')
                project = work.projects.get(project_id)
                if self._revision(work, project) != preview['base_revision']:
                    raise EditError('conflict', 'Project changed; prepare and review a fresh import')
                plan = json.loads(preview['plan'])
                context = configuration(project)
                context.update(version=3, characters=plan['characters'], story_context=plan['story_context'])
                project = work.projects.patch(project_id, {'_configuration': context})
                pair = LanguagePair.from_metadata(project.metadata)
                self.glossary.store(work, project, pair, self.glossary.state(work, project, pair), plan['terms'])
                for key, asset in work.enrichment.assets(preview_id).items():
                    if key == 'cover':
                        before = work.covers.get(project_id)
                        work.covers.set(project_id, (before['version'] if before else 0) + 1,
                                        asset['content'], asset['mime'], asset['digest'])
                    else:
                        cid = key[len('portrait:'):]
                        before = work.portraits.get(project_id, cid)
                        work.portraits.set(project_id, cid, (before['version'] if before else 0) + 1,
                                           asset['content'], asset['mime'], asset['digest'])
                work.enrichment.save_provenance(project_id, plan['source'], plan['baseline'])
                result = self._read(work, actor, project_id) | dict(operation_id=operation_id, preview_id=preview_id,
                                                                 changes=plan['changes'])
                work.enrichment.finish(actor.user_id, operation_id, project_id, fingerprint, result)
                # Successful receipts remain independent of cleaned staging.
                work.connection.execute('DELETE FROM project_enrichment_previews WHERE id=?', (preview_id,))
                work.commit()
                return result
        except ProjectError as error:
            raise EditError(error.code, str(error)) from error
