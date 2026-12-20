# SPDX-License-Identifier: GPL-3.0-only
"""Detached host-side companion builder using the normal game patch envelope."""

import base64
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from scriptneko.game_patches import package_build as core
from scriptneko.game_patches.embedded import write_executable
from scriptneko.game_patches.reader import hash_stream, require, validate_manifest


def build(transport, runtime, pins, destination, *, plan, outputs, originals, profile, locale, branding,
          checkpoint=None,on_progress=None,extras=None,provider=None,**arguments):
    destination = Path(destination)
    require(destination.is_absolute() and not destination.exists() and not extras and not any(arguments.values()),'invalid_outputs')
    require((profile['profile_id'],profile['version'])==transport.PROFILE,'invalid_profile')
    normalized = core.normalize_branding(branding)
    material = dict(normalized)
    entries = {}
    for key in ('banner','icon'):
        value = normalized.get(key)
        if value:
            raw = base64.b64decode(value['data'],validate=True)
            name = f'assets/{key}.png'
            material[key] = dict(path=name,size=len(raw),sha256=sha256(raw).hexdigest())
            entries[name] = raw
    by_name = {row['name']:row for row in outputs}
    require(len(by_name)==len(outputs)==len(plan['files'])==len(transport.STOCK) and
            set(by_name)==set(originals)==set(transport.STOCK),'invalid_outputs')
    files = []
    for row in plan['files']:
        name = row['name']
        stock = {key:row[key] for key in ('size','sha256')}
        require(name==row['path'] and stock==transport.STOCK.get(name),'invalid_outputs')
        desired = {key:by_name[name][key] for key in ('size','sha256')}
        files.append(dict(name=name,path=name,original=stock,output=desired,payload=None))
    changed = sum(row['original']!=row['output'] for row in files)
    require(changed>0,'no_changes')
    seen = False
    success = False
    try:
        with TemporaryDirectory(prefix='.sn-oxenfree-author-',dir=destination.parent) as name:
            room = Path(name)
            if on_progress:
                on_progress({'phase':'delta','done':0,'total':sum(row['output']['size'] for row in files)})
            if provider is not None:
                from scriptneko.sdk import Cancellation, Invocation

                def cancelled():
                    if checkpoint:
                        checkpoint()
                    return False
                invocation = Invocation(surface='game_asset',readonly=True,cancellation=Cancellation(cancelled))
                with provider.operation(transport.PROVIDER,invocation=invocation) as plugin:
                    codec = plugin.package_codecs[transport.ID]
                    require(codec.version=='1.0.0' and codec.codec_id==transport.ID,'invalid_profile')
                    wire = transport.projection_for(files,originals,{key:row['path'] for key,row in by_name.items()},
                                                    locale,room,checkpoint,native_codec=codec)
            else:
                wire = transport.projection_for(files,originals,{key:row['path'] for key,row in by_name.items()},
                                                locale,room,checkpoint)
            manifest = dict(schema_version=1,runtime_version=transport.VERSION,release_id=uuid4().hex,
                            branding=material,locale=locale,profile=core._profile(profile),plan=plan,files=files,
                            projection=wire)
            transport.validate(manifest,validate_manifest)
            manifest_data = json.dumps(manifest,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=2).encode('utf-8')
            entries['patch.json'] = manifest_data
            members = {}
            for index,(relative,data) in enumerate(entries.items()):
                path = room/f'entry-{index}'
                path.write_bytes(data)
                members[relative] = path
            ico = None
            if 'assets/icon.png' in entries:
                from PIL import Image
                from scriptneko.game_patches.pe_icon import SIZES

                rendered = []
                with Image.open(BytesIO(entries['assets/icon.png'])) as custom:
                    for dimension in SIZES:
                        buffer = BytesIO()
                        with custom.resize((dimension,dimension),Image.Resampling.LANCZOS) as frame:
                            frame.save(buffer,'PNG')
                        rendered.append(buffer.getvalue())
                ico = tuple(rendered)
            embedded = room/'ScriptNekoPatcher.exe'
            binary = write_executable(runtime,members,embedded,expected_runtime=pins,checkpoint=checkpoint,
                                      **({'icon_images':ico} if ico is not None else {}))
            readme = core._readme(manifest,core._runtime_notice(runtime))
            with destination.open('xb') as output:
                seen = True
                with ZipFile(output,'w',compression=ZIP_STORED,allowZip64=True) as archive:
                    for entry, source in [('README.txt',BytesIO(readme)),(embedded.name,embedded.open('rb'))]:
                        info = ZipInfo(entry,date_time=(2026,1,1,0,0,0))
                        info.compress_type = ZIP_STORED
                        info.create_system = 3
                        info.external_attr = 0o100644 << 16
                        with source, archive.open(info,'w',force_zip64=True) as target:
                            hash = sha256()
                            while block := source.read(1024**2):
                                if checkpoint:
                                    checkpoint()
                                target.write(block)
                                hash.update(block)
                            if entry==embedded.name:
                                require(hash.hexdigest()==binary['sha256'],'output_changed')
                output.flush()
                os.fsync(output.fileno())
            with destination.open('rb') as signed:
                result = hash_stream(signed,checkpoint=checkpoint)
            success = True
            return result | dict(changed_files=changed, payload_size=len(json.dumps(wire,ensure_ascii=False).encode('utf-8')),
                                 runtime_version=transport.VERSION)
    finally:
        if seen and not success:
            destination.unlink(missing_ok=True)
