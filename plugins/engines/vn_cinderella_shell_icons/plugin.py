# SPDX-License-Identifier: GPL-3.0-only
"""Expose the six fixed icon resources in each verified Cinderella launcher."""

from collections.abc import Mapping
from hashlib import sha256
from struct import pack

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError


CODEC = 'vn_cinderella_shell_icons:fixed-ico-resources'
VARIANT = 'steam-windows-rgb-only-v1'
MEMBER = 'shell/launcher.ico'
CARRIERS = {
    'CinderellaPhenomenon.exe': (386048,
        'c02fd93f6a9ad7127d030c77d1528aaca120163b44d6e9fbabcc81222019b2dc',
        '07f59f524ab6d69c5fa52c62ec9c399d172662ea88dd9d8b8a92b57845caaa9b',
        (13712,14840,19104,28744,45680,113304)),
    'lib/windows-i686/CinderellaPhenomenon.exe': (387584,
        '79de0356c2d4ec9305bd76b036297918bf1da9de60b8851341992e264c3f9d6c',
        '38a70639bcebe13604f12c6aae06a638511cb6c34c9106ba154cb9b847941aa9',
        (15320,16448,20712,30352,47288,114912)),
}
GEOMETRY = ((16,1128),(32,4264),(48,9640),(64,16936),(128,67624),(256,270376))
HEADER_SIZE = 6 + 16*len(GEOMETRY)


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code,message)


def header():
    prefix = bytearray(pack('<HHH',0,1,len(GEOMETRY)))
    offset = HEADER_SIZE
    for width,length in GEOMETRY:
        prefix.extend(pack('<BBBBHHII',width%256,width%256,0,0,1,32,length,offset))
        offset += length
    return bytes(prefix),offset


PREFIX, ICON_SIZE = header()


def capture(source, size):
    source.seek(0)
    data = source.read(size+1)
    require(type(data) is bytes and len(data) == size,'limit','Unexpected Cinderella resource length')
    return data


def exact_layout(raw, carrier):
    size,_,masked,offsets = CARRIERS[carrier]
    require(len(raw) == size and raw[:2] == b'MZ','variant','Unexpected Cinderella launcher format')
    preserved = bytearray(raw)
    frames = []
    for start,(width,length) in zip(offsets,GEOMETRY,strict=True):
        frames.append(raw[start:start+length])
        pixels = start+40
        for channel in range(3):
            preserved[pixels+channel:pixels+4*width*width:4] = bytes(width*width)
    require(sha256(preserved).hexdigest() == masked,'metadata','Keep the original launcher layout, icon alpha and masks')
    return frames


class CinderellaShellIcons:
    api_version = 1
    can_write = True
    version = '1.0.0'
    codec_id = CODEC

    def validate_config(self, config):
        require(isinstance(config,Mapping) and set(config) == {'variant','carrier'}
                and config['variant'] == VARIANT and type(config['carrier']) is str and config['carrier'] in CARRIERS,
                'config','Select a qualified Cinderella Windows launcher')

    def snapshot(self, source, config):
        self.validate_config(config)
        carrier = config['carrier']
        raw = capture(source,CARRIERS[carrier][0])
        frames = exact_layout(raw,carrier)
        index = ArchiveIndex(self.codec_id,(ArchiveMember('icons',MEMBER,ICON_SIZE),),sha256(raw).digest())
        return index,raw,frames

    def inspect(self, source, config):
        return self.snapshot(source,config)[0]

    def read_member(self, source, index, key, output, config):
        observed,_,frames = self.snapshot(source,config)
        require(index == observed and source is not output,'snapshot','Cinderella launcher snapshot differs')
        index.member(key)
        data = PREFIX+b''.join(frames)
        require(output.write(data) == ICON_SIZE,'io','Could not write the complete icon')

    def rebuild(self, source, index, replacements, output, config):
        observed,original,_ = self.snapshot(source,config)
        require(index == observed and source is not output,'snapshot','Cinderella launcher snapshot differs')
        require(isinstance(replacements,Mapping) and set(replacements) <= {'icons'},'stream','Unexpected launcher member')
        native = original
        if replacements:
            stream = replacements['icons']
            require(stream is not source and stream is not output,'stream','Expected an independent icon replacement')
            icon = capture(stream,ICON_SIZE)
            require(icon.startswith(PREFIX),'geometry','Keep every icon size and frame position')
            carrier = config['carrier']
            result = bytearray(original)
            offset = HEADER_SIZE
            for start,(_,length) in zip(CARRIERS[carrier][3],GEOMETRY,strict=True):
                result[start:start+length] = icon[offset:offset+length]
                offset += length
            native = bytes(result)
            exact_layout(native,carrier)
        require(output.write(native) == len(native),'io','Could not write the complete launcher')


def setup(context):
    context.register_archive_codec(CinderellaShellIcons())
