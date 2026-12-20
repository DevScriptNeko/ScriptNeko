"""A bounded, authorized snapshot ZIP for game delivery; no project import format."""
from hashlib import sha256
import json
from pathlib import PurePosixPath
from tempfile import SpooledTemporaryFile
import unicodedata
from zipfile import ZIP_STORED, ZipFile

from scriptneko.domain.project_graphics import fields, identity, locale
from scriptneko.paths import components
from .edits import EditError

MAX_ZIP_BYTES = 600 * 1024 * 1024
MAX_FILES = 5000
MANIFEST = 'scriptneko-graphics-manifest.json'


def export(service, actor, project_id, body):
    """Return a caller-owned temporary file; failed preparation always closes it.

    Images share one SQLite read snapshot. Final authorization and evidence checks
    use a fresh transaction so a revoke, review change or purge cannot publish a
    now-inaccessible/stale delivery. No original is an implicit translation.
    """
    fields(body,{'locale','graphic_ids','mode','include_originals'},{'locale','graphic_ids','mode','include_originals'})
    selected_locale = locale(body['locale'])
    identifiers, mode = body['graphic_ids'],body['mode']
    if (type(identifiers) is not list or len(identifiers)>MAX_FILES or any(type(value) is not str for value in identifiers)
            or len(set(identifiers))!=len(identifiers) or mode not in ('approved','source') or type(body['include_originals']) is not bool):
        raise EditError('invalid','Supply unique graphic IDs, a delivery mode and explicit original fallback choice')
    for identifier in identifiers:
        identity(identifier)
    if mode=='source' and body['include_originals']:
        raise EditError('invalid','Original fallback applies only to approved localization delivery')
    output = SpooledTemporaryFile(max_size=8*1024*1024,mode='w+b')
    try:
        manifest = dict(format='scriptneko-graphics-delivery',version=1,project_id=project_id,
                        locale=selected_locale,mode=mode,include_originals=body['include_originals'],files=[],missing=[])
        witnesses, paths, total = [],{MANIFEST.casefold()},0
        with service.work() as work:
            service.authorize_in_work(work,actor,project_id)
            if not identifiers:
                identifiers = [row[0] for row in work.connection.execute('SELECT id FROM project_graphics WHERE project_id=? AND archived=0 AND purged=0 ORDER BY id LIMIT ?', (project_id,MAX_FILES+1))]
            if len(identifiers)>MAX_FILES:
                raise EditError('too_large','Delivery exceeds 5000 graphics')
            with ZipFile(output,'w',compression=ZIP_STORED,allowZip64=True) as archive:
                for graphic_id in identifiers:
                    asset = service._asset(work,project_id,graphic_id)
                    if asset['purged']:
                        raise EditError('gone','A selected graphic was explicitly purged')
                    current_source = asset['current_source_version_id']
                    chosen_id, fallback, problem, approved_id = current_source,False,None,None
                    if mode=='approved':
                        local = work.graphics.localization(project_id,graphic_id,selected_locale)
                        chosen_id = local['approved_version_id'] if local else None
                        approved_id = chosen_id
                        if not chosen_id:
                            problem = 'missing_approved_localization'
                        else:
                            approved = work.graphics.version(project_id,graphic_id,chosen_id)
                            if approved['source_version_id']!=current_source:
                                problem = 'stale_approved_localization'
                            elif approved['review_state']!='approved' or approved['blob_id'] is None:
                                problem = 'unavailable_approved_localization'
                        if problem:
                            if not body['include_originals']:
                                manifest['missing'].append(dict(graphic_id=graphic_id,name=asset['name'],reason=problem))
                                continue
                            chosen_id,fallback = current_source,True
                    raw,version = work.graphics.image_bytes(project_id,graphic_id,chosen_id)
                    if sha256(raw).hexdigest()!=version['sha256'] or len(raw)!=version['size']:
                        raise EditError('unavailable','Stored image does not match its immutable evidence')
                    path = unicodedata.normalize('NFC',asset['game_path'] or version['filename'])
                    try:
                        components(path)
                        if '\\' in path:
                            raise ValueError()
                    except ValueError:
                        raise EditError('invalid','Choose portable relative game paths before exporting') from None
                    suffix = PurePosixPath(path).suffix.lower()
                    expected_mime = {'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg'}.get(suffix)
                    if expected_mime!=version['mime']:
                        raise EditError('conflict','Game path extension must match the selected image format')
                    folded = path.casefold()
                    if folded in paths or any(folded.startswith(existing+'/') or existing.startswith(folded+'/') for existing in paths):
                        raise EditError('conflict','Selected graphics have colliding portable delivery paths')
                    total += len(raw)
                    if total>MAX_ZIP_BYTES or output.tell()+len(raw)>MAX_ZIP_BYTES:
                        raise EditError('too_large','Graphics delivery exceeds bounded archive size')
                    archive.writestr(path,raw)
                    paths.add(folded)
                    manifest['files'].append(dict(graphic_id=graphic_id,version_id=version['id'],source_version_id=current_source,
                        path=path,locale=version['locale'],sha256=version['sha256'],size=version['size'],original_fallback=fallback,
                        fallback_reason=problem if fallback else None))
                    witnesses.append((graphic_id,current_source,version['id'],version['blob_id'],version['review_revision'],version['review_state'],approved_id))
                archive.writestr(MANIFEST,json.dumps(manifest,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2).encode('utf-8'))
            if output.tell()>MAX_ZIP_BYTES:
                raise EditError('too_large','Graphics delivery exceeds bounded archive size')
            folder = work.projects.get(project_id).folder
        with service.work() as work:
            service.authorize_in_work(work,actor,project_id)
            for graphic_id,source_id,version_id,blob_id,review_revision,review_state,approved_id in witnesses:
                current = service._asset(work,project_id,graphic_id)
                version = work.graphics.version(project_id,graphic_id,version_id)
                if (current['current_source_version_id']!=source_id or current['purged']
                        or (version['blob_id'],version['review_revision'],version['review_state'])!=(blob_id,review_revision,review_state)):
                    raise EditError('conflict','Graphics changed during export; prepare a new delivery')
                if mode=='approved':
                    localization = work.graphics.localization(project_id,graphic_id,selected_locale)
                    if (localization['approved_version_id'] if localization else None)!=approved_id:
                        raise EditError('conflict','Approved delivery changed while preparing its archive')
        output.seek(0)
        return output,folder+'_graphics_'+selected_locale+'.zip',manifest
    except BaseException:
        output.close()
        raise
