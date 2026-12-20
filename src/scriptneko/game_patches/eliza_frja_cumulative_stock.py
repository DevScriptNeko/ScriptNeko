# SPDX-License-Identifier: GPL-3.0-only
"""Exact four-carrier stock-relative installer writer for the Eliza FR/JA recipes."""

from hashlib import sha256
from io import BytesIO
import json

from scriptneko.game_patches import delta, short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec


STORY,UI,PNG = 'Content/script.csv','Content/strings.csv','Content/icon.png'
TEX = 'Content/Packed/textures/phone/proxy_scrollbar.tex'
PINS = {
    STORY:{'size':3388466,'sha256':'88bfb2cfff01359f5cdfa9a5b5be734beebef33b7b95d685c40f0991a02164d8'},
    UI:{'size':200820,'sha256':'17931ce508a69b827d528e4201c1f3b5e2f21a72d79ad3d847c18ffcb3d02dc2'},
    PNG:{'size':8134,'sha256':'8a6fa0f7bbcd870ca1617e7a9f49f7f45ef728f19713bbb39b282159ff25153d'},
    TEX:{'size':102,'sha256':'d4986ebfaab7c3f73701968bd6a29c6a63068a8d955c90367ccd775f01322aa7'},
}
IDENTITIES = {('profile_eliza_localized_fonts:windows-steam-716500-'+locale+'-cumulative-frja-story-ui-fonts','1.5.0'):locale
              for locale in ('fr','ja')}
PROFILES = {'fr':'b4b2d31510ebbe94dffe9565565edffff4981facd82652d4b56010327e9ec496',
            'ja':'f78d72949643294f63bc491b776dab4e3ebbeb14ddf16ad4d5fe9d477d2de0c0'}
SELECTED = {'fr':'b45784a83485780f34f6d2c11dcd182e52158325666452b8267cd5c686f67a8b',
            'ja':'f23ec725fface200e03b6cfdf5dcdb7a43fdad3a742b269ccc48c544c560252e'}
HELD_VOICE_PROFILES = {
    ('profile_eliza_held_voice:windows-steam-716500-fr-held-voice', '1.6.0'): ('fr', '0e5eaf1a9a0ef17da2d04456508e3f22d4d6f2233063c10f47632840e3d51339', 'd7628fc178b77ac9890099c37b9fda04231fb581c08189c65f3be8ecebac218f'),
    ('profile_eliza_held_voice:windows-steam-716500-ja-held-voice', '1.6.0'): ('ja', '5aef19292842300167de52b4f5b2311ed25f0ee55a00920b9b16fa6cdb3e4b41', 'fe18ef75c24b9850086f53a8668bb580ded971d8ff79058fd362191110c81684'),
}


def profile_contract(profile):
    key = profile.get('profile_id'), profile.get('version')
    if key in HELD_VOICE_PROFILES:
        return HELD_VOICE_PROFILES[key]
    locale = IDENTITIES.get(key)
    return (locale, PROFILES[locale], SELECTED[locale]) if locale else None


TEXT_MAX_BYTES = 8*1024**2


def require(condition,code='invalid_outputs'):
    if not condition:
        raise PatchError(code)


def digest(raw):
    return {'size':len(raw),'sha256':sha256(raw).hexdigest()}


def evidence(row):
    return {field:row[field] for field in ('size','sha256')}


