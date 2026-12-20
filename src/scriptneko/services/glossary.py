"""One locale-scoped glossary aggregate, shared by editors and configuration."""

from copy import deepcopy
from hashlib import sha256
import json
import re
from uuid import NAMESPACE_URL, uuid5

from scriptneko.languages import LanguagePair, locale
from .edits import EditError, EditService
from .file_catalog import FileCatalog
from .projects import ProjectError


def digest(value):
    return sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def validate_terms(terms):
    if not isinstance(terms, list) or len(terms) > 10000:
        raise ProjectError("invalid", "Glossary must contain at most 10000 terms")
    ids, names = set(), set()
    size = 0
    for row in terms:
        if not isinstance(row, dict) or set(row) != {
            "id",
            "term",
            "translation",
            "notes",
        }:
            raise ProjectError("invalid", "Expected id, term, translation and notes")
        for key, value in row.items():
            if not isinstance(value, str) or len(value) > (
                64 if key == "id" else 100000
            ):
                raise ProjectError("invalid", "Invalid glossary text")
            try:
                size += len(value.encode("utf-8"))
            except UnicodeError as error:
                raise ProjectError(
                    "invalid", "Glossary text must be Unicode"
                ) from error
        if not row["id"] or not all(
            c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
            for c in row["id"]
        ):
            raise ProjectError("invalid", "Invalid glossary ID")
        if not row["term"].strip() or row["id"] in ids or row["term"] in names:
            raise ProjectError(
                "invalid", "Glossary IDs and nonempty terms must be unique"
            )
        ids.add(row["id"])
        names.add(row["term"])
    if size > 4 * 1024 * 1024:
        raise ProjectError("too_large", "Glossary exceeds 4 MiB")


def validate_state(value):
    if not isinstance(value, dict) or set(value) != {'terms', 'conflicts'}:
        raise ProjectError('invalid', 'Invalid glossary state')
    validate_terms(value['terms'])
    conflicts = value['conflicts']
    if not isinstance(conflicts, list) or any(
        not isinstance(row, dict) or set(row) != {'term', 'previous', 'selected'}
        or any(not isinstance(text, str) for text in row.values()) for row in conflicts
    ):
        raise ProjectError('invalid', 'Invalid glossary conflicts')


def bundle(project):
    saved = project.metadata.get('_glossaries')
    if (not isinstance(saved, dict) or set(saved) != {'version', 'pairs'}
            or type(saved['version']) is not int or saved['version'] != 2
            or not isinstance(saved['pairs'], dict)):
        raise ProjectError('unavailable', 'Project glossary requires migration review')
    try:
        for key in saved['pairs']:
            source, target = key.split(':')
            if key != LanguagePair(locale(source), locale(target)).key:
                raise ValueError('Noncanonical glossary language pair')
    except (ValueError, AttributeError) as error:
        raise ProjectError('unavailable', 'Invalid glossary language pair') from error
    return saved


