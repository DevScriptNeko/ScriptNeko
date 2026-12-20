"""Transport-neutral graphics action contracts used by MCP, chat and AI teams.

Actor, project and operation identities belong to the orchestration envelope.
An action cannot supply them or a filesystem path/remote image URL.
"""
from copy import deepcopy
import re

from scriptneko.domain.project_graphics import COLORS, STATES, fields
from scriptneko.services.edits import EditError


def string(maximum, *, minimum=0, enum=None, pattern=None):
    value = dict(type='string', minLength=minimum, maxLength=maximum)
    if enum is not None:
        value['enum'] = list(enum)
    if pattern is not None:
        value['pattern'] = pattern
    return value


def object_schema(properties, required=(), *, minimum=0):
    return dict(type='object', properties=properties, required=list(required),
                additionalProperties=False, minProperties=minimum)


IDENTITY = string(32, minimum=32, pattern='^[a-f0-9]{32}$')
REVISION = dict(type='integer', minimum=0, maximum=9007199254740991)
ACCOUNT = dict(anyOf=[dict(type='integer', minimum=1, maximum=9007199254740991), dict(type='null')])
LOCALE = string(50, minimum=2)
METADATA = dict(name=string(255, minimum=1), game_path=string(1024), description=string(10000),
                category=string(80), source_text=string(20000), assigned_to=ACCOUNT)
