# SPDX-License-Identifier: GPL-3.0-only
"""Admit prepared fixed-extent AVC for the verified English Psychedelica ending slots."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_future_radio_opening import same_ranges
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import checked_copy, require, trace, trusted_tools
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError


PREFIX = 'scriptneko-psychedelica-ending'
UPLOAD = PREFIX+'/ending1.mp4'
TABLE = Path(__file__).with_name('psychedelica_ending_slots.json')
TABLE_PIN = '11ca52e80db0b4e60b7737e50bd0fa3f59ad183e491e5a9e503a84b7b6b2d669'
PROFILE_IDS = {
    'profile_psychedelica_black_butterfly_localization:windows-steam-865820-english-prepared-ending': '865820',
    'profile_psychedelica_ashen_hawk_localization:windows-steam-865830-english-prepared-ending': '865830',
}
STOCK_NAMES = {'data/movie/end1.movie','data/eng/movie/end1.movie'}


def slot(profile):
    identity = profile.get('profile_id')
    app_id = PROFILE_IDS.get(identity)
    if app_id is None or profile.get('version')!='2.1.0':
        return None
    contents = TABLE.read_bytes()
    require(len(contents)<32*1024 and sha256(contents).hexdigest()==TABLE_PIN,
            'Psychedelica ending sample catalogue differs from its reviewed version','lineage')
    record = json.loads(contents)['movies'][app_id]
    require(record['profile_id']==identity and record['version']=='2.1.0' and record['locale']=='en',
            'Psychedelica ending source does not match this recipe','lineage')
    return record


def select(plan, uploads, lookup):
    offers = [upload for upload in uploads if upload['path'].partition('/')[0].casefold()==PREFIX]
    raw_files = {upload['path'].casefold() for upload in uploads} & STOCK_NAMES
    if not (offers or raw_files):
        return None
    record = slot(lookup())
    if record:
        require(record['name'].casefold() not in raw_files,
                'Use the prepared ending slot to replace the captured Psychedelica movie','conflict')
    if not offers:
        return None
    require(record is not None, 'Select the English Psychedelica recipe with a prepared ending','lineage')
    require(len(offers)==1 and offers[0]['path']==UPLOAD,'Choose the unique qualified prepared ending upload')
    offered = offers[0]
    captured = {row['name']:row for row in plan['files'] if row['name']==row['path']}.get(record['name'],{})
    require((captured.get('size'),captured.get('sha256'))==(record['size'],record['stock_sha256']),
            'Capture the exact installed Psychedelica ending before editing it','lineage')
    require(offered['size']==record['size'],'The prepared ending must retain the original file size','limit')
    return offered,record


def decode_frames(tool, movie, trace_file, record, checkpoint):
    args = ('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file','-f','mov',
            '-threads','2','-copyts','-i',movie,'-map','0:v:0','-an','-fps_mode','passthrough',
            '-enc_time_base:v','demux','-threads:v','1','-pix_fmt','yuv420p','-c:v','rawvideo',
            '-f','framehash','-hash','sha256','-')
    raw = trace(tool,args,trace_file,checkpoint,maximum=2*1024**2)
    width,height = record['width'],record['height']
    header = set(line for line in raw.splitlines() if line.startswith(b'#'))
    require(f'#dimensions 0: {width}x{height}'.encode() in header
            and f"#tb 0: {record['timebase']}".encode() in header,
            'Unexpected Psychedelica ending frame geometry or timestamps')
    rows = [tuple(cell.strip() for cell in row.split(b',')) for row in raw.splitlines() if not row.startswith(b'#')]
    expected_size = str(width*height*3//2).encode()
    require(len(rows)==record['frames'] and all(len(row)==6 and row[0]==b'0' and row[4]==expected_size
            and len(row[5])==64 for row in rows),'Could not read the Psychedelica ending frame table')
    return rows


def validate(original, target, tool, record, room, checkpoint):
    try:
        same_ranges(original,target,record,checkpoint)
    except GameAssetError as error:
        raise GameAssetError(error.code,'Prepared Psychedelica ending violates the native sample extents') from error
    source = decode_frames(tool,original,room/'original-frames.txt',record,checkpoint)
    edited = decode_frames(tool,target,room/'prepared-frames.txt',record,checkpoint)
    first,stop = record['first'],record['stop']
    require(source[:first]==edited[:first] and source[stop:]==edited[stop:],
            'Prepared Psychedelica ending changes decoded frames outside the qualified group')
    require(all(a[:-1]==b[:-1] for a,b in zip(source[first:stop],edited[first:stop],strict=True))
            and source[first:stop]!=edited[first:stop],
            'Prepared Psychedelica ending must change the picture and preserve the original frame timing')


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,checkpoint):
    chosen = select(plan,extras,lambda:profile)
    if chosen is None:
        yield outputs,extras
        return
    upload,record = chosen
    name = record['name']
    stock, = (row for row in outputs if row['name']==name)
    require((stock.get('size'),stock.get('sha256'))==(record['size'],record['stock_sha256']),
            'Prepared Psychedelica ending conflicts with a changed native output','conflict')
    with TemporaryDirectory(dir=scratch,prefix='sn-psychedelica-ending-') as name_, trusted_tools(checkpoint) as (tool,_):
        room = Path(name_)
        prepared = room/'verified.movie'
        evidence = {key:upload[key] for key in ('sha256','size')}
        checked_copy(upload['source'],prepared,evidence,record['size'],checkpoint,code='upload_changed')
        validate(Path(originals[name]),prepared,tool,record,room,checkpoint)
        yield [stock|evidence|{'path':prepared} if row is stock else row for row in outputs], [row for row in extras if row is not upload]


def matches(profile,item):
    record = slot(profile)
    if record is None or item['name']!=record['name']:
        return False
    if item['name']!=item['path'] or item['original']!={'size':record['size'],'sha256':record['stock_sha256']}:
        raise PatchError('invalid_outputs')
    return True


def write(profile,item,original,target,output,checkpoint):
    record = slot(profile)
    if record is None or item['original']['size']!=item['output']['size']:
        raise PatchError('invalid_outputs')
    proof = encode(original,target,output,record['size'],record['ranges'],checkpoint)
    if proof['original_sha256']!=record['stock_sha256'] or proof['output_sha256']!=item['output']['sha256']:
        raise PatchError('source_changed')
    return proof
