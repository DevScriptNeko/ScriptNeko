# SPDX-License-Identifier: GPL-3.0-only
"""Verify native menu, story and image output before making a stock-only patch."""

from io import BytesIO
from tempfile import SpooledTemporaryFile

from plugins.vn_kirikiri.wee3_legacy_archive import INCOMPLETE_PNG
from plugins.vn_kirikiri.wee3_legacy_iend import LegacyWee3IendImage
from plugins.vn_kirikiri.wee3_legacy_iend_archive import CONFIG as IEND
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec



def read_member(codec, source, index, key, config):
    with BytesIO() as data:
        codec.read_member(source,index,key,data,config)
        return data.getvalue()


def validate_image(before,after,member_name):
    if member_name==INCOMPLETE_PNG:
        codec,config = LegacyWee3IendImage(),IEND
    else:
        codec,config = RasterImageCodec('vn_kirikiri:png'),{'format':'png'}
    previous,result = (codec.decode(body,config) for body in (before,after))
    require([frame.frame_id for frame in previous.frames]==[frame.frame_id for frame in result.frames], 'output_changed')
    edits = {new.frame_id:new.png for old,new in zip(previous.frames,result.frames,strict=True) if old.png!=new.png}
    require(codec.encode(previous,edits,config)==after,'output_changed')


class Issuer:
    def __init__(self,profile,source,source_pin,caption_config):
        self.profile = profile
        self.source = source
        self.source_pin = source_pin
        self.caption_config = caption_config

    def matches(self,profile):
        return (profile.get('profile_id'),profile.get('version'))==self.profile

    def validate_plan(self,profile,plan,extras):
        if self.matches(profile):
            require(not extras and len(plan['files'])==1,'invalid_outputs')
            entry = plan['files'][0]
            require(entry['name']==entry['path']==self.source and entry['sha256']==self.source_pin,'invalid_outputs')

    def write(self,profile,item,original,target,destination,checkpoint=None):
        require(self.matches(profile) and item['name']==item['path']==self.source
                and item['original']['sha256']==self.source_pin and item['payload']['algorithm']==ALGORITHM,'invalid_outputs')
        check = checkpoint or (lambda:None)
        from plugins.vn_wee3_menu.menu_archive import CONFIG, MenuArchive

        archive = MenuArchive(self.caption_config)
        try:
            before,after = (archive.inspect(stream,CONFIG) for stream in (original,target))
            require([entry.name for entry in before.members]==[entry.name for entry in after.members],'output_changed')
            allowed = {int(entry.key.removeprefix('member-')):entry for entry in before.members}
            with SpooledTemporaryFile(max_size=1024**2,mode='w+b') as canonical:
                changes = {}
                try:
                    for index,(old,new) in enumerate(zip(before.state.records,after.state.records,strict=True)):
                        if old==new:
                            continue
                        check()
                        require(index in allowed,'output_changed')
                        member = allowed[index]
                        body = read_member(archive,target,after,member.key,CONFIG)
                        if member.name.casefold().endswith('.png'):
                            validate_image(read_member(archive,original,before,member.key,CONFIG),body,member.name)
                        stream = SpooledTemporaryFile(max_size=8192,mode="w+b")
                        changes[member.key] = stream
                        stream.write(body)
                        stream.seek(0)
                    require(bool(changes),'output_changed')
                    archive.rebuild(original,before,changes,canonical,CONFIG)
                    canonical.seek(0)
                    target.seek(0)
                    while True:
                        check()
                        part = canonical.read(1024**2)
                        require(part==target.read(1024**2),'output_changed')
                        if not part:
                            break
                finally:
                    for stream in changes.values():
                        stream.close()
            limit = item['original']['size']
            spans = [(0,0,11),(19,19,limit-19)]
            result = encode(original,target,destination,limit,item['output']['size'],spans,check)
        except (FormatError,GameAssetError) as error:
            raise PatchError('output_changed') from error
        require(result['original_sha256']==self.source_pin,'source_changed')
        require(result['output_sha256']==item['output']['sha256'] and result['literal_bytes']==0,'output_changed')
        return result


_verified = Issuer(('profile_wee3_legacy_menu:windows-steam-527190-original-english-and-system-menu', '1.0.0'), 'data.xp3', '9587c61069ee4eee67791b9a525237e63aa3848da9ea550bd97e21d447bbb8e8', {'variant': 'wee3-legacy-system-menus-v1', 'shape_sha256': '0ba9d0aae5031a82796e014b4dca9e6b75e31701d2b455ebaf46e3360f90c2e4'})
matches = _verified.matches
validate_plan = _verified.validate_plan
write = _verified.write
