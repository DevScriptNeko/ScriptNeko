# SPDX-License-Identifier: GPL-3.0-only
"""Bind the exact reviewed OXENFREE Map companion before building a release."""

from hashlib import sha256
from pathlib import Path

from scriptneko.game_library.paths import GameLibraryPathError, open_readonly

from .errors import PatchError
from .reader import hash_stream, require, strict_json


PROFILE = ('profile_oxenfree_map:windows-steam-388880-coordinated-map','1.0.0')
DIRECTORY = 'static/runtime/game-patcher/oxenfree-map-stock-v120'
BINDING = 'src/scriptneko/game_patches/oxenfree_map_runtime_binding.json'
SCOPE = 'steam-388880-exact-windows-english-coordinated-map-stock-only'
RUNTIME = '1.20.0'
EXE = 'ScriptNekoPatcher.exe'
SOURCE_ZIP = 'ScriptNekoPatcher-source.zip'
NOTICE = 'THIRD_PARTY_LICENSES.txt'


def selected(profile):
    if profile.get('profile_id')!=PROFILE[0]:
        return False
    require(profile.get('version')==PROFILE[1],'invalid_profile')
    return True


def resource(root):
    root = Path(root).resolve()
    directory = root/DIRECTORY
    error = 'runtime_unavailable'
    def bounded(name, maximum, base):
        with open_readonly(base,name,prevent_changes=True,writable_parents=True) as original:
            raw = original.read(maximum+1)
        require(0<len(raw)<=maximum,error)
        return raw
    try:
        binding_path = root/BINDING
        binding = strict_json(bounded(binding_path.name,16384,binding_path.parent))
        require(set(binding)=={'receipt_sha256','qualified_source_sha256','source_fingerprint','selector'} and
                binding['selector']==SCOPE,error)
        raw = bounded('runtime.json',16384,directory)
        require(sha256(raw).hexdigest()==binding['receipt_sha256'],error)
        receipt = strict_json(raw)
        require(receipt['schema_version']==1 and receipt['runtime_version']==RUNTIME and
                receipt['platform']=='windows-x86_64' and receipt['executable']==EXE and
                receipt['source_bundle']==SOURCE_ZIP and receipt['source_bundle_sha256']==binding['qualified_source_sha256'] and
                receipt['source_fingerprint']==binding['source_fingerprint'],error)
        for name,prefix,maximum in ((SOURCE_ZIP,'source_bundle_',8*1024**2),(NOTICE,'license_',2*1024**2),(EXE,'',100*1024**2)):
            claimed = {name:receipt[prefix+name] for name in ('size','sha256')}
            with open_readonly(directory,name,prevent_changes=True,writable_parents=True) as data:
                require(hash_stream(data,maximum)==claimed,error)
        return directory/EXE,{name:receipt[name] for name in ('size','sha256')}
    except (OSError,ValueError,TypeError,KeyError,GameLibraryPathError) as failure:
        raise PatchError(error) from failure


def build(destination, *, profile, oxenfree_map_provider=None, **options):
    from . import oxenfree_map_projection as transport
    from . import oxenfree_map_patch_author as author

    require(selected(profile) and oxenfree_map_provider is not None,'invalid_profile')
    executable,pins = resource(Path(__file__).resolve().parents[3])
    return author.build(transport,executable,pins,destination,profile=profile,provider=oxenfree_map_provider,**options)
