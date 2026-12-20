"""Closed portable graphics graph; execution receipts and caches never travel."""
from copy import deepcopy
import math
from pathlib import PurePosixPath
import re
import unicodedata

from scriptneko.domain import project_graphics as contract
from scriptneko.services.edits import EditError
from .archive import PackageError

TABLES = frozenset({'project_graphic_blobs', 'project_graphics', 'project_graphic_versions',
    'project_graphic_localizations', 'project_graphic_reviews', 'project_graphic_comments',
    'project_graphic_tags', 'project_graphic_tag_assignments', 'task_graphic_links',
    'project_graphic_activity', 'project_graphic_version_deletions'})

# Only composer fields interpret $UUID as a graphic reference. Historical
# evidence, game text and other strings retain their original content.
REFERENCE_TEXT_FIELDS = {
    'translator_tasks': ('body',),
    'translator_task_comments': ('body',),
    'project_graphic_comments': ('body',),
    'translator_comments': ('comment_text',),
}
_REFERENCE = re.compile(r'\$([a-f0-9]{32})(?![A-Za-z0-9_])')
_BACKTICKS = re.compile(r'`+')
_FENCE = re.compile(r' {0,3}(`{3,}|~{3,})([^\r\n]*)\Z')
_LINES = re.compile(r'[^\r\n]*(?:\r\n|\r|\n|$)')


def _code_ranges(value):
    """Match the plaintext code exclusions in static/text-references.js."""
    fences, start, marker, length = [], None, '', 0
    for line in _LINES.finditer(value):
        if line.start() == line.end():
            continue
        match = _FENCE.fullmatch(line.group().rstrip('\r\n'))
        if match is None:
            continue
        run, tail = match.groups()
        if start is None:
            start, marker, length = line.start(), run[0], len(run)
        elif run[0] == marker and len(run) >= length and not tail.strip(' \t'):
            fences.append((start, line.end()))
            start = None
    if start is not None:
        fences.append((start, len(value)))

    protected, left = [], 0
    for fence_start, fence_end in [*fences, (len(value), len(value))]:
        runs = list(_BACKTICKS.finditer(value, left, fence_start))
        following, next_run = [None] * len(runs), {}
        for index in range(len(runs) - 1, -1, -1):
            size = len(runs[index].group())
            following[index] = next_run.get(size)
            next_run[size] = index
        index = 0
        while index < len(runs):
            run = runs[index]
            prefix = run.start()
            while prefix > left and value[prefix - 1] == '\\':
                prefix -= 1
            closing = following[index]
            if (run.start() - prefix) % 2 == 0 and closing is not None:
                protected.append((run.start(), runs[closing].end()))
                index = closing + 1
            else:
                index += 1
        if fence_start < fence_end:
            protected.append((fence_start, fence_end))
        left = fence_end
    return protected


def remap_reference_text(value, graphic_ids):
    """Rebind recognized references to graphics carried by this package only."""
    if not value or '$' not in value or not graphic_ids:
        return value
    protected = _code_ranges(value)
    chunks, last, region = [], 0, 0
    for match in _REFERENCE.finditer(value):
        before = value[match.start() - 1] if match.start() else ''
        if before and (before in '_$\\' or unicodedata.category(before)[0] in {'L', 'N'}):
            continue
        while region < len(protected) and protected[region][1] <= match.start():
            region += 1
        if region < len(protected) and protected[region][0] <= match.start() < protected[region][1]:
            continue
        replacement = graphic_ids.get(match.group(1))
        if replacement is not None:
            chunks.extend((value[last:match.start()], '$' + replacement))
            last = match.end()
    chunks.append(value[last:])
    return ''.join(chunks)


def invalid():
    raise PackageError('invalid', 'Invalid portable graphics graph')


