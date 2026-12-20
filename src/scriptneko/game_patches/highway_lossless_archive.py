# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative RPA transport for Highway's editable static graphics."""

from io import BytesIO
from struct import unpack_from

from PIL import Image

from plugins.vn_renpy_container.archive import HEADER_SIZE, RPA3ArchiveCodec, VARIANT
from plugins.vn_renpy_container.jpeg_png import PNG, jpeg_metadata
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.reader import require


SOURCE = 'game/archive.rpa'
CONFIG = {'variant':VARIANT}
STOCK = (498260792,'32bf73962db399f27c92fa75d85b8832b9da4313e76a58f09773558cc226add5')


def png_metadata(raw):
    position = len(PNG)
    values = []
    while position + 12 <= len(raw):
        length, key = unpack_from('>I4s', raw, position)
        boundary = position + 12 + length
        require(boundary <= len(raw), 'output_changed')
        if key == b'snJm':
            values.append(raw[position + 8:boundary - 4])
        position = boundary
        if key == b'IEND':
            break
    require(position == len(raw), 'output_changed')
    return values


def scoped_copies(original, target, original_bytes, target_bytes, checkpoint):
    codec = RPA3ArchiveCodec()
    before, after = [codec.inspect(stream,CONFIG) for stream in (original,target)]
    require((before.state.size, after.state.size) == (original_bytes, target_bytes), 'output_changed')
    require(before.state.public_key == after.state.public_key, 'output_changed')
    require(len(before.members) == len(after.members) == 1032, 'output_changed')
    ending = original_bytes
    for source, output in zip(before.members,after.members,strict=True):
        checkpoint()
        require((source.key, source.name) == (output.key, output.name), 'output_changed')
        if source.state == output.state:
            continue
        require(output.name.endswith(('.jpg','.png')) and output.state.offset == ending and output.size > 0,
                'output_changed')
        ending += output.size
        old, new = BytesIO(), BytesIO()
        codec.read_member(original,before,source.key,old,CONFIG)
        codec.read_member(target,after,output.key,new,CONFIG)
        encoded = new.getvalue()
        require(encoded.startswith(PNG), 'output_changed')
        with Image.open(old) as stock, Image.open(new) as changed:
            changed.load()
            require(stock.size == changed.size and changed.format == 'PNG', 'output_changed')
            require(stock.format == ('JPEG' if source.name.endswith('.jpg') else 'PNG'), 'output_changed')
            if stock.format == 'JPEG':
                require('A' not in changed.mode and png_metadata(encoded) == [jpeg_metadata(old.getvalue())],
                        'output_changed')
    require(ending == after.state.index_offset and ending > original_bytes, 'output_changed')
    return ((HEADER_SIZE, HEADER_SIZE, original_bytes - HEADER_SIZE),)


def write(item,original,target,destination,checkpoint,progress):
    size, pin = STOCK
    actual = item['output']
    require(item['name']==item['path']==SOURCE and item['original']=={'size':size,'sha256':pin}, 'source_changed')
    copies = scoped_copies(original,target,size,actual['size'],checkpoint)
    result = encode(original,target,destination,size,actual['size'],copies,checkpoint)
    require(result['literal_bytes']==0 and (result['original_sha256'],result['output_sha256']) == (pin,actual['sha256']),
            'output_changed')
    progress(actual['size'])
    return result
