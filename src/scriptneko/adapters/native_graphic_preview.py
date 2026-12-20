# SPDX-License-Identifier: GPL-3.0-only
"""Receipt-backed native preview resolved from the current project import."""

from dataclasses import asdict
from io import BytesIO
import json
from time import time
from uuid import uuid4

from flask import Blueprint, Response, jsonify, request
from scriptneko.adapters.http.project_graphics import MAX_COMMAND_BYTES, authorized, command
from scriptneko.services.edits import EditError
from scriptneko.sdk import GameAssetError
from scriptneko.game_assets.contracts import profile_from_dict
from scriptneko.game_assets.packages import selected_containers, source_files
from scriptneko.game_assets.workspace import _file_digest, _inspect_container, _original_streams, _path, _read_container

from scriptneko.game_assets.native_preview_receipts import (Accepted, Pending, PreviewFacts, Requested, Source, accept, canonical,
                                     cfg_digest, digest, pixel_digest, prepare)


def checked(condition, message, code='conflict'):
    if not condition:
        raise EditError(code,message)


def pending_from(value):
    return Pending(Source(**value['source']),value['actor_id'],value['snapshot_sha256'],
                   tuple(Requested(**item) for item in value['requested']),
                   tuple(PreviewFacts(**item) for item in value['frames']),value['native_candidate_sha256'])


class NativePreviews:
    """Resolve each already-authorized request from its database project ID."""

    def __init__(self, runtime, codec_pin, clock=time, ttl=24*60*60):
        self.runtime = runtime
        self.codec_pin = codec_pin
        self.clock = clock
        self.ttl = ttl

    def for_graphic(self, actor, project_id, graphic_id):
        runtime = self.runtime
        runtime.project_graphics.authorize_resource(actor,project_id,graphic_id,'edit')
        with runtime.project_work() as work:
            project = work.projects.get(project_id)
        checked(project is not None and project.metadata.get('_game_assets_import'),
                'Native graphic source not found','not_found')
        _,import_id,workspace,publication = runtime.game_asset_exports._bound_source(project)
        image = next((path for path, link in publication['images'].items() if link['graphic_id']==graphic_id),None)
        asset = next((asset for asset in workspace.manifest['assets'] if asset['kind']=='image'
                      and any(frame['image_path']==image for frame in asset['frames'])),None)
        checked(asset is not None,'Native graphic source not found','not_found')
        ref = asset['codec']
        pin = self.codec_pin(workspace,ref)
        checked(type(pin) is str and len(pin)==64,'Native graphic preview capability unavailable','not_found')
        return NativePreviewImport(self,project_id,import_id,workspace,publication,asset,pin)

    @staticmethod
    def prune(work, now):
        return work.connection.execute('''DELETE FROM native_graphic_preview_jobs
            WHERE receipt IS NULL AND (expires_at<=? OR actor_id IS NULL)''',(now,)).rowcount

    def cleanup(self):
        with self.runtime.project_graphics.work(write=True) as work:
            removed = self.prune(work,int(self.clock()))
            work.commit()
            return removed