def validate_sections(sections, source, files):
    graphs = {name: {row['id']: row for row in sections.get(name, [])} for name in TABLES}
    assets, versions, blobs = (graphs[name] for name in
                              ('project_graphics', 'project_graphic_versions', 'project_graphic_blobs'))
    for name in TABLES:
        for row in sections.get(name, []):
            try:
                contract.identity(row['id'])
                for field in ('revision', 'tag_revision', 'review_revision'):
                    if field in row:
                        contract.revision(row[field])
            except EditError:
                invalid()
            if row['project_id'] != source['project_id']:
                invalid()
            for field in ('created_at', 'updated_at', 'reviewed_at'):
                value = row.get(field)
                if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value < 0):
                    invalid()
    blob_hashes=set()
    for row in blobs.values():
        asset = row['content']['asset']
        item = files.get(asset, {})
        if (row['sha256'] in blob_hashes or not 0 < row['size'] <= contract.MAX_FILE_BYTES or item.get('size') != row['size']
                or item.get('sha256') != row['sha256']
                or re.fullmatch('[a-f0-9]{64}', row['sha256']) is None
                or row['mime'] not in {'image/png', 'image/jpeg'}
                or not 0 < row['width'] <= 8192 or not 0 < row['height'] <= 8192
                or row['width'] * row['height'] > 16_000_000):
            invalid()
        blob_hashes.add(row['sha256'])
    numbering, counts = set(), {}
    for row in versions.values():
        parent = assets.get(row['graphic_id'])
        if parent is None or row['kind'] not in {'source', 'localized'}:
            invalid()
        if (not 0 < row['size'] <= contract.MAX_FILE_BYTES
                or row['mime'] not in {'image/png','image/jpeg'}
                or re.fullmatch('[a-f0-9]{64}',row['sha256']) is None
                or not 0 < row['width'] <= 8192 or not 0 < row['height'] <= 8192
                or row['width']*row['height'] > 16_000_000):
            invalid()
        try:
            contract.locale(row['locale'])
        except EditError:
            invalid()
        if (not 1 <= row['number'] <= contract.MAX_VERSIONS
                or (row['graphic_id'], row['number']) in numbering
                or row['review_state'] not in {'draft', 'in_review', 'approved', 'changes_requested'}):
            invalid()
        numbering.add((row['graphic_id'], row['number']))
        counts[row['graphic_id']] = counts.get(row['graphic_id'], 0) + 1
        base = versions.get(row['source_version_id'])
        if row['kind'] == 'source':
            if row['source_version_id'] is not None:
                invalid()
        elif not base or base['kind'] != 'source' or base['graphic_id'] != row['graphic_id']:
            invalid()
        expected = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}.get(PurePosixPath(row['filename']).suffix.lower())
        if (expected != row['mime'] or any(char in row['filename'] for char in ('/', '\\', '\r', '\n', '\x00'))
                or not 1 <= len(row['filename']) <= 255):
            invalid()
        blob = blobs.get(row['blob_id'])
        if parent['purged'] == 1 and row['blob_id'] is not None:
            invalid()
        if row['blob_id'] is None:
            if parent['purged'] != 1:
                invalid()
        elif not blob or any(row[field] != blob[field] for field in ('mime', 'size', 'sha256', 'width', 'height')):
            invalid()
    if set(blobs) != {row['blob_id'] for row in versions.values() if row['blob_id'] is not None}:
        invalid()
    for row in assets.values():
        try:
            contract.metadata({key: row[key] for key in ('name', 'game_path', 'description', 'category', 'source_text')})
        except EditError:
            invalid()
        current = versions.get(row['current_source_version_id'])
        if (row['archived'] not in (0, 1) or row['purged'] not in (0, 1)
                or row['purged'] and not row['archived']
                or not current or current['graphic_id'] != row['id'] or current['kind'] != 'source'
                or counts.get(row['id'], 0) > contract.MAX_VERSIONS):
            invalid()
    deleted_versions = set()
    for row in graphs['project_graphic_version_deletions'].values():
        version = versions.get(row['version_id'])
        if (not version or version['graphic_id'] != row['graphic_id'] or version['kind'] != 'localized'
                or row['version_id'] in deleted_versions):
            invalid()
        deleted_versions.add(row['version_id'])
    localizations, localization_counts = set(), {}
    for row in graphs['project_graphic_localizations'].values():
        try:
            contract.locale(row['locale'])
            contract.text(row['target_text'], 'target_text', 20000)
            contract.text(row['notes'], 'notes', 20000)
        except EditError:
            invalid()
        key = (row['graphic_id'], row['locale'])
        if key in localizations or row['status'] not in contract.STATES or row['graphic_id'] not in assets:
            invalid()
        localizations.add(key)
        localization_counts[row['graphic_id']] = localization_counts.get(row['graphic_id'],0)+1
        if localization_counts[row['graphic_id']] > contract.MAX_LOCALIZATIONS:
            invalid()
        for field in ('current_version_id', 'approved_version_id'):
            if row[field] is None:
                continue
            version = versions.get(row[field])
            if (not version or row[field] in deleted_versions or version['graphic_id'] != row['graphic_id'] or version['locale'] != row['locale']
                    or version['kind'] != 'localized' or field == 'approved_version_id' and version['review_state'] != 'approved'):
                invalid()
    names = set()
    for row in graphs['project_graphic_tags'].values():
        try:
            name = contract.text(row['name'], 'name', 80, required=True)
        except EditError:
            invalid()
        if row['name'] != name or row['name_key'] != name.casefold() or name.casefold() in names or row['color'] not in contract.COLORS:
            invalid()
        names.add(name.casefold())
    tasks = {row['id']: row for row in sections['translator_tasks']}
    pairs = set()
    for table in ('project_graphic_comments', 'project_graphic_reviews', 'task_graphic_links', 'project_graphic_activity'):
        for row in graphs[table].values():
            gid = row['graphic_id']
            if gid not in assets:
                invalid()
            for field in ('version_id', 'source_version_id'):
                if row.get(field) is not None and (row[field] not in versions or versions[row[field]]['graphic_id'] != gid):
                    invalid()
            if table == 'project_graphic_comments':
                try:
                    contract.text(row['body'], 'body', 10000, required=True)
                except EditError:
                    invalid()
            if table == 'project_graphic_reviews' and (row['state'] not in {'in_review', 'approved', 'changes_requested'}
                    or versions[row['source_version_id']]['kind'] != 'source'):
                invalid()
            if table == 'task_graphic_links':
                comment = graphs['project_graphic_comments'].get(row['comment_id'])
                pair = (gid, row['task_id'])
                if row['task_id'] not in tasks or pair in pairs or row['comment_id'] is not None and (not comment or comment['graphic_id'] != gid):
                    invalid()
                pairs.add(pair)
            if table == 'project_graphic_activity':
                validate_activity(row, graphs, tasks)
    pairs.clear()
    for row in graphs['project_graphic_tag_assignments'].values():
        pair = (row['graphic_id'], row['tag_id'])
        if pair in pairs or pair[0] not in assets or pair[1] not in graphs['project_graphic_tags']:
            invalid()
        pairs.add(pair)


