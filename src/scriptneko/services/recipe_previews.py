"""Admin-only, read-only recipe authoring; no filesystem or saved recipe lookup."""
import json
from scriptneko.formats.contracts import Diagnostic, FormatError
from scriptneko.formats.recipes import validate_recipe
from scriptneko.formats.preview import preview_units
from .projects import ProjectsService, ProjectError
from .recipe_samples import decode_sample, sample_bytes, BINARY_SAMPLE_FORMATS, MAX_SAMPLE_BYTES

MAX_RECIPE_BYTES = 64 * 1024
MAX_PREVIEW_BYTES = 2 * 1024 * 1024


class PreviewError(ProjectError):
    def __init__(self, diagnostic):
        self.diagnostic = Diagnostic(str(diagnostic.code)[:64], str(diagnostic.message)[:512],
                                     str(diagnostic.location)[:256])
        super().__init__('invalid', self.diagnostic.message)


def json_size(value):
    try:
        return len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8'))
    except (TypeError, ValueError, UnicodeError, RecursionError) as error:
        raise ProjectError('invalid', 'Expected finite JSON data') from error


class RecipePreviews:
    def __init__(self, work, registry, report):
        self.work, self.registry, self.report = work, registry, report

    def authorize(self, actor_id):
        with self.work() as work:
            ProjectsService._actor(work.projects, actor_id, admin=True)

    def decode(self, actor_id, raw, encoding='utf-8', template_type=None):
        self.authorize(actor_id)
        if template_type is not None and template_type not in BINARY_SAMPLE_FORMATS:
            raise ProjectError('invalid', 'Unsupported binary sample format')
        result = decode_sample(raw, encoding, template_type)
        self.authorize(actor_id)
        return result

    def preview(self, actor_id, payload):
        self.authorize(actor_id)
        if not isinstance(payload, dict) or not isinstance(payload.get('sample_content'), str):
            raise ProjectError('invalid', 'Sample content is required')
        sample = payload['sample_content']
        values = {key:value for key,value in payload.items() if key != 'sample_content'}
        if json_size(values) > MAX_RECIPE_BYTES:
            raise ProjectError('too_large', 'Recipe exceeds 64 KiB')
        try:
            recipe = validate_recipe(values)
            raw = sample_bytes(sample, recipe['template_type'], recipe['config'], max_bytes=MAX_SAMPLE_BYTES)
            document = self.registry.parse(recipe['template_type'], raw, recipe['config'])
            units = preview_units(self.registry, document, recipe['config'])
            result = dict(success=True, total=len(document.units), units=units)
            if json_size(result) > MAX_PREVIEW_BYTES:
                raise ProjectError('too_large', 'Preview exceeds 2 MiB; use a smaller sample')
        except FormatError as error:
            # Format API diagnostics are deliberately public; unexpected exceptions are not.
            self.authorize(actor_id)
            raise PreviewError(error.diagnostic) from error
        except (UnicodeError, LookupError) as error:
            raise ProjectError('invalid', 'Sample cannot be encoded with the recipe encoding') from error
        except ProjectError:
            raise
        except Exception as error:
            self.report('recipe_preview_failed')
            raise ProjectError('unavailable', 'Recipe preview unavailable') from error
        self.authorize(actor_id)
        return result

    def inspect(self, actor_id, payload):
        """Inspect source rows independently of incomplete dialogue column mappings."""
        self.authorize(actor_id)
        if not isinstance(payload, dict) or set(payload) - {'sample_content', 'template_type', 'config', 'offset', 'limit'}:
            raise ProjectError('invalid', 'Expected sample content, format and inspection options')
        identity, config = payload.get('template_type'), payload.get('config', {})
        if identity not in BINARY_SAMPLE_FORMATS | {'csv'} or not isinstance(config, dict):
            raise ProjectError('invalid', 'Expected a tabular sample format and configuration')
        offset, limit = payload.get('offset', 0), payload.get('limit', 10)
        if type(offset) is not int or not 0 <= offset <= 100000 or type(limit) is not int or not 1 <= limit <= 20:
            raise ProjectError('invalid', 'Invalid inspection page')
        if json_size(config) > MAX_RECIPE_BYTES:
            raise ProjectError('too_large', 'Inspection configuration exceeds 64 KiB')
        try:
            raw = sample_bytes(payload.get('sample_content'), identity, config, max_bytes=MAX_SAMPLE_BYTES)
            if identity == 'csv':
                result = self._inspect_csv(raw, config, offset, limit)
            else:
                from scriptneko.formats.spreadsheet import inspect_spreadsheet
                result = inspect_spreadsheet(raw, identity, config, offset=offset, limit=limit)
            if json_size(result) > MAX_PREVIEW_BYTES:
                raise ProjectError('too_large', 'Source preview exceeds 2 MiB; use a smaller sample')
        except FormatError as error:
            self.authorize(actor_id)
            raise PreviewError(error.diagnostic) from error
        except ProjectError:
            raise
        except Exception as error:
            self.report('recipe_inspection_failed')
            raise ProjectError('unavailable', 'Source preview unavailable') from error
        self.authorize(actor_id)
        return result

    def _inspect_csv(self, raw, config, offset, limit):
        inspection_config = {'encoding': config.get('encoding', 'utf-8'),
            'delimiter': config.get('delimiter', ';'), 'has_header': config.get('has_header', False),
            'id_column': 0, 'text_column': 0, 'id_mode': 'row', 'gender_column': None}
        validate_recipe(dict(schema_version=2, name='Inspection', file_extension='.csv',
                             template_type='csv', config=inspection_config))
        document = self.registry.parse('csv', raw, inspection_config)
        _, rows, references = document.state
        width = max((len(row) for row in rows), default=0)
        if width > 256:
            raise ProjectError('too_large', 'Source preview supports at most 256 columns')
        headers = rows[0] if inspection_config['has_header'] and rows else []
        def letter(index):
            value = ''
            while index >= 0:
                value = chr(65 + index % 26) + value
                index = index // 26 - 1
            return value
        total = len(document.units)
        return dict(sheets=[], selected_sheet=None,
            columns=[dict(index=index, letter=letter(index), label=headers[index] if index < len(headers) else '')
                     for index in range(width)],
            rows=[dict(row_number=references[unit.key] + 1, cells=list(rows[references[unit.key]]))
                  for unit in document.units[offset:offset + limit]],
            total_rows=total, offset=offset, limit=limit, truncated=offset + limit < total)