class NativePreviewImport:
    """Snapshot and immutable image evidence for one authorized import and asset."""

    def __init__(self,owner,project_id,import_id,workspace,publication,asset,encoder_sha):
        self.owner = owner
        self.runtime = owner.runtime
        self.project_id,self.import_id = project_id,import_id
        self.workspace,self.publication,self.asset = workspace,publication,asset
        self.encoder_sha = encoder_sha
        self.assets = {asset['asset_id']:asset}
        self.frame_for_graphic = {publication['images'][frame['image_path']]['graphic_id']:(asset,frame)
                                  for frame in asset['frames']}

    def original_image(self, asset):
        workspace = self.workspace
        origins = {source['name']:source for source in workspace.manifest['sources']}
        profile = profile_from_dict(workspace.manifest['profile'])
        spec = next((item for item in selected_containers(profile,tuple(origins)) if item.name==asset['source_name']),None)
        checked(spec is not None,'Native source container disappeared')
        for source in source_files(spec):
            origin = origins[source.name]
            checked(_file_digest(_path(workspace.root,origin['original_path']),None)==(origin['sha256'],origin['size']),
                    'Stored native source archive changed')
        registry = self.runtime.game_assets
        with _original_streams(workspace.root,origins,spec) as streams:
            context = workspace.native_context
            index = _inspect_container(registry,spec,streams,context=context)
            member = next((row for row in index.members if row.key==asset['member_key']),None)
            checked(member is not None and member.name==asset['member_name'] and member.size==asset['native_size'],
                    'Native source member changed')
            output = BytesIO()
            _read_container(registry,spec,streams,index,member.key,output,context=context)
            raw = output.getvalue()
        checked(len(raw)==asset['native_size'] and digest(raw)==asset['native_sha256'],'Native source pixels changed')
        return raw

    def source(self,asset):
        codec = asset['codec']
        context = self.workspace.native_context
        return Source(self.project_id,self.import_id,asset['asset_id'],context.source_locale,context.target_locale,
                      asset['native_sha256'],codec['codec_id'],codec['version'],cfg_digest(codec['config']),self.encoder_sha)

    def snapshot(self,work,service,actor,pid,asset,selected):
        checked(pid==self.project_id,'Native preview import is not available in this project','not_found')
        service.authorize_in_work(work,actor,pid,'edit')
        project = work.connection.execute('SELECT metadata FROM projects WHERE id=?',(pid,)).fetchone()
        checked(project and json.loads(project['metadata']).get('_game_assets_import')==self.import_id,
                'Native project lineage changed')
        result = {}
        for frame in asset['frames']:
            name = frame['frame_id']
            link = self.publication['images'][frame['image_path']]
            gid = link['graphic_id']
            graphic = service._asset(work,pid,gid,active=True)
            localized = work.connection.execute('''SELECT revision,current_version_id,approved_version_id
                FROM project_graphic_localizations WHERE project_id=? AND graphic_id=? AND locale=?''',
                (pid,gid,self.workspace.native_context.target_locale)).fetchone()
            checked(graphic['current_source_version_id']==link['source_version_id'], 'Graphic original changed')
            approved = None
            if localized and localized['approved_version_id']:
                accepted = work.graphics.version(pid,gid,localized['approved_version_id'])
                checked(accepted['review_state']=='approved' and accepted['source_version_id']==link['source_version_id']
                        and accepted['blob_id'] is not None,'Approved tile source changed')
                approved = {key:accepted[key] for key in ('id','sha256')}
            version = None
            if name in selected:
                version = dict(work.graphics.version(pid,gid,selected[name]))
                checked(localized and localized['current_version_id']==version['id']
                        and version['kind']=='localized' and version['review_state']=='draft'
                        and version['source_version_id']==link['source_version_id']
                        and version['locale']==self.workspace.native_context.target_locale
                        and version['mime']=='image/png' and version['blob_id'] is not None,
                        'Requested version is no longer this native tile draft')
            result[name] = {'graphic_id':gid,'source_version':link['source_version_id'],'revision':graphic['revision'],
                            'localization':dict(localized) if localized else None,
                            'approved':approved,
                            'draft':None if version is None else {key:version[key] for key in ('id','sha256','size','blob_id')}}
        return result

    def approved_requests(self,work,pid,asset,state,new_selection):
        current = tuple(sorted((frame,row['approved']['id']) for frame,row in state.items() if row['approved']))
        if not current:
            return {},{}
        matches = []
        for row in work.connection.execute('''SELECT id,receipt FROM native_graphic_preview_jobs
            WHERE project_id=? AND import_id=? AND asset_id=? AND receipt IS NOT NULL''',(pid,self.import_id,asset['asset_id'])):
            value = json.loads(row['receipt'])
            versions = tuple(tuple(link) for link in value['version_ids'])
            if versions==current:
                matches.append((row['id'],pending_from(value['pending'])))
        checked(len(matches)==1,'Current approved tiles do not have one complete native preview receipt')
        receipt_id,earlier = matches[0]
        checked(earlier.source==self.source(asset),'Previously approved tiles use a different native source')
        requests = {item.frame_id:item for item in earlier.requested}
        facts = {item.frame_id:item.preview_pixels_sha256 for item in earlier.frames}
        retained = {key:version for key,version in current if key not in new_selection}
        raw = {}
        for frame in retained:
            blob = work.connection.execute('SELECT requested FROM native_graphic_preview_frames WHERE job_id=? AND frame=?',
                                           (receipt_id,frame)).fetchone()
            checked(blob is not None,'Previously approved tile input is missing')
            data = bytes(blob['requested'])
            checked(digest(data)==requests[frame].png_sha256,'Previously approved tile input changed')
            raw[frame] = data
        return raw,{frame:(version,facts[frame]) for frame,version in retained.items()}

    def prepare_job(self,service,actor,pid,gid,body):
        checked(pid==self.project_id and gid in self.frame_for_graphic,'Native preview source not found','not_found')
        checked(set(body)=={'drafts'} and type(body['drafts']) is dict and 1<=len(body['drafts'])<=16,
                'Choose current native image drafts','invalid')
        asset,anchor = self.frame_for_graphic[gid]
        selected = body['drafts']
        checked(anchor['frame_id'] in selected and set(selected)<={frame['frame_id'] for frame in asset['frames']}
                and all(type(v) is str and len(v)==32 for v in selected.values()),'Invalid native document selection','invalid')
        with service.work() as work:
            state = self.snapshot(work,service,actor,pid,asset,selected)
            blobs,carry = self.approved_requests(work,pid,asset,state,selected)
            for frame in selected:
                draft = state[frame]['draft']
                blob = work.connection.execute('SELECT content FROM project_graphic_blobs WHERE project_id=? AND id=?',
                                               (pid,draft['blob_id'])).fetchone()
                checked(blob is not None,'Draft pixels were removed')
                raw = bytes(blob['content'])
                checked(len(raw)==draft['size'] and digest(raw)==draft['sha256'],'Draft pixels changed')
                blobs[frame] = raw
        ref = asset['codec']
        reg = self.runtime.game_assets
        decode = lambda content:reg.decode(ref['codec_id'],content,ref['config'],version=ref['version'])
        document = decode(self.original_image(asset))
        pending, previews = prepare(self.source(asset),actor.user_id,digest(canonical(state)),document,
                                    tuple(sorted(blobs.items())),{name:(state[name]['source_version'],
                                        selected[name] if name in selected else carry[name][0]) for name in blobs},
                                    lambda doc,images:reg.encode(doc,images,ref['config'],version=ref['version']),decode)
        facts = {row.frame_id:row.preview_pixels_sha256 for row in pending.frames}
        reuse = {name:version for name,(version,preview_digest) in carry.items() if facts[name]==preview_digest}
        ident = uuid4().hex
        pending_json = canonical(asdict(pending))
        selection_json = canonical({'new':selected,'reuse':reuse})
        weight = sum(len(blobs[key])+len(previews[key]) for key in blobs)
        with service.work(write=True) as work:
            now = int(self.owner.clock())
            checked(digest(canonical(self.snapshot(work,service,actor,pid,asset,selected)))==pending.snapshot_sha256,
                    'Graphic changed before the native preview could be stored')
            self.owner.prune(work,now)
            existing = work.connection.execute('''SELECT id FROM native_graphic_preview_jobs
                WHERE project_id=? AND import_id=? AND actor_id=? AND graphic_id=? AND
                      receipt IS NULL AND pending=? AND selected=?''',
                (pid,self.import_id,actor.user_id,gid,pending_json,selection_json)).fetchone()
            if existing:
                ident = existing['id']
            else:
                pending_projects, global_bytes, project_bytes = work.connection.execute('''SELECT
                    COUNT(DISTINCT CASE WHEN j.project_id=? AND j.actor_id=? THEN j.id END),
                    COALESCE(SUM(length(f.requested)+length(f.preview)),0),
                    COALESCE(SUM(CASE WHEN j.project_id=? THEN length(f.requested)+length(f.preview) ELSE 0 END),0)
                    FROM native_graphic_preview_jobs j JOIN native_graphic_preview_frames f ON f.job_id=j.id
                    WHERE j.receipt IS NULL''',(pid,actor.user_id,pid)).fetchone()
                checked(pending_projects<16 and global_bytes+weight<=1024**3 and project_bytes+weight<=256*1024**2,
                        'Native preview pending capacity reached','too_large')
                work.connection.execute('''INSERT INTO native_graphic_preview_jobs
                    (id,project_id,import_id,actor_id,graphic_id,asset_id,pending,selected,created_at,expires_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?)''',
                    (ident,pid,self.import_id,actor.user_id,gid,asset['asset_id'],pending_json,selection_json,now,now+self.owner.ttl))
                work.connection.executemany('INSERT INTO native_graphic_preview_frames VALUES (?,?,?,?)',
                                            [(ident,key,blobs[key],previews[key]) for key in blobs])
            work.commit()
        return {'id':ident,'frames':sorted(previews),'confirmation':pending.confirmation,'reusable_approvals':reuse}

    def capability(self,service,actor,pid,gid,version):
        checked(pid==self.project_id and gid in self.frame_for_graphic,
                'Native preview source not found','not_found')
        checked(type(version) is str and len(version)==32,'Invalid native draft','invalid')
        asset,anchor = self.frame_for_graphic[gid]
        frame = anchor['frame_id']
        with service.work() as work:
            self.snapshot(work,service,actor,pid,asset,{frame:version})
            for row in work.connection.execute('''SELECT * FROM native_graphic_preview_jobs
                    WHERE project_id=? AND import_id=? AND actor_id=? AND graphic_id=?
                      AND receipt IS NULL AND expires_at>? ORDER BY created_at DESC,id DESC''',
                    (pid,self.import_id,actor.user_id,gid,int(self.owner.clock()))):
                selected = json.loads(row['selected'])['new']
                if selected.get(frame)!=version:
                    continue
                pending = pending_from(json.loads(row['pending']))
                try:
                    fresh = self.snapshot(work,service,actor,pid,asset,selected)
                except EditError as error:
                    if error.code != 'conflict':
                        raise
                    continue
                if pending.source==self.source(asset) and digest(canonical(fresh))==pending.snapshot_sha256:
                    return {'frame':frame,'draft':version,'job':row['id']}
        return {'frame':frame,'draft':version,'job':None}

    def owned(self,work,actor,pid,gid,job):
        row = work.connection.execute('''SELECT * FROM native_graphic_preview_jobs
            WHERE id=? AND actor_id=? AND project_id=? AND import_id=? AND graphic_id=?''',
            (job,actor.user_id,pid,self.import_id,gid)).fetchone()
        checked(row is not None,'Native preview not found','not_found')
        checked(row['receipt'] is not None or row['expires_at']>int(self.owner.clock()),
                'Native preview expired','gone')
        return row

    def pending_job(self,work,service,actor,pid,gid,row):
        checked(pid==self.project_id and gid in self.frame_for_graphic,
                'Native preview source not found','not_found')
        asset,anchor = self.frame_for_graphic[gid]
        pending = pending_from(json.loads(row['pending']))
        checked(pending.source==self.source(asset),'Native preview source changed')
        selection = json.loads(row['selected'])
        if row['receipt'] is None:
            fresh = self.snapshot(work,service,actor,pid,asset,selection['new'])
            checked(digest(canonical(fresh))==pending.snapshot_sha256,'A selected native tile draft changed')
        return pending,selection,anchor

    def describe(self,service,actor,pid,gid,job):
        with service.work() as work:
            row = self.owned(work,actor,pid,gid,job)
            pending,selection,anchor = self.pending_job(work,service,actor,pid,gid,row)
            frame = anchor['frame_id']
            return {'id':job,'draft':selection['new'][frame],'anchor':frame,'confirmation':pending.confirmation,
                    'frames':[{'id':item.frame_id,'reused':item.frame_id in selection['reuse']} for item in pending.requested],
                    'result':None if row['receipt'] is None else json.loads(row['result'])}

    def accept_job(self,service,actor,pid,gid,job,body):
        checked(set(body)=={'confirm','confirmation','operation_id'} and body['confirm'] is True
                and type(body['operation_id']) is str and len(body['operation_id'])==32,
                'Confirm the displayed game-compatible version','confirmation')
        with service.work() as work:
            row = self.owned(work,actor,pid,gid,job)
            pending = pending_from(json.loads(row['pending']))
            checked(body['confirmation']==pending.confirmation,'Preview confirmation changed','confirmation')
            if row['receipt'] is not None:
                checked(row['operation_id']==body['operation_id'],'Preview was already accepted under a different operation')
                return json.loads(row['result'])
            payloads = {item['frame']:item['preview'] for item in work.connection.execute(
                        'SELECT frame,preview FROM native_graphic_preview_frames WHERE job_id=?',(job,))}
        prepared = {frame:service.images.prepare(BytesIO(png),'game-compatible.png') for frame,png in payloads.items()}
        facts = {fact.frame_id:fact.preview_pixels_sha256 for fact in pending.frames}
        checked(all(pixel_digest(value['content'])[2]==facts[frame] for frame,value in prepared.items()),'Stored native preview changed')
        asset = self.assets[pending.source.asset_id]
        with service.work(write=True) as work:
            row = self.owned(work,actor,pid,gid,job)
            if row['receipt'] is not None:
                checked(row['operation_id']==body['operation_id'],'Preview was accepted concurrently under another operation')
                return json.loads(row['result'])
            selection = json.loads(row['selected'])
            selected,reuse = selection['new'],selection['reuse']
            state = self.snapshot(work,service,actor,pid,asset,selected)
            checked(digest(canonical(state))==pending.snapshot_sha256
                    and set(prepared)=={item.frame_id for item in pending.requested}
                    and all(state[key]['approved']['id']==version for key,version in reuse.items()),
                    'A selected native tile draft changed')
            versions = dict(reuse)
            for frame in sorted(prepared.keys()-reuse.keys()):
                fact = state[frame]
                upload = service.upload_version_prepared_in_work(work,actor,pid,fact['graphic_id'],{
                    'operation_id':digest(canonical([job,body['operation_id'],frame]))[:32],
                    'expected_revision':fact['revision'],'kind':'localized','locale':pending.source.target_locale,
                    'source_version_id':fact['source_version']},prepared[frame])
                versions[frame] = upload['version']['id']
            receipt = accept(pending,actor_id=actor.user_id,current_source=self.source(asset),current_snapshot_sha256=digest(canonical(state)),
                             confirmation=body['confirmation'],confirm=True,saved_versions=versions)
            result = {'versions':versions,'reused_approvals':reuse}
            work.connection.execute('UPDATE native_graphic_preview_jobs SET receipt=?,operation_id=?,result=? WHERE id=? AND receipt IS NULL',
                                    (canonical(asdict(receipt)),body['operation_id'],canonical(result),job))
            work.connection.execute('UPDATE native_graphic_preview_frames SET preview=NULL WHERE job_id=?',(job,))
            work.commit()
            return result

    def accepted_job(self,job):
        with self.runtime.project_graphics.work() as work:
            row = work.connection.execute('''SELECT receipt FROM native_graphic_preview_jobs
                WHERE id=? AND project_id=? AND import_id=? AND asset_id=? AND receipt IS NOT NULL''',
                (job,self.project_id,self.import_id,self.asset['asset_id'])).fetchone()
            checked(row is not None,'Native preview approval not found','not_found')
            val = json.loads(row['receipt'])
            receipt = Accepted(pending_from(val['pending']),tuple(tuple(x) for x in val['version_ids']))
            requests = tuple((r['frame'],bytes(r['requested'])) for r in work.connection.execute(
                             'SELECT frame,requested FROM native_graphic_preview_frames WHERE job_id=? ORDER BY frame',(job,)))
        return receipt,requests


