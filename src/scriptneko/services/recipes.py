"""Recipe catalog and conditional commands; persistence is supplied by composition."""
import re
from .projects import ProjectsService, ProjectError
from .recipe_previews import MAX_RECIPE_BYTES, json_size, PreviewError
from .recipe_samples import sample_bytes, validate_sample_content
from scriptneko.formats.recipes import validate_recipe
from scriptneko.formats.contracts import FormatError
from scriptneko.formats.preview import preview_units


class RecipeError(ProjectError):
    pass


def recipe_name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise RecipeError('invalid', 'Recipe name must contain 1–256 characters')
    return value


def validate_content(data):
    if not isinstance(data, dict):
        raise RecipeError('invalid', 'Recipe must be an object')
    recipe_name(data.get('name'))
    sample = data.get('sample_content')
    if sample is not None and not isinstance(sample, str):
        raise RecipeError('invalid', 'Sample content must be a string or null')
    if sample is not None:
        validate_sample_content(sample, data.get('template_type'))
    values = {k:v for k,v in data.items() if k != 'sample_content'}
    if json_size(values) > MAX_RECIPE_BYTES:
        raise RecipeError('too_large', 'Recipe exceeds 64 KiB')
    return validate_recipe(data)


class Recipes:
    def __init__(self, work, store, registry, reload):
        self.work, self.store, self.registry, self.reload = work, store, registry, reload

    def authorize(self, actor_id):
        with self.work() as work:
            ProjectsService._actor(work.projects, actor_id, admin=True)

    def list(self, actor_id):
        self.authorize(actor_id)
        result = self.store.list()
        self.authorize(actor_id)
        return dict(success=True, templates=result)

    def get(self, actor_id, name):
        self.authorize(actor_id)
        result = self.store.get(recipe_name(name))
        self.authorize(actor_id)
        return result

    def execute(self, actor_id, command, *, delete=False):
        self.authorize(actor_id)
        fields = {'operation_id', 'revision', 'name' if delete else 'recipe'}
        if not isinstance(command, dict) or set(command) != fields:
            raise RecipeError('invalid', 'Expected operation_id, revision and recipe or name')
        if not isinstance(command['operation_id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', command['operation_id']):
            raise RecipeError('invalid', 'operation_id must contain 16–128 letters, digits, underscores or hyphens')
        json_size(command)  # Reject NaN, invalid Unicode and non-JSON service inputs.
        revision = command['revision']
        if revision is not None and (not isinstance(revision, str) or len(revision) != 64
                or any(c not in '0123456789abcdef' for c in revision)):
            raise RecipeError('invalid', 'Invalid revision')
        if delete and revision is None:
            raise RecipeError('invalid', 'Deletion requires a revision')
        name = recipe_name(command.get('name') if delete else
                           (command['recipe'].get('name') if isinstance(command['recipe'], dict) else None))

        def prepare(previous):
            try:
                data = dict(command['recipe'])
                if 'sample_content' not in data and previous:
                    if 'sample_content' in previous:
                        data['sample_content'] = previous['sample_content']
                recipe = validate_content(data)
                self.registry.get(recipe['template_type'])
                if recipe.get('sample_content'):
                    raw = sample_bytes(recipe['sample_content'], recipe['template_type'], recipe['config'])
                    document = self.registry.parse(recipe['template_type'], raw, recipe['config'])
                    preview_units(self.registry, document, recipe['config'])
                return recipe
            except FormatError as error:
                self.authorize(actor_id)
                raise PreviewError(error.diagnostic) from error
            except (UnicodeError, LookupError) as error:
                raise RecipeError('invalid', 'Sample cannot be encoded with the recipe encoding') from error

        result = self.store.execute(name, actor_id, command, delete, prepare,
                                    lambda: self.authorize(actor_id), self.reload)
        return result