def pin(definitions):
    encoded = json.dumps(definitions,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    return sha256(encoded).hexdigest()


def algorithm(name,original,after):
    if name not in PINS:
        require(original == after)
        return delta.ALGORITHM
    require(PINS[name] == original, 'source_changed')
    if original==after:
        return delta.ALGORITHM
    before_size,after_size = original['size'],after['size']
    if name in (STORY,UI):
        require(delta.BLOCK <= after_size <= TEXT_MAX_BYTES)
        return delta.ALGORITHM
    if before_size==after_size and 0<after_size<delta.BLOCK:
        return short_stock_delta.ALGORITHM
    require(short_resize_stock_delta.valid_sizes(before_size,after_size))
    return short_resize_stock_delta.ALGORITHM


def select_full_project(profile, plan, outputs, extras, locale, definition_pin):
    definitions = profile['sources']
    require(not extras and len(definitions) == 1900 and pin(definitions) == definition_pin)
    pinned = {entry['name']: entry['sha256'] for entry in definitions}
    original = {entry['name']: entry for entry in plan['files']}
    exported = {entry['name']: entry for entry in outputs}
    require(len(original) == len(exported) == len(plan['files']) == len(outputs) == len(pinned) == 1900
            and pinned.keys() == original.keys() == exported.keys() and PINS.keys() <= pinned.keys())
    for name, row in original.items():
        require(row['path'] == name and row['sha256'] == pinned[name], 'source_changed')
        if name in PINS:
            require(evidence(row) == PINS[name], 'source_changed')
        else:
            require(evidence(exported[name]) == evidence(row))
    return locale


def selected(profile,plan,outputs,extras):
    contract = profile_contract(profile)
    if contract is None:
        return None
    locale, definition_pin, selected_pin = contract
    if len(plan['files']) == 1900:
        return select_full_project(profile, plan, outputs, extras, locale, definition_pin)
    require(not extras and len(plan['files'])==len(outputs)==len(PINS))
    require({row['name'] for row in plan['files']}=={row['name'] for row in outputs}==PINS.keys())
    definitions = profile['sources']
    if len(definitions)==1900:
        require(pin(definitions)==definition_pin)
    else:
        require(len(definitions)==len(PINS) and pin(sorted(definitions,key=lambda row:row['name']))==selected_pin)
    for row in plan['files']:
        require(row['path']==row['name'] and evidence(row)==PINS[row['name']],'source_changed')
    return locale


def needs_resize(plan,outputs):
    return any(algorithm(row['name'],evidence(row),evidence(outputs[row['name']]))==short_resize_stock_delta.ALGORITHM
               for row in plan['files'])


def text_spans(name,before,after,locale,csv_codec=None):
    from plugins.vn_zachtronics_text.csv_wire import rows
    from plugins.vn_zachtronics_text.eliza_cumulative_frja import ElizaCumulativeStory, ElizaCumulativeUi, VARIANT

    codec = ElizaCumulativeStory() if name==STORY else ElizaCumulativeUi()
    config = {'variant':VARIANT,'locale':locale}
    if csv_codec is not None:
        codec, config = csv_codec
    old,new = (codec.parse(raw,config) for raw in (before,after))
    pairs = tuple(zip(old.units,new.units,strict=True))
    require(all((left.key,left.speaker)==(right.key,right.speaker) for left,right in pairs))
    changes = {left.key:right.source for left,right in pairs if left.source!=right.source}
    require(bool(changes) and codec.render(old,changes,config)==after)
    old_text,new_text = (raw.decode('utf-8') for raw in (before,after))
    old_cursor = new_cursor = old_byte = new_byte = 0
    spans = []
    for (number,baseline),(other,updated) in zip(rows(old_text),rows(new_text),strict=True):
        require(number==other)
        for stock,revised in zip(baseline,updated,strict=True):
            if stock.value==revised.value:
                continue
            copied = old_text[old_cursor:stock.start].encode('utf-8')
            require(copied==new_text[new_cursor:revised.start].encode('utf-8'))
            if copied:
                spans.append((old_byte,new_byte,len(copied)))
            old_byte += len(copied)+len(old_text[stock.start:stock.end].encode('utf-8'))
            new_byte += len(copied)+len(new_text[revised.start:revised.end].encode('utf-8'))
            old_cursor,new_cursor = stock.end,revised.end
    tail = old_text[old_cursor:].encode('utf-8')
    require(tail==new_text[new_cursor:].encode('utf-8') and old_byte+len(tail)==len(before) and new_byte+len(tail)==len(after))
    if tail:
        spans.append((old_byte,new_byte,len(tail)))
    return spans


def validate_image(name,before,after):
    if name==TEX:
        from plugins.vn_zachtronics_text.texture import Tex1002, CONFIG

        codec,config = Tex1002(),CONFIG
    else:
        codec,config = RasterImageCodec('resource_loose_raster:raster'),{'format':'png'}
    original,revised = (codec.decode(raw,config) for raw in (before,after))
    require(tuple((f.frame_id,f.width,f.height) for f in original.frames)==
            tuple((f.frame_id,f.width,f.height) for f in revised.frames))
    require(codec.encode(original,{frame.frame_id:frame.png for frame in revised.frames},config)==after)


def write(item,original,target,destination,locale,checkpoint,*,csv_codec=None):
    name = item['name']
    require(name==item['path'] and name in PINS)
    old,new = item['original'],item['output']
    transport = algorithm(name,old,new)
    require(transport==item['payload']['algorithm'] and old!=new)
    require(original.seek(0,2)==old['size'] and target.seek(0,2)==new['size'])
    before,after = exact(original,0,old['size']),exact(target,0,new['size'])
    require(digest(before)==old,'source_changed')
    require(digest(after)==new,'output_changed')
    try:
        if name in (STORY,UI):
            copies = text_spans(name,before,after,locale,csv_codec)
            return encode(BytesIO(before),BytesIO(after),destination,len(before),len(after),copies,checkpoint)
        validate_image(name,before,after)
    except (FormatError,GameAssetError,ValueError) as error:
        raise PatchError('invalid_outputs') from error
    codec = short_resize_stock_delta if transport==short_resize_stock_delta.ALGORITHM else short_stock_delta
    checkpoint()
    wire = codec.encode(before,after)
    require(destination.write(wire)==len(wire))
    return {'original_sha256':old['sha256'],'output_sha256':new['sha256'],
            'stock_copy_bytes':0,'stock_xor_bytes':new['size'],'literal_bytes':0}
