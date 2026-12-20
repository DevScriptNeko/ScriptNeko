# SPDX-License-Identifier: GPL-3.0-only
"""Source-only contract for the exact two-picture Clockwork MPEG-1 logo option."""

from hashlib import sha256

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError


PROFILE=('profile_clockwork_ley_line_logo:windows-steam-620080-prepared-mpeg1-logo','1.0.0')
FOLDER='scriptneko-clockwork-logo'
UPLOAD=FOLDER+'/logo.mce'
FILM='movie/logo.mpg'
ALTERNATE='movie/logo.wmv'
MAGIC=b'SNMCE1\x00\x00'
PROOF_SHA='8fe144bfa88332dd57130ddfcbae29820c8d37ad286ead0db08e29c2112686ff'
SIZE=8_216_580
SIBLING_SIZE=2_581_883
PIN='092b6c1198b654badd98eeb9c1ec7f71878b6967db622d0bcdb6468e4f0c5064'
ALTERNATE_PIN='14464b5cf1011287adf4e7cbaeae148cd035a051517cb7441c102c5d3d6ae834'
BASELINES={FILM:(SIZE,PIN),ALTERNATE:(SIBLING_SIZE,ALTERNATE_PIN)}
FRAMES=(133,134)
ENVELOPE_SIZE=66_674
SPANS='clockwork_mpeg1_logo_ranges'
# Physical offsets from the SHA-256-pinned native proof above.
RANGES=(
    (4763160, 488),
    (4763678, 2018),
    (4765726, 2018),
    (4767774, 2018),
    (4769822, 2018),
    (4771870, 2018),
    (4773918, 2018),
    (4775966, 2018),
    (4778014, 2018),
    (4780062, 2018),
    (4782110, 2018),
    (4784158, 2018),
    (4786206, 2018),
    (4788254, 2018),
    (4790302, 2018),
    (4792350, 2018),
    (4794398, 2018),
    (4796446, 557),
    (4797003, 1461),
    (4798494, 2018),
    (4800542, 2018),
    (4802590, 2018),
    (4804638, 2018),
    (4806686, 2018),
    (4808734, 2018),
    (4810782, 2018),
    (4812830, 2018),
    (4814878, 2018),
    (4816926, 2018),
    (4818974, 2018),
    (4821022, 2018),
    (4823070, 2018),
    (4825118, 2018),
    (4827166, 2018),
    (4829214, 1602),
)


def require(ok,detail,code='invalid'):
    if not ok:
        raise GameAssetError(code,detail)


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def profile_data():
    return {'profile_id':PROFILE[0],'version':PROFILE[1],
            'name':'A Clockwork Ley-Line — prepared MPEG-1 logo pictures',
            'engine':'Loose MPEG-1 program stream','edition':'Windows Steam app 620080; exact local logo files',
            'source_locales':['en'],
            'description':'Manual standalone installer for two original logo MPEG pictures. Requires the exact MPEG '
                          'and its unchanged WMV playback companion.',
            'sources':[{'name':name,'sha256':pin,
                        'archive':{'codec_id':'resource_loose_raster:single-file','version':'1.0.0',
                                   'config':{'member_name':name.split('/')[-1]}},
                        'rules':[{'pattern':name.split('/')[-1],'kind':'passthrough'}]}
                       for name,(_,pin) in BASELINES.items()]}


def selects(plan,extras,lookup):
    related=[row for row in extras if row['path'].split('/',1)[0].casefold()==FOLDER]
    if not related:
        return None
    profile=lookup()
    require(matches(profile),'Choose the optional prepared Clockwork logo profile','lineage')
    require(len(related)==len(extras)==1 and related[0]['path']==UPLOAD,
            'Supply only the reviewed Clockwork logo picture envelope')
    require(type(related[0]['size']) is int and related[0]['size']==ENVELOPE_SIZE,
            'Clockwork logo envelope size differs from its fixed picture extents','limit')
    source={row['name']:row for row in plan['files']}
    declared={row['name']:row for row in profile['sources']}
    require(len(source)==len(plan['files'])==len(declared)==len(profile['sources'])==2
            and source.keys()==declared.keys()==BASELINES.keys(),
            'Capture both exact Clockwork logo sources','lineage')
    for name,(size,pin) in BASELINES.items():
        cap,definition=source[name],declared[name]
        require((cap['path'],cap['size'],cap['sha256'])==(name,size,pin) and definition['sha256']==pin
                and definition['archive']['codec_id']=='resource_loose_raster:single-file',
                'Capture both exact Clockwork logo sources','lineage')
    return related[0]


def assemble(stock,envelope,ranges):
    require(len(stock)==SIZE and sha256(stock).hexdigest()==PIN,'The exact Clockwork logo source changed','lineage')
    require(len(envelope)==ENVELOPE_SIZE and envelope.startswith(MAGIC),'Invalid Clockwork logo envelope')
    require(len(ranges)==35 and sum(width for _,width in ranges)+len(MAGIC)==len(envelope)
            and all(0<width and 0<=offset<=SIZE-width for offset,width in ranges)
            and all(left+width<=right for (left,width),(right,_) in zip(ranges,ranges[1:])),
            'Clockwork logo verified extents differ','lineage')
    raw=bytearray(stock)
    cursor=len(MAGIC)
    for start,length in ranges:
        raw[start:start+length]=envelope[cursor:cursor+length]
        cursor+=length
    require(raw!=stock,'The prepared Clockwork logo contains no visible edit')
    return raw


def validate_package(profile,files,by_name,extras,ranges):
    if not matches(profile):
        return
    rows={row['name']:row for row in files}
    if (extras or len(files)!=len(rows) or rows.keys()!=BASELINES.keys()
            or [row['name'] for row in files if row['payload'] is not None]!=[FILM]
            or tuple(by_name.get(FILM,{}).get(SPANS,()))!=ranges):
        raise PatchError('invalid_outputs')
    for name,(size,pin) in BASELINES.items():
        row=rows[name]
        if (row['path']!=name or row['original']!={'size':size,'sha256':pin}
                or row['output']['size']!=size or (name==ALTERNATE and row['output']!=row['original'])):
            raise PatchError('invalid_outputs')


def write_delta(item,stock,edited,destination,ranges,check):
    if (item['name']!=FILM or item['path']!=FILM or item['original']!={'size':SIZE,'sha256':PIN}
            or item['output']['size']!=SIZE):
        raise PatchError('invalid_outputs')
    result=encode(stock,edited,destination,SIZE,ranges,checkpoint=check)
    if result['original_sha256']!=PIN or result['literal_bytes']!=0:
        raise PatchError('invalid_outputs')
    return result