def routes(jobs):
    bp = Blueprint('native_graphic_previews_v1',__name__,url_prefix='/api/v1/projects')

    @bp.before_request
    def bound_command():
        request.max_content_length = MAX_COMMAND_BYTES

    def no_store(body):
        result = jsonify(body)
        result.headers['Cache-Control'] = 'private, no-store'
        return result

    def scope(actor,project_id,graphic_id):
        try:
            return jobs.for_graphic(actor,project_id,graphic_id)
        except GameAssetError as error:
            raise EditError('not_found' if error.code=='not_found' else 'conflict',str(error)) from error
        except OSError as error:
            raise EditError('conflict','Stored native import is unavailable') from error

    @bp.get('/<project_id>/graphics/<graphic_id>/native-preview')
    @authorized(action='edit',query=('draft',))
    def capability(service,actor,project_id,graphic_id):
        return no_store(scope(actor,project_id,graphic_id).capability(service,actor,project_id,graphic_id,request.args.get('draft')))

    @bp.post('/<project_id>/graphics/<graphic_id>/native-preview')
    @authorized(action='edit')
    def start(service,actor,project_id,graphic_id):
        try:
            return no_store(scope(actor,project_id,graphic_id).prepare_job(service,actor,project_id,graphic_id,command()))
        except GameAssetError as error:
            raise EditError('conflict',str(error)) from error

    @bp.get('/<project_id>/graphics/<graphic_id>/native-preview/<job>/<frame>')
    @authorized(action='edit',query=('image',))
    def preview(service,actor,project_id,graphic_id,job,frame):
        bound = scope(actor,project_id,graphic_id)
        with service.work() as work:
            row = bound.owned(work,actor,project_id,graphic_id,job)
            pending,_,_ = bound.pending_job(work,service,actor,project_id,graphic_id,row)
            requested = request.args.get('image','preview')
            checked(requested in ('preview','requested'),'Native frame preview not found','not_found')
            result = work.connection.execute('SELECT requested,preview FROM native_graphic_preview_frames WHERE job_id=? AND frame=?',(job,frame)).fetchone()
            checked(result is not None and result[requested] is not None,'Native frame preview not found','not_found')
            value = result[requested]
            expected = next((item for item in (pending.frames if requested=='preview' else pending.requested)
                             if item.frame_id==frame),None)
            checked(expected is not None,'Native frame preview not found','not_found')
            observed = pixel_digest(value)[2] if requested=='preview' else digest(value)
            checked(observed==(expected.preview_pixels_sha256 if requested=='preview' else expected.png_sha256),
                    'Stored native preview changed')
            return Response(value,mimetype='image/png',headers={'Cache-Control':'private, no-store'})

    @bp.get('/<project_id>/graphics/<graphic_id>/native-preview/<job>')
    @authorized(action='edit')
    def describe(service,actor,project_id,graphic_id,job):
        return no_store(scope(actor,project_id,graphic_id).describe(service,actor,project_id,graphic_id,job))

    @bp.post('/<project_id>/graphics/<graphic_id>/native-preview/<job>/accept')
    @authorized(action='edit')
    def approve(service,actor,project_id,graphic_id,job):
        try:
            return no_store(scope(actor,project_id,graphic_id).accept_job(service,actor,project_id,graphic_id,job,command()))
        except GameAssetError as error:
            raise EditError('conflict',str(error)) from error

    return bp
