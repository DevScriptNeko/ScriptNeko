# SPDX-License-Identifier: GPL-3.0-only
"""One exact nirvanA lighting DDS pilot with stock-dependent patch transport."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_nosleep_hdr import upload_bytes
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError


from scriptneko.game_assets.plugins import _scope

FAMILY = 'profile_somnium2_native_assets'
PROFILE = (FAMILY+':en-native-lighting-hdr-v3','1.2.0')
BUNDLE = 'scene-m00_06_assets_all_be5ee91dd94ec3e3af6d0cc27fc4c8c3.bundle'
NAME = 'AI_TheSomniumFiles2_Data/StreamingAssets/aa/StandaloneWindows64/'+BUNDLE
STOCK = {'size':297305,'sha256':'66fcec8a0d543cd75376d54a761342e19a4d1445f09008e8d1a3c94062998dc6'}
DESCRIPTOR_PIN = '1d88a2f7f56822ba3c670a33e6eb12bc50fd92940b7d0cbda6361826086b575c'
PROVIDER = 'vn_unity_container'
CODEC = PROVIDER+':somnium2-lighting-hdr'
DDS_HEADER_SIZE = 148
BODY = 1398128
KEY = 7961301242917694722
CAP = 16*1024**2
PREFIX = 'scriptneko-nirvana-lighting-bc6h'
UPLOAD = f'{PREFIX}/lighting-{KEY}.dds'
RANGES = 'nirvana_lighting_copy_ranges'


def require(valid,message,code='invalid'):
    if not valid:
        raise GameAssetError(code,message)


def selection(plan,extras,lookup):
    scope = [row for row in extras if row['path'].partition('/')[0].casefold()==PREFIX]
    if not scope:
        return None
    profile = lookup()
    require((profile.get('profile_id'),profile.get('version'))==PROFILE,
            'Prepared lighting DDS requires the exact nirvanA lighting recipe','lineage')
    require(len(scope)==1 and scope[0]['path']==UPLOAD and scope[0]['size']==DDS_HEADER_SIZE+BODY,
            'The prepared lighting DDS has a wrong path, count or size')
    witness = [row for row in plan['files'] if row['name']==row['path']==NAME]
    require(len(witness)==1 and {field:witness[0][field] for field in STOCK}==STOCK,
            'The exact original nirvanA lighting archive must be captured','lineage')
    return scope[0]


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,room,check):
    selected = selection(plan,extras,lambda:profile)
    if selected is None:
        yield outputs,extras
        return
    captured = [row for row in outputs if row['name']==NAME]
    require(len(captured)==1 and NAME in originals,'The lighting archive is not captured','lineage')
    base, = captured
    require({key:base[key] for key in STOCK}==STOCK,
            'Edit PNG in a different bundle when preparing a lighting DDS','conflict')
    incoming = upload_bytes(selected,check)
    source,existing = Path(originals[NAME]),Path(base['path'])
    with (TemporaryDirectory(dir=room,prefix='nirvana-lighting-') as temporary,
          open_readonly(source.parent,source.name,prevent_changes=True,writable_parents=True) as stock,
          open_readonly(existing.parent,existing.name,prevent_changes=True,writable_parents=True) as native,
          runtime.plugins.operation(PROVIDER,invocation=_scope()) as plugin):
        require(hash_stream(stock,CAP,check)==hash_stream(native,CAP,check)==STOCK,
                'The original lighting archive changed','source_changed')
        codec = plugin.archive_codecs.get(CODEC)
        require(codec is not None and codec.version=='1.0.0', 'Lighting provider version differs','lineage')
        path = Path(temporary)/'lighting.bundle'
        with path.open('x+b') as output:
            ranges = codec.merge_lighting_dds(stock,output,incoming,check)
            output.seek(0)
            exact = hash_stream(output,CAP,check)
        updated = {key:value for key,value in base.items() if key not in ('copy_ranges','residual_blocks')}
        updated.update(path=path,**{RANGES:ranges},**exact)
        yield [updated if row is base else row for row in outputs],[row for row in extras if row is not selected]


@contextmanager
def after(previous,runtime,profile,plan,outputs,originals,extras,room,check):
    with previous(runtime,profile,plan,outputs,originals,extras,room,check) as (native,pending):
        with prepare(runtime,profile,plan,native,originals,pending,room,check) as result:
            yield result


def delta(profile,item,record,stock,target,output,checkpoint,progress):
    require((profile.get('profile_id'),profile.get('version'))==PROFILE
            and item['name']==item['path']==NAME and item['original']==STOCK,
            'Prepared lighting C/X delta schedule differs','lineage')
    result = encode(stock,target,output,STOCK['size'],item['output']['size'],record[RANGES],checkpoint)
    require(result['literal_bytes']==0,'Prepared lighting requires stock-dependent transport')
    progress(item['output']['size'])
    return result
