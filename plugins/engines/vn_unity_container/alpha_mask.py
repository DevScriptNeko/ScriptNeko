# SPDX-License-Identifier: GPL-3.0-only
"""Grayscale editing projection for bounded Alpha8 masks."""
from scriptneko.sdk import ImageDocument,ImageFrame,GameAssetError,decode_png_rgba,encode_rgba_png
from .texture import RawTextureCodec,VARIANT
from .snapshot import same
from .freeze import mapping as capture_mapping

ID='vn_unity_container:texture2d-alpha8-mask'

class AlphaMask:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True
    parallel_decode=True

    def decode(self,raw,config):
        original=RawTextureCodec().decode(raw,config)
        if original.state.layout.native_format!=1:
            raise GameAssetError('variant','Expected native Alpha8 mask')
        frames=[]
        for frame in original.frames:
            w,h,rgba=decode_png_rgba(frame.png);alpha=rgba[3::4];view=bytearray(b'\xff'*(w*h*4))
            view[0::4]=view[1::4]=view[2::4]=alpha
            frames.append(ImageFrame(frame.frame_id,encode_rgba_png(w,h,bytes(view)),w,h,state=frame.state))
        return ImageDocument(ID,raw,tuple(frames),original)

    def encode(self,document,replacements,config):
        try: frozen=capture_mapping(replacements,512)
        except ValueError as error: raise GameAssetError('mapping','Invalid mask replacement mapping') from error
        if type(document) is not ImageDocument: raise GameAssetError('snapshot','Expected mask snapshot')
        baseline=self.decode(document.raw,config)
        if not same(document,baseline): raise GameAssetError('snapshot','Mask snapshot changed')
        frames={x.frame_id:x for x in baseline.frames}
        if any(type(k) is not str or k not in frames or type(v) is not bytes for k,v in frozen.items()):
            raise GameAssetError('unknown_frame','Invalid mask replacement')
        converted={}
        for key,png in frozen.items():
            w,h,rgba=decode_png_rgba(png);frame=frames[key];n=w*h
            if (w,h)!=(frame.width,frame.height):raise GameAssetError('geometry','Mask dimensions changed')
            red,green,blue,alpha=rgba[0::4],rgba[1::4],rgba[2::4],rgba[3::4]
            if red!=green or red!=blue or alpha!=b'\xff'*n:
                raise GameAssetError('representability','Mask requires opaque grayscale pixels')
            view=bytearray(b'\xff'*(n*4));view[3::4]=red
            converted[key]=encode_rgba_png(w,h,bytes(view))
        if not same(document,self.decode(document.raw,config)):
            raise GameAssetError('snapshot','Mask snapshot changed during replacement capture')
        return RawTextureCodec().encode(baseline.state,converted,config)
