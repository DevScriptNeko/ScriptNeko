"""Closed read-tool descriptors shared by protocol and project fact dispatch."""
from scriptneko.services.edits import EditError


TOOLS = {
    'list_documents': {'required': (), 'optional': ('q', 'limit')},
    'search_dialogues': {'required': (), 'optional': ('q', 'entry_ids', 'limit', 'status')},
    'dialogue_details': {'required': ('entry_id',), 'optional': ()},
    'list_tasks': {'required': (), 'optional': ('q', 'status', 'limit')},
    'task_details': {'required': ('task_id',), 'optional': ('replies_offset',)},
    'recent_activity': {'required': (), 'optional': ('limit',)},
    'list_graphics': {'required': (), 'optional': ('q','status','locale','limit')},
    'graphic_details': {'required': ('graphic_id',), 'optional': ('locale','comments_offset','versions_offset')},
    'graphic_upload_details': {'required': ('upload_id',), 'optional': ()},
    'graphic_tag_catalog': {'required': (), 'optional': ('q','limit','offset')},
    'graphic_image_edit_configuration': {'required': (), 'optional': ()},
    'list_graphic_image_edits': {'required': (), 'optional': ('limit','offset')},
    'get_graphic_image_edit': {'required': ('job_id',), 'optional': ()},
}


def integer(value, maximum=(1 << 63) - 1, *, zero=False):
    if type(value) is not int or not (0 if zero else 1) <= value <= maximum:
        raise EditError('invalid', 'Invalid bounded project fact identity or page')
    return value


def validate_request(item):
    """Also used by the response protocol before a tool round is admitted."""
    from scriptneko.domain.ai_assistant import fields, text,identity
    if type(item) is not dict or item.get('name') not in TOOLS:
        raise EditError('invalid', 'Unknown project fact tool')
    spec = TOOLS[item['name']]
    fields(item, {'name', *spec['required']}, spec['optional'])
    if 'limit' in item:
        integer(item['limit'], 10)
    if 'q' in item:
        text(item['q'], 200, empty=True)
    if 'graphic_id' in item:
        identity(item['graphic_id'])
    for key in ('upload_id','job_id'):
        if key in item:
            identity(item[key])
    if 'locale' in item:
        from scriptneko.languages import LanguagePair
        text(item['locale'],50)
        LanguagePair('en',item['locale'])
    for key in ('comments_offset','versions_offset','offset'):
        if key in item:
            integer(item[key],1000,zero=True)
    if 'entry_ids' in item:
        values = item['entry_ids']
        if type(values) is not list or not 1 <= len(values) <= 10:
            raise EditError('invalid', 'Supply 1–10 dialogue identities')
        for value in values:
            integer(value)
        if len(set(values)) != len(values):
            raise EditError('invalid', 'Duplicate dialogue identity')
    for key in ('entry_id', 'task_id'):
        if key in item:
            integer(item[key])
    if 'replies_offset' in item:
        integer(item['replies_offset'], 1000, zero=True)
    from scriptneko.domain.project_graphics import STATES
    statuses = ('all',*STATES) if item['name']=='list_graphics' else ('all', 'untranslated', 'translated', 'edited', 'approved') if item['name'] == 'search_dialogues' else ('all', 'todo', 'in_progress', 'resolved')
    if 'status' in item and item['status'] not in statuses:
        raise EditError('invalid', 'Invalid project fact status')
    return item

