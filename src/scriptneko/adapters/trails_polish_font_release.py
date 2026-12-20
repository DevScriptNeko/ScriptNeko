# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary host route for the verified, locally supplied Trails glyph pair."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import fpac_stock_delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream



PROFILE=('profile_trails_sky_1st_polish_font:steam-26315989-en-local-ofl-font-pair','1.0.0')
FOLDER='scriptneko-trails-polish'
FONT=FOLDER+'/NotoSans.ttf'
LICENSE=FOLDER+'/OFL.txt'
TABLE='pac/steam/asset_common_font.pac'
ATLAS='pac/steam/image.pac'
AUTH={
    FONT:('bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d',5*1024**2),
    LICENSE:('cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a',16*1024),
}
STOCK={
    TABLE:{'size':181437,'sha256':'001fcb6922c7d9acf2f8d6941bf9d7a820f8ec542e1dafa0e1785ac2a499860d'},
    ATLAS:{'size':12882067606,'sha256':'48d5070e77d7f49ec950880212b002abd37a78a9339811cd347a12144063049b'},
}
RESULT={
    TABLE:{'size':181821,'sha256':'bb7c20a30abf0a4747e10d4610200fc0194fb7962318595da5e864e0856ecb2a'},
    ATLAS:{'size':12882067606,'sha256':'e2c5b9ce617e70748b22558ca58b1e5fc649fda54bf4ca85428a1cf61a68ecb1'},
}
MEMBERS={TABLE:'asset/common/font/font_0.fnt',ATLAS:'asset/dx11/image/font_0.dds'}
VERSIONED_LICENSE='trails_polish_font_ofl_notice'


def require(flag,message,code='invalid'):
    if not flag:
        raise GameAssetError(code,message)


