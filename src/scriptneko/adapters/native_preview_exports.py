# SPDX-License-Identifier: GPL-3.0-only
"""Bind native image compatibility evidence to the ordinary export snapshot."""

from dataclasses import asdict
import json
import os

from scriptneko.game_assets.native_preview_receipts import Accepted, Source, cfg_digest, restore_snapshot, seal_snapshot
from scriptneko.paths import within
from scriptneko.sdk import GameAssetError

from .native_graphic_preview import pending_from
from .native_preview_policy import requires_tokyo_short_png_preview


def _selected(workspace,state,replacements):
    versions = {frame['path']:frame['approved']['id'] for frame in state['images']
                if frame['path'] in replacements and frame['approved']}
    return {asset['asset_id']:(asset,tuple(sorted((frame['frame_id'],versions[frame['image_path']])
                for frame in asset['frames'] if frame['image_path'] in versions)))
            for asset in workspace.manifest['assets'] if asset['kind']=='image'
            and any(frame['image_path'] in versions for frame in asset['frames'])}


def _scope(previews,workspace,project_id,import_id,asset):
    ref = asset['codec']
    pin = previews.codec_pin(workspace,ref)
    if not pin:
        raise GameAssetError('image_preview_scope','Previously accepted native image codec is unavailable')
    context = workspace.native_context
    return Source(project_id,import_id,asset['asset_id'],context.source_locale,context.target_locale,
                  asset['native_sha256'],ref['codec_id'],ref['version'],cfg_digest(ref['config']),pin)


def freeze(previews,workspace,state,replacements,directory,project_id,import_id,guard):
    result = {}

    def save(key,png):
        guard()
        target = within(directory,'snapshot-files/native-preview-'+key+'.bin')
        pending = target.with_suffix('.pending')
        with pending.open('wb') as stream:
            stream.write(png)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending,target)

    for identity,(asset,approved) in _selected(workspace,state,replacements).items():
        guard()
        with previews.runtime.project_graphics.work() as work:
            match = None
            for row in work.connection.execute('''SELECT id,receipt FROM native_graphic_preview_jobs
                    WHERE project_id=? AND import_id=? AND asset_id=? AND receipt IS NOT NULL''',(project_id,import_id,identity)):
                payload = json.loads(row['receipt'])
                if tuple(tuple(pair) for pair in payload['version_ids'])!=approved:
                    continue
                candidate = Accepted(pending_from(payload['pending']),approved)
                if match is not None or candidate.pending.source!=_scope(previews,workspace,project_id,import_id,asset):
                    raise GameAssetError('image_preview_scope','Accepted native export selection has ambiguous or changed evidence')
                match = (row['id'],candidate)
            if match is None:
                if requires_tokyo_short_png_preview(workspace, asset['codec']):
                    raise GameAssetError('image_preview_scope', 'Prepare and accept the fixed-length PNG preview before export')
                continue
            requested = tuple((frame['frame'],bytes(frame['requested'])) for frame in work.connection.execute(
                'SELECT frame,requested FROM native_graphic_preview_frames WHERE job_id=? ORDER BY frame',(match[0],)))
        result[identity] = {'accepted':asdict(match[1]),
                            'spool':seal_snapshot(match[1],requested,approved_versions=approved,save=save)}
    return result


def restore(previews,workspace,state,replacements,preparations,directory,project_id,import_id):
    selected = _selected(workspace,state,replacements)
    if type(preparations) is not dict or set(preparations)-set(selected):
        raise GameAssetError('snapshot_changed','Native preview refers to an unselected graphic')
    if any(identity not in preparations and requires_tokyo_short_png_preview(workspace, asset['codec'])
           for identity, (asset, _approved) in selected.items()):
        raise GameAssetError('image_preview_scope', 'The accepted fixed-length PNG preview is missing')

    def read(key,size):
        with within(directory,'snapshot-files/native-preview-'+key+'.bin').open('rb') as stream:
            return stream.read(size+1)

    def deferred(receipt,spool,observed,approved):
        return lambda: restore_snapshot(spool,receipt,observed_source=observed,approved_versions=approved,read=read)

    result = {}
    for identity,record in preparations.items():
        asset,approved = selected[identity]
        try:
            value = record['accepted']
            receipt = Accepted(pending_from(value['pending']),tuple(tuple(row) for row in value['version_ids']))
            spool = record['spool']
        except (AttributeError,ValueError,KeyError,TypeError) as error:
            raise GameAssetError('snapshot_changed','Native preview snapshot metadata is invalid') from error
        observed = _scope(previews,workspace,project_id,import_id,asset)
        result[identity] = deferred(receipt,spool,observed,approved)
    return result
