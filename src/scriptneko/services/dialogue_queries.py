"""Authorized, bounded dialogue reads independent of HTTP and SQLite."""
from hashlib import sha256
import json
import re
from .edits import EditError
from .file_catalog import FileCatalog


def bounded_integer(value, name, minimum=0, maximum=2147483647):
    try:
        number = int(value)
    except (ValueError, TypeError):
        raise ValueError(f'{name} must be an integer') from None
    if not minimum <= number <= maximum:
        raise ValueError(f'{name} must be between {minimum} and {maximum}')
    return number



class DialogueQueries:
    """Bounded pages; authority, clock, count and rows share a read transaction."""

    def __init__(self, work, *, source_contexts=None):
        self.work = work
        self.source_contexts = source_contexts

    def read(self, actor, project_id, kind, args, document_id=None):
        if kind != 'entries' and document_id is not None:
            raise EditError('invalid', 'Document path argument is only supported for entries')
        allowed = {'limit', 'offset', 'snapshot'}
        if kind == 'search':
            allowed |= {'q', 'scope'}
        elif kind in {'matches', 'matching-files'}:
            allowed |= {'document_id', 'edited_by', 'with_comments', 'with_attachments', 'unapproved', 'char_limit'}
        elif kind not in {'entries', 'hook-index'}:
            raise EditError('invalid', 'Unknown query')
        if not isinstance(args, dict) or set(args) - allowed:
            raise EditError('invalid', 'Unsupported query parameter')
        for value in args.values():
            if not isinstance(value, str):
                raise EditError('invalid', 'Query values must be text')
            try:
                value.encode('utf-8')
            except UnicodeEncodeError as exc:
                raise EditError('invalid', 'Query values must be Unicode') from exc
            if len(value) > 4096 or '\x00' in value:
                raise EditError('invalid', 'Query value too long or contains NUL')

        def integer(name, default, minimum=0, maximum=2147483647):
            value = args.get(name, str(default))
            if not re.fullmatch(r'[0-9]+', value):
                raise EditError('invalid', f'{name} must be an integer')
            try:
                return bounded_integer(value, name, minimum, maximum)
            except ValueError as exc:
                raise EditError('invalid', str(exc)) from exc

        limit = integer('limit', 20 if kind == 'search' else 500, 1, 500)
        offset = integer('offset', 0)
        previous = args.get('snapshot')
        if previous is not None and not re.fullmatch(r'[0-9a-f]{64}', previous):
            raise EditError('invalid', 'Invalid snapshot')
        if offset and previous is None:
            raise EditError('invalid', 'snapshot required for subsequent pages')
        options = {}
        if kind == 'search':
            options['query'] = args.get('q', '').strip()
            scope = sorted({p.strip() for p in args.get('scope', 'source,target').split(',') if p.strip()})
            if set(scope) - {'source', 'target'}:
                raise EditError('invalid', 'Unknown search scope')
            options['scope'] = scope or ['source', 'target']
        if kind in {'matches', 'matching-files'}:
            document_id = args.get('document_id')
            for name in ('with_comments', 'with_attachments', 'unapproved'):
                if args.get(name, '0') not in ('0', '1'):
                    raise EditError('invalid', f'{name} must be 0 or 1')
                options[name] = args.get(name) == '1'
            options['edited_by'] = args.get('edited_by') or None
            options['char_limit'] = integer('char_limit', 0) if 'char_limit' in args else None
        if document_id is not None and (not isinstance(document_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', document_id)):
            raise EditError('invalid', 'Invalid document ID')
        if kind == 'entries' and document_id is None:
            raise EditError('invalid', 'Document required')
        with self.work() as work:
            FileCatalog.authorize(work.queries, actor, project_id)
            project = work.projects.get(project_id)
            if document_id is not None:
                document = work.queries.document(project_id, document_id)
                if not document:
                    raise EditError('not_found', 'Document not found in project')
                options['file_key'] = document['file_key']
            stamp = json.dumps([work.queries.clock(), project_id, document_id, kind, options], sort_keys=True)
            snapshot = sha256(stamp.encode()).hexdigest()
            if previous is not None and previous != snapshot:
                raise EditError('conflict', 'Results changed; reload from the first page')
            rows, total = work.queries.page(project.id, kind, options, limit, offset)
            if self.source_contexts is not None and rows and kind in {'entries', 'search'}:
                self.source_contexts(work.connection, project, rows)
            field = {'entries':'dialogues', 'search':'results', 'matches':'matches', 'matching-files':'files', 'hook-index':'entries'}[kind]
            return {'success': True, 'project_id': project_id, field: rows,
                    'total': total, 'snapshot': snapshot, 'limit': limit, 'offset': offset,
                    'next_offset': offset + len(rows) if offset + len(rows) < total else None}
