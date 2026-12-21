"""Reviewed imports and bounded, independently committed sync batches."""

import json
from scriptneko.formats import FormatError
from scriptneko.paths import components
from .edits import EditError, EditService

MAX_SYNC_SOURCES = 25


class DocumentImports:
    def __init__(self, transfers, invalidate, report):
        self.transfers, self.invalidate, self.report = transfers, invalidate, report

    @staticmethod
    def selector(body, *, recipe=False):
        if not isinstance(body, dict):
            raise EditError('invalid', 'Expected a JSON object')
        keys = set(body) - ({'recipe_name'} if recipe else set())
        if keys not in ({'document_id'}, {'source_key'}):
            raise EditError('invalid', 'Supply either document_id or source_key')
        key = next(iter(keys))
        value = body[key]
        if not isinstance(value, str) or not value or len(value) > 1024:
            raise EditError('invalid', 'Nonempty source identity required (up to 1024 characters)')
        try:
            value.encode('utf-8')
            if key == 'source_key':
                components(value)
                if '\\' in value:
                    raise ValueError('Use portable separators')
        except (ValueError, UnicodeError) as error:
            raise EditError('invalid', 'Invalid source identity') from error
        name = body.get('recipe_name')
        if name is not None and (not isinstance(name, str) or not name or len(name) > 256):
            raise EditError('invalid', 'Invalid recipe_name')
        if name is not None:
            try:
                name.encode('utf-8')
            except UnicodeError as error:
                raise EditError('invalid', 'Invalid recipe_name') from error
        return {key: value}

    @staticmethod
    def call(function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except FormatError as error:
            if error.diagnostic.code == 'ambiguous_recipe':
                try:
                    names = json.loads(error.diagnostic.location)
                except (ValueError, TypeError):
                    names = None
                if isinstance(names, list) and names and all(isinstance(name, str) and 0 < len(name) <= 256 for name in names):
                    raise EditError('ambiguous_recipe', 'Choose a format recipe', {'recipes': names}) from error
            code = 'too_large' if error.diagnostic.code == 'limit' else 'invalid'
            category = error.diagnostic.code if error.diagnostic.code in ('limit', 'encoding') else 'format'
            raise EditError(code, 'Document cannot be imported with the selected format recipe',
                            {'import_code': category}) from error
        except OSError as error:
            raise EditError('unavailable', 'Document storage unavailable', {'import_code': 'storage'}) from error
        except ValueError as error:
            if isinstance(error, EditError):
                raise
            raise EditError('invalid', 'Invalid document or format configuration',
                            {'import_code': 'configuration'}) from error

    def preview(self, actor, project_id, body):
        selector = self.selector(body, recipe=True)
        plan = self.call(self.transfers.preview, actor, project_id, selector,
                         body.get('recipe_name'), include_reviewed=True)
        public = {key: plan[key] for key in ('id', 'document_id', 'file_key', 'recipe_name')}
        public['changes'] = [change | {'current': (
            {key: change['current'][key] for key in ('id', 'source_text', 'target_text', 'speaker', 'unit_order', 'revision')}
            if change['current'] else None)} for change in plan['changes']]
        return {'success': True, 'project_id': project_id, 'plan': public}

    def apply(self, actor, project_id, plan_id, body):
        if not isinstance(body, dict) or set(body) != {'choices'}:
            raise EditError('invalid', 'Expected choices')
        result = self.call(self.transfers.apply, actor, project_id, plan_id, body['choices'])
        self.changed(project_id)
        return result

    def changed(self, project_id):
        try:
            self.invalidate(project_id)
        except Exception:
            # Import is already committed. Receipts remain replayable.
            self.report('import_hook_invalidation_failed')

    def sync(self, actor, project_id, body):
        EditService.validate_actor(actor)
        if not isinstance(body, dict) or set(body) != {'sources'} or not isinstance(body['sources'], list):
            raise EditError('invalid', 'Expected sources array')
        if not 1 <= len(body['sources']) <= MAX_SYNC_SOURCES:
            raise EditError('invalid', 'Supply 1–25 sources per batch')
        sources = [self.selector(source) for source in body['sources']]
        if len({json.dumps(source, sort_keys=True) for source in sources}) != len(sources):
            raise EditError('invalid', 'Duplicate source identity')
        # Reject access before returning any partial information, even for a batch.
        self.transfers.authorize(actor, project_id)
        results = []
        for source in sources:
            item = {'source': source}
            try:
                plan = self.call(self.transfers.preview, actor, project_id, source)
                item.update(file_key=plan['file_key'], document_id=plan['document_id'])
                conflicts = [change for change in plan['changes'] if change['kind'] != 'new']
                if conflicts:
                    item.update(status='review', plan_id=plan['id'], count=0)
                else:
                    if plan['id']:
                        self.call(self.transfers.apply, actor, project_id, plan['id'],
                                  {change['key']: 'import' for change in plan['changes']})
                        self.changed(project_id)
                    item.update(status='synchronized', count=len(plan['units']))
            except EditError as error:
                item.update(status='error', code=error.code, error=str(error))
                if isinstance(error.current, dict) and 'import_code' in error.current:
                    item['import_code'] = error.current['import_code']
                if error.code == 'ambiguous_recipe':
                    item['recipes'] = error.current['recipes']
            results.append(item)
        return {'success': True, 'project_id': project_id, 'results': results,
                'partial': any(item['status'] == 'error' for item in results)}