def matches(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def select(plan,extras,profile_lookup):
    chosen=[row for row in extras if row['path'].partition('/')[0].casefold()==FOLDER]
    direct=any(row['path'].casefold() in STOCK for row in extras)
    if not chosen and not direct:
        return ()
    profile=profile_lookup()
    if matches(profile):
        require(not direct,'Submit the local OFL font and its notice instead of raw FPAC archives','conflict')
    if not chosen:
        return ()
    require(matches(profile),'Select the exact optional Trails Polish font recipe','lineage')
    require(len(chosen)==2 and {row['path'] for row in chosen}==set(AUTH),
            'Provide the paired Noto Sans font and its OFL notice')
    require(all(0<row['size']<=AUTH[row['path']][1] for row in chosen),'The local font input exceeds its budget','limit')
    for name,expected in STOCK.items():
        captured=[row for row in plan['files'] if row['name']==name or row['path'].casefold()==name]
        declared=[row for row in profile['sources'] if row['name']==name]
        require(len(captured)==len(declared)==1 and captured[0]['name']==captured[0]['path']==name
                and all(captured[0].get(k)==v for k,v in expected.items()) and declared[0]['sha256']==expected['sha256']
                and declared[0]['archive']['codec_id']=='vn_falcom_trails:plain'
                and declared[0]['rules']==[{'pattern':'*','kind':'passthrough','codec':None}],
                'Capture the exact native font pair as stock-only sources','lineage')
    return chosen


def local_font(room,chosen,check):
    contents={}
    for row in chosen:
        name=row['path']
        pin,limit=AUTH[name]
        require(row['sha256']==pin,'The font or license does not match the reviewed Noto Sans source')
        file=room/Path(name).name
        checked_copy(row['source'],file,{'size':row['size'],'sha256':pin},limit,check,code='upload_changed')
        contents[name]=file.read_bytes()
    return contents


def realize(original,output,member_name,edited,name,check):
    from plugins.vn_falcom_trails import plain_fpac_rebuild, wire_fpac

    with original.open('rb') as source,output.open('x+b') as target:
        pinned=STOCK[name]
        if name==TABLE:
            plain_fpac_rebuild.rebuild(source,target,pinned['size'],{member_name:edited})
        else:
            members,_,_=wire_fpac.directory(source,pinned['size'])
            member,=[row for row in members if row.name==member_name]
            require(member.length==len(edited),'The native DDS member must retain its size')
            source.seek(0)
            remaining=pinned['size']
            while remaining:
                check()
                data=source.read(min(8*1024**2,remaining))
                require(data,'The original FPAC was truncated','source_changed')
                target.write(data)
                remaining-=len(data)
            target.seek(member.offset)
            target.write(edited)
        target.seek(0)
        result=hash_stream(target,RESULT[name]['size'],check)
        require(result==RESULT[name],f'The prepared native font carrier differs from its verified edition: {name}')
        return result


@contextmanager
def after(previous,profile,plan,originals,scratch,check):
    with previous as (outputs,extras):
        chosen=select(plan,extras,lambda:profile)
        if not chosen:
            yield outputs,extras
            return
        if disk_usage(scratch).free<STOCK[ATLAS]['size']+2*1024**3:
            raise GameAssetError('limit','Insufficient space for the private Trails font archive')
        mutable={row['name']:row for row in outputs}
        for name,expected in STOCK.items():
            require(all(mutable.get(name, {}).get(k)==v for k,v in expected.items()),
                    'Another export replaced a stock glyph carrier','conflict')
        from PIL import ImageFont
        from .trails_polish_font_glyphs import candidate_pair

        with TemporaryDirectory(prefix='sn-trails-font-pair-',dir=scratch) as folder, ExitStack() as leases:
            room=Path(folder)
            inputs=local_font(room,chosen,check)
            font=ImageFont.truetype(BytesIO(inputs[FONT]),size=128)
            require(font.getname()[0]=='Noto Sans','The verified font family differs')
            for name in STOCK:
                root=Path(originals[name])
                fd=leases.enter_context(open_readonly(root.parent,root.name,prevent_changes=True,writable_parents=True))
                require(hash_stream(fd,STOCK[name]['size'],check)==STOCK[name],
                        'An exact stock font source changed','source_changed')
            check()
            try:
                generated_table, generated_atlas = candidate_pair(font, Path(originals[TABLE]), Path(originals[ATLAS]))
            except (ValueError, AssertionError, StopIteration, OSError):
                raise GameAssetError('invalid', 'The native font pair did not match its verified glyph layout') from None
            for name,source_bytes in ((TABLE,generated_table),(ATLAS,generated_atlas)):
                root=Path(originals[name])
                path=room/Path(name).name
                facts=realize(root,path,MEMBERS[name],source_bytes,name,check)
                mutable[name]={**mutable[name],**facts,'path':path}
            mutable[TABLE][VERSIONED_LICENSE]=inputs[LICENSE]
            yield list(mutable.values()),[row for row in extras if row not in chosen]


def applies(profile,item):
    return matches(profile) and item['name']==item['path'] and item['name'] in {*STOCK,
        'pac/steam/script_en.pac','pac/steam/table_en.pac','pac/steam/image_en.pac','pac/steam/misc.pac'}


def write(item,source,target,output,check):
    name=item['name']
    if name in STOCK and (item['original']!=STOCK[name] or item['output']!=RESULT[name]):
        raise PatchError('source_changed')
    facts=fpac_stock_delta.encode(source,target,output,item['original']['size'],item['output']['size'],check)
    if (facts['original_sha256']!=item['original']['sha256'] or facts['output_sha256']!=item['output']['sha256']
            or facts['literal_bytes']!=0):
        raise PatchError('invalid_outputs')
    return facts


def notices(profile,outputs,baseline):
    table,atlas=(outputs.get(name,{}) for name in (TABLE,ATLAS))
    license_text=table.get(VERSIONED_LICENSE)
    if license_text is None:
        if matches(profile) and any(row and row.get('sha256')!=STOCK[name]['sha256']
                                    for name,row in ((TABLE,table),(ATLAS,atlas))):
            raise PatchError('invalid_outputs')
        return baseline
    if (not matches(profile) or type(license_text) is not bytes or sha256(license_text).hexdigest()!=AUTH[LICENSE][0]
            or any(any(row.get(k)!=v for k,v in RESULT[name].items()) for name,row in ((TABLE,table),(ATLAS,atlas)))):
        raise PatchError('invalid_outputs')
    return baseline.rstrip()+'\n\nNoto Sans — SIL Open Font License 1.1\n\n'.encode('utf-8')+license_text