class Glossary:
    def __init__(self, work):
        self.work = work

    @staticmethod
    def identity(project, pair, term):
        return uuid5(
            NAMESPACE_URL, json.dumps([project.id, pair.source, pair.target, term])
        ).hex

    def state(self, work, project, pair=None):
        pair = pair or LanguagePair.from_metadata(project.metadata)
        saved = bundle(project)
        if pair.key in saved['pairs']:
            value = saved['pairs'][pair.key]
            try:
                validate_state(value)
            except (KeyError, TypeError, ProjectError) as error:
                raise ProjectError("unavailable", "Invalid stored glossary") from error
            return deepcopy(value)
        return dict(terms=[], conflicts=[])

    def response(self, project, pair, state):
        value = dict(
            project_id=project.id,
            source_locale=pair.source,
            target_locale=pair.target,
            terms=state["terms"],
        )
        return dict(
            success=True, **value, revision=digest(value), conflicts=state["conflicts"]
        )

    def store(self, work, project, pair, state, terms):
        validate_terms(terms)
        bundle = deepcopy(
            project.metadata["_glossaries"]
        )
        bundle["pairs"][pair.key] = state | {"terms": deepcopy(terms)}
        return work.projects.patch(project.id, {"_glossaries": bundle})

    def configure(self, work, project, pair, projected, *, state=None):
        state = state if state is not None else self.state(work, project, pair)
        before = {row["term"]: row for row in state["terms"]}
        terms = [
            dict(
                id=before[row["term"]]["id"]
                if row["term"] in before
                else self.identity(project, pair, row["term"]),
                term=row["term"],
                translation=row["trans"],
                notes=before.get(row["term"], {}).get("notes", ""),
            )
            for row in projected
        ]
        return self.store(work, project, pair, state, terms)

    def read(self, actor, project_id, *, surface="editor"):
        if surface not in {"editor", "review"}:
            raise EditError("invalid", "Unknown glossary surface")
        with self.work() as work:
            work.glossary.surface = surface
            FileCatalog.authorize(work.glossary, actor, project_id)
            project = work.projects.get(project_id)
            pair = LanguagePair.from_metadata(project.metadata)
            return self.response(project, pair, self.state(work, project, pair))

    def replace(self, actor, project_id, body, *, surface="editor"):
        if surface not in {"editor", "review"}:
            raise EditError("invalid", "Unknown glossary surface")
        if (
            not isinstance(body, dict)
            or set(body) != {"revision", "terms"}
            or not isinstance(body["revision"], str)
            or len(body["revision"]) != 64
            or any(c not in "0123456789abcdef" for c in body["revision"])
        ):
            raise EditError("invalid", "Glossary revision and terms required")
        validate_terms(body["terms"])
        with self.work(write=True) as work:
            # Reading the glossary supports editing a dialogue. Replacing the
            # project glossary is a separate capability, never granted by a link.
            work.glossary.surface = "glossary-write" if surface == "editor" else surface
            FileCatalog.authorize(work.glossary, actor, project_id)
            project = work.projects.get(project_id)
            pair = LanguagePair.from_metadata(project.metadata)
            state = self.state(work, project, pair)
            before = self.response(project, pair, state)
            if body["revision"] != before["revision"]:
                if body["terms"] == before["terms"]:
                    return before
                raise EditError(
                    "conflict", "Glossary changed; reload before saving", current=before
                )
            self.store(work, project, pair, state, body["terms"])
            work.commit()
            return self.response(project, pair, state | {"terms": body["terms"]})

    def mutate_term(self, actor, project_id, action, body):
        """One term command with current authority, revision and durable retry.

        This is shared application behavior, not an MCP-specific storage path.
        It preserves other terms and migration conflicts in the aggregate.
        """
        EditService.validate_actor(actor)
        fields = {
            'create': {'term', 'translation', 'notes'},
            'update': {'term_id', 'changes'},
            'delete': {'term_id'},
        }
        if (action not in fields or type(body) is not dict
                or set(body) != fields[action] | {'expected_revision', 'operation_id'}):
            raise EditError('invalid', 'Unsupported glossary term command')
        operation = body['operation_id']
        revision = body['expected_revision']
        if (type(operation) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', operation)
                or type(revision) is not str or not re.fullmatch(r'[0-9a-f]{64}', revision)):
            raise EditError('invalid', 'Glossary revision and operation_id required')
        if action != 'create' and (type(body['term_id']) is not str
                or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', body['term_id'])):
            raise EditError('invalid', 'Valid glossary term identity required')
        if action == 'create':
            validate_terms([dict(id='validation', **{key: body[key] for key in fields['create']})])
        elif action == 'update':
            changes = body['changes']
            if (type(changes) is not dict or not changes or set(changes) - fields['create']):
                raise EditError('invalid', 'Unsupported glossary term fields')
            validate_terms([dict(id='validation', term='validation', translation='', notes='') | changes])
        fingerprint = digest(dict(project_id=project_id, action=action, command=body))
        with self.work(write=True) as work:
            work.glossary.surface = 'glossary-write'
            FileCatalog.authorize(work.glossary, actor, project_id)
            if actor.user_id is None:
                raise EditError('sign_in_required', 'Sign in required')
            receipt = work.glossary.receipt(actor.key, operation)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'operation_id already belongs to another glossary command')
                return receipt['result']
            project = work.projects.get(project_id)
            pair = LanguagePair.from_metadata(project.metadata)
            state = self.state(work, project, pair)
            before = self.response(project, pair, state)
            if revision != before['revision']:
                raise EditError('conflict', 'Glossary changed; reload before saving')
            terms = state['terms']
            if action == 'create':
                term_id = self.identity(project, pair, body['term'])
                terms.append(dict(id=term_id, **{key: body[key] for key in fields['create']}))
            else:
                term_id = body['term_id']
                position = next((index for index, term in enumerate(terms) if term['id'] == term_id), None)
                if position is None:
                    raise EditError('not_found', 'Glossary term not found')
                if action == 'delete':
                    terms.pop(position)
                else:
                    terms[position] = terms[position] | body['changes']
            self.store(work, project, pair, state, terms)
            after = self.response(project, pair, state | dict(terms=terms))
            result = dict(success=True, project_id=project_id, operation_id=operation,
                          revision=after['revision'], term_id=term_id)
            work.glossary.record(actor.key, operation, fingerprint, result)
            work.commit()
            return result
