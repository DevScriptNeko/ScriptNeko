# SPDX-License-Identifier: GPL-3.0-only
"""Exact-size RGB(A)24/32 Unity stream, single mip, no CAB edits."""
from collections.abc import Mapping
from PIL import Image
from scriptneko.sdk import GameAssetError, ImageFrame, ImageDocument, encode_rgba_png, decode_png_rgba


def require(ok):
    if not ok:
        raise GameAssetError('image','Expected fixed Unity 2020.3.43f1 RGB(A) stream')


class Stream:
    api_version=1
    codec_id='resource_akai_stream:rgba'
    version='1.0.0'
    can_write=True

    def validate_config(self,config):
        require(isinstance(config,Mapping) and set(config)=={'width','height','channels'})
        w,h,c=config['width'],config['height'],config['channels']
        require(all(type(v) is int for v in (w,h,c)) and 1<=w<=8192 and 1<=h<=8192 and w*h<=16000000 and c in (3,4))

    def decode(self,raw,config):
        self.validate_config(config)
        w,h,c=config['width'],config['height'],config['channels']
        require(type(raw) is bytes and 0<=len(raw)-w*h*c<=15)
        mode='RGB' if c==3 else 'RGBA'
        with Image.frombytes(mode,(w,h),raw[:w*h*c],'raw',mode,0,-1) as image:
            frames=[]
            for y in range(0,h,1536):
                for x in range(0,w,1536):
                    crop=image.crop((x,y,min(w,x+1536),min(h,y+1536))).convert('RGBA')
                    png=encode_rgba_png(crop.width,crop.height,crop.tobytes())
                    frames.append(ImageFrame(f'{x}-{y}',png,crop.width,crop.height))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self,document,replacements,config):
        require(type(document) is ImageDocument and isinstance(replacements,Mapping))
        base=self.decode(document.raw,config)
        require(base==document and set(replacements)<={f.frame_id for f in base.frames})
        w,h,c=config['width'],config['height'],config['channels']
        buffer=bytearray(base.raw)
        for f in base.frames:
            if f.frame_id not in replacements:continue
            width,height,pixels=decode_png_rgba(replacements[f.frame_id])
            require((width,height)==(f.width,f.height))
            x,y=map(int,f.frame_id.split('-'))
            if c==3:
                require(pixels[3::4]==b'\xff'*(width*height))
                with Image.frombytes('RGBA',(width,height),pixels) as rgba:
                    pixels=rgba.convert('RGB').tobytes()
            stride=width*c
            for line in range(height):
                pos=((h-1-y-line)*w+x)*c
                buffer[pos:pos+stride]=pixels[line*stride:(line+1)*stride]
        return bytes(buffer)


class LargeStream(Stream):
    """Dedicated tiled, single-mip RGBA sprite streams."""
    codec_id = 'resource_akai_stream:sprite96'

    def validate_config(self, config):
        require(isinstance(config, Mapping) and set(config) == {'width','height','channels'})
        w,h,c = config['width'],config['height'],config['channels']
        require(all(type(v) is int for v in (w,h,c)) and 1 <= w <= 8192 and 1 <= h <= 8192
                and w*h <= 24*1024**2 and c == 4)


def setup(context):
    from .planes import TexturePlanes
    from .loose import Streams
    context.register_archive_codec(Streams())
    context.register_image_codec(TexturePlanes())
    context.register_image_codec(Stream())
    context.register_image_codec(LargeStream())