def validate_activity(row, graphs, tasks):
    allowed = {'imported', 'metadata_updated', 'source_added', 'localization_uploaded',
               'localization_text_updated', 'reviewed', 'comment_added', 'comment_edited',
               'tags_changed', 'task_linked', 'archived', 'restored', 'bytes_purged', 'version_deleted',
               'localization_status_updated', 'approval_reaffirmed'}
    value = row['changes']
    if row['action'] not in allowed or type(value) is not dict:
        invalid()
    exact = {'imported': {'name','sha256'}, 'source_added': {'locale','sha256'},
        'localization_uploaded': {'locale','sha256'}, 'localization_text_updated': {'locale','changes'},
        'reviewed': {'before','after','reason'}, 'comment_added': {'comment_id'},
        'comment_edited': {'comment_id','before','after'}, 'tags_changed': {'before','after'},
        'archived': {'archived'}, 'restored': {'archived'}, 'bytes_purged': {'version_count'},
        'version_deleted': {'locale'}, 'localization_status_updated': {'locale','changes','reason'},
        'approval_reaffirmed': {'before','after'}}
    if row['action'] in exact and set(value) != exact[row['action']]:
        invalid()
    if row['action'] == 'version_deleted':
        version = graphs['project_graphic_versions'].get(row['version_id'])
        if not version or version['kind'] != 'localized' or value['locale'] != version['locale']:
            invalid()
    if row['action'] == 'localization_status_updated':
        version = graphs['project_graphic_versions'].get(row['version_id'])
        changes = value['changes']
        if (not version or version['kind'] != 'localized' or value['locale'] != version['locale']
                or value['reason'] != 'source_changed' or type(changes) is not dict
                or set(changes) != {'status'} or type(changes['status']) is not dict
                or set(changes['status']) != {'before','after'}
                or changes['status']['before'] not in contract.STATES
                or changes['status']['before'] == 'todo' or changes['status']['after'] != 'todo'):
            invalid()
    if row['action'] == 'approval_reaffirmed':
        version = graphs['project_graphic_versions'].get(row['version_id'])
        previous = (graphs['project_graphic_versions'].get(value['before'])
                    if type(value['before']) is str else None)
        if (not version or version['kind'] != 'localized' or value['after'] != version['id']
                or value['before'] == value['after']
                or value['before'] is not None and (not previous or previous['kind'] != 'localized'
                    or previous['graphic_id'] != row['graphic_id'] or previous['locale'] != version['locale'])):
            invalid()
    if row['action'] == 'metadata_updated':
        if not value or set(value)-{'name','game_path','description','category','source_text','assigned_to'}:
            invalid()
        for item in value.values():
            if type(item) is not dict or set(item) != {'before','after'}:
                invalid()
    if row['action'] == 'task_linked' and (not {'task_id','comment_id'} <= set(value) or set(value)-{'task_id','comment_id','task_deleted'}):
        invalid()
    if row['action'] in {'comment_added', 'comment_edited', 'task_linked'}:
        cid = value.get('comment_id')
        if cid is not None and type(cid) is not str:
            invalid()
        comment = graphs['project_graphic_comments'].get(cid)
        if cid is not None and (not comment or comment['graphic_id'] != row['graphic_id']):
            invalid()
    if row['action'] == 'task_linked':
        tid=value.get('task_id')
        if tid is not None and type(tid) is not int:
            invalid()
        if tid not in tasks and not (tid is None and value.get('task_deleted') is True):
            invalid()
    if row['action'] == 'tags_changed':
        for key in ('before', 'after'):
            values = value.get(key)
            if type(values) is not list or len(values) > 20 or any(type(item) is not str or item not in graphs['project_graphic_tags'] for item in values):
                invalid()


def remap_json(table, field, value, maps, *, action=None):
    value = deepcopy(value)
    if table != 'project_graphic_activity' or field != 'changes':
        return value
    if action == 'approval_reaffirmed':
        # Approval history contains version identities; tag history uses lists.
        # The closed graph validator has already checked both reference kinds.
        for key in ('before', 'after'):
            if value[key] is not None:
                value[key] = maps['project_graphic_versions'][value[key]]
    for key, target in (('task_id', 'translator_tasks'), ('comment_id', 'project_graphic_comments')):
        if value.get(key) is not None:
            value[key] = maps[target][value[key]]
    for key in ('before', 'after'):
        if type(value.get(key)) is list:
            value[key] = [maps['project_graphic_tags'][item] for item in value[key]]
    if isinstance(value.get('assigned_to'), dict):
        for item in value['assigned_to'].values():
            if isinstance(item, dict) and item.get('participant') is not None:
                item['participant'] = 'person:' + maps['participants'][item['participant']]
    return value