TASK = object_schema(dict(
    title=string(300, minimum=1), body=string(16000),
    category=string(12, enum=('typo','code','story','ingame','other','translation','proofreading','testing')),
    priority=string(6, enum=('low','normal','high','urgent')),
    due_date=dict(anyOf=[string(10, minimum=10, pattern='^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),dict(type='null')]),
    progress=dict(type='integer', minimum=0, maximum=100), assigned_to=ACCOUNT,
    assign_everyone=dict(type='boolean'), labels=dict(type='array', maxItems=20, items=string(40, minimum=1)),
    checklist=dict(type='array', maxItems=50, items=object_schema(dict(
        id=string(128, minimum=16, pattern='^[A-Za-z0-9_-]{16,128}$'), text=string(200, minimum=1), done=dict(type='boolean')),
        ('id','text','done')))), ('title',))
COMMON = dict(graphic_id=IDENTITY)
ACTION_SCHEMAS = {
    'update_graphic_metadata': object_schema(dict(**COMMON, expected_revision=REVISION,
        changes=object_schema(METADATA, minimum=1)), ('graphic_id','expected_revision','changes')),
    'update_graphic_text': object_schema(dict(**COMMON, locale=LOCALE, expected_revision=REVISION,
        expected_graphic_revision=REVISION, expected_source_version_id=IDENTITY,
        expected_version_id=dict(anyOf=[IDENTITY,dict(type='null')]),
        expected_review_revision=dict(anyOf=[REVISION,dict(type='null')]),
        target_text=string(20000), notes=string(20000), status=string(11, enum=STATES)),
        ('graphic_id','locale','expected_revision','expected_graphic_revision','expected_source_version_id')),
    'add_graphic_comment': object_schema(dict(**COMMON, body=string(10000, minimum=1), version_id=IDENTITY),
        ('graphic_id','body')),
    'edit_graphic_comment': object_schema(dict(**COMMON, comment_id=IDENTITY, expected_revision=REVISION,
        body=string(10000, minimum=1)), ('graphic_id','comment_id','expected_revision','body')),
    'create_graphic_task': object_schema(dict(**COMMON, version_id=IDENTITY, comment_id=IDENTITY, task=TASK),
        ('graphic_id','task')),
    'link_graphic_task': object_schema(dict(**COMMON, version_id=IDENTITY, comment_id=IDENTITY,
        task_id=dict(type='integer', minimum=1, maximum=9007199254740991)), ('graphic_id','task_id')),
    'create_graphic_tag': object_schema(dict(name=string(80, minimum=1), color=string(6, enum=COLORS)), ('name','color')),
    'assign_graphic_tags': object_schema(dict(**COMMON, expected_revision=REVISION,
        tag_ids=dict(type='array', maxItems=20, items=IDENTITY)), ('graphic_id','expected_revision','tag_ids')),
    'review_graphic_version': object_schema(dict(**COMMON, version_id=IDENTITY, expected_revision=REVISION,
        expected_source_version_id=IDENTITY, state=string(17, enum=('in_review','approved','changes_requested')),
        reason=string(10000)), ('graphic_id','version_id','expected_revision','expected_source_version_id','state')),
    'archive_graphic': object_schema(dict(**COMMON, expected_revision=REVISION, archived=dict(type='boolean')),
        ('graphic_id','expected_revision','archived')),
    'purge_graphic': object_schema(dict(**COMMON, expected_revision=REVISION, confirm=dict(type='boolean', const=True)),
        ('graphic_id','expected_revision','confirm')),
    'import_graphic': object_schema(dict(upload_id=IDENTITY, locale=LOCALE, **METADATA), ('upload_id','name')),
    'upload_graphic_version': object_schema(dict(**COMMON, upload_id=IDENTITY, expected_revision=REVISION,
        kind=string(9, enum=('source','localized')), locale=LOCALE, source_version_id=IDENTITY),
        ('graphic_id','upload_id','expected_revision','kind')),
    'request_graphic_image_edit': object_schema(dict(**COMMON, version_id=IDENTITY,
        expected_graphic_revision=REVISION, expected_source_version_id=IDENTITY,
        provider=string(64, minimum=1), model=string(200, minimum=1), instruction=string(8000, minimum=1),
        preserve_dimensions=dict(type='boolean')),
        ('graphic_id','version_id','expected_graphic_revision','expected_source_version_id','provider','model','instruction')),
    'apply_graphic_image_edit': object_schema(dict(**COMMON, job_id=IDENTITY, confirm=dict(type='boolean', const=True)),
        ('graphic_id','job_id','confirm')),
}
ACTION_SCHEMAS['update_graphic_text']['dependentRequired'] = {
    'status': ['expected_version_id','expected_review_revision'],
    'expected_version_id': ['status'],
    'expected_review_revision': ['status'],
}
ACTION_NAMES = tuple(ACTION_SCHEMAS)
UPLOAD_ACTIONS = ('import_graphic','upload_graphic_version')


def valid(schema, value):
    if 'anyOf' in schema:
        return any(valid(choice,value) for choice in schema['anyOf'])
    kind = schema['type']
    if kind == 'object':
        return (type(value) is dict and len(value)>=schema.get('minProperties',0)
                and not set(value)-set(schema['properties']) and not set(schema['required'])-set(value)
                and all(key not in value or set(dependencies)<=set(value)
                        for key,dependencies in schema.get('dependentRequired',{}).items())
                and all(valid(schema['properties'][key],item) for key,item in value.items()))
    if kind == 'array':
        return type(value) is list and len(value)<=schema['maxItems'] and all(valid(schema['items'],item) for item in value)
    if kind == 'string':
        return (type(value) is str and schema.get('minLength',0)<=len(value)<=schema['maxLength']
                and '\0' not in value and not any(0xD800<=ord(char)<=0xDFFF for char in value)
                and ('pattern' not in schema or re.fullmatch(schema['pattern'],value) is not None)
                and ('enum' not in schema or value in schema['enum']))
    if kind == 'integer':
        return type(value) is int and schema['minimum']<=value<=schema['maximum']
    if kind == 'boolean':
        return type(value) is bool and ('const' not in schema or value is schema['const'])
    return kind == 'null' and value is None


def validate(action):
    fields(action, {'name','arguments'}, {'name','arguments'})
    name = action['name']
    if type(name) is not str or name not in ACTION_SCHEMAS or not valid(ACTION_SCHEMAS[name],action['arguments']):
        raise EditError('invalid','A supported graphics action with exact typed arguments is required')
    if name=='update_graphic_text' and not {'target_text','notes','status'} & set(action['arguments']):
        raise EditError('invalid','Supply localization text, notes or work status')
    return deepcopy(action)
