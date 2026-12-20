# SPDX-License-Identifier: GPL-3.0-only
"""Bind stock-relative transport to the previewed BGR24 profile and its original members."""
from struct import unpack_from

from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from .arc20_stock_delta import write


PROFILE = ('profile_wonderful_everyday_steam:steam-base-658620-chapter1-bgr24-and-gray8-previews', '1.3.0')
CBG,DSC = b'CompressedBG___\0',b'DSC FORMAT 1.00\0'


def applies(profile,name,path):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE:
        return False
    if name!=path or name not in STOCK:
        raise PatchError('invalid_outputs')
    return True


def encode(original,target,output,name,original_info,output_info,checkpoint,progress):
    stock_size,pin,members = STOCK[name]
    if original_info!={'size':stock_size,'sha256':pin}:
        raise PatchError('source_changed')

    def admitted(_ordinal,entry):
        return entry.split(b'\0',1)[0] in members

    def prefix(original,target,ordinal,old_at,old_size,new_at,new_size):
        if min(old_size,new_size)<16:
            raise PatchError('invalid_outputs')
        signature = exact(original,old_at,16)
        if signature not in (CBG,DSC):
            raise PatchError('invalid_outputs')
        if exact(target,new_at,16)!=signature:
            raise PatchError('output_changed')
        if signature==CBG and old_size>=180 and new_size>=180:
            header = exact(original,old_at,180)
            if header[46:48]==b'\x02\0' and unpack_from('<I',header,20)[0]==24:
                return 180
        return 16

    return write(original,target,output,original_size=stock_size,output_size=output_info['size'],
                 stock_sha256=pin,allowed_member=admitted,unchanged_prefix=prefix,
                 checkpoint=checkpoint,progress=progress)


STOCK = {
    'data01000.arc': (2014, '9d69d892d12316ca57751a7628a8af72af951665ce417a819d95ed59ea7bce65', frozenset((b'yuzu_2g',))),
    'data01101.arc': (223601, '5b475144020ca0a094eb265b678f5ef87354562d75435e8fe198357f41994557', frozenset((b'1-1_0710_dream', b'1-1_0712_dream', b'1-1_0713_dream', b'1-1_0714_dream', b'1-1_0715_dream', b'1-1_0716_dream', b'1-1_0718_dream', b'1-1_0719_dream', b'1-1_0719_escape', b'1-1_0720_dream'))),
    'data01900.arc': (27439, '4a33cfef039bcb53252a91d562953d066c5d09460471accf2e53e9cf392b01f3', frozenset((b'1-1_0716_furo', b'1-1_0719_yk-kg', b'1-1_0719_yk-tk', b'setupforgallery', b'setupforreplay'))),
    'data01999.arc': (17038, '38e3943dd9db87a66152c48a133e41bf571c2912d6d1325d1a1c5dd34f2db7ab', frozenset((b'end1-1kt', b'end1-1true', b'end1-2', b'end2km', b'end2true', b'end3zk', b'end4true', b'end5true', b'end7suba', b'main', b'makerlogo', b'start6', b'test'))),
    'data02910.arc': (48489704, '7281496a32901dc3e87e8082c5ee667e5f833ca82961a4557e42ae18819df098', frozenset((b'bg1001a', b'bg1001b', b'bg1001c', b'bg1001d', b'bg1001e', b'bg1002a', b'bg1002b', b'bg1002c', b'bg1002d', b'bg1003a', b'bg1003c', b'bg1003d', b'bg1003e', b'bg1004a', b'bg1004b', b'bg1004c', b'bg1004d', b'bg1006b', b'bg1006c', b'bg1006d', b'bg1008a', b'bg1008b', b'bg1008b2', b'bg1008c', b'bg1008d', b'bg1008e', b'bg1009a', b'bg1009b', b'bg1009c', b'bg1009d', b'bg1009e', b'bg1010a', b'bg1010b', b'bg1010c', b'bg1010c2', b'bg1010d', b'bg1011a', b'bg1011b', b'bg1011c', b'bg1011d', b'bg1011f', b'bg1011g', b'bg1014a', b'bg1014d', b'bg1014d2', b'bg1014e', b'bg1014f', b'bg1014g', b'bg1015a', b'bg1015b', b'bg1015c', b'bg1015d', b'bg1016a', b'bg1016b', b'bg1016c', b'bg1017a', b'bg1017b', b'bg1017c', b'bg1017c2', b'bg1017d', b'bg1020a', b'bg1020b', b'bg1020c', b'bg1021a', b'bg1021b', b'bg1021c', b'bg1022a', b'bg1022b', b'bg1022c', b'bg1022d', b'bg1022e', b'bg1023a', b'bg1023b', b'bg1025a', b'bg1025b', b'bg1026a', b'bg1026b', b'bg1027a', b'bg1027b', b'bg1027c', b'bg1028', b'bg1029', b'bg1030a', b'bg1030c', b'bg1031a', b'bg1031b', b'bg1031c', b'bg1034', b'bg1034b', b'bg1035', b'bg1036', b'bg1037a', b'bg1037b', b'bg1037b2', b'bg1037c', b'bg1037d', b'bg1037d2', b'bg1037e', b'bg1037f', b'bg1038a', b'bg1038b', b'bg1039a', b'bg1039b', b'bg1039c', b'bg1040a', b'bg1040b', b'bg1040c', b'bg1044a', b'bg1044b', b'bg1044c', b'bg1045a', b'bg1045b', b'bg1045c', b'bg1049a', b'bg1049b', b'bg1049c', b'bg1049d', b'bg1052a', b'bg1053a', b'bg1053b', b'bg1053c', b'bg1054a', b'bg1055a', b'bg1055b', b'bg1055c', b'bg1056a', b'bg1056b'))),
    'data02930.arc': (124042154, '234834ce15a1cd94e2dafe5d795c4646d53bdf96de5f2245b931258f797de430', frozenset((b'ev0001_l', b'ev7001'))),
    'data02931.arc': (7807624, 'a22448bb8aaef3dbef447fcd4d6b0cf5600e8a2a24a928a54e61c4e8a00b0f31', frozenset((b'ev3102a',))),
    'data02940.arc': (89019080, '230acddf092f5c1aaeb66d9b36c6274fea15c86a664b7b4c8b9a9e196e516cc1', frozenset((b'daynt0001', b'daynt0002', b'daynt0003', b'daynt0004', b'daynt0005', b'daynt0006', b'daynt0007', b'sp0002a', b'sp0002b', b'sp0002c', b'sp0002d', b'sp0002e', b'sp0002f', b'sp0002g', b'sp0002h', b'sp0002h2', b'sp0002i', b'sp0002j', b'sp0002j2', b'sp0002k', b'sp0002l', b'sp0003a', b'sp0003b', b'sp0003c', b'sp0005', b'sp0007a', b'sp0007b', b'sp0007c', b'sp0007c2', b'sp0008a', b'sp0008b', b'sp0008c', b'sp0008g2', b'sp0008i', b'sp0008j', b'sp0008k', b'sp0008l', b'sp0008m', b'sp0010', b'sp0012a', b'sp0012b', b'sp0012c', b'sp0012d', b'sp0014a', b'sp0014b', b'sp0014c', b'sp0014d', b'sp0015a', b'sp0015b', b'sp0015c', b'sp0016a', b'sp0016b', b'sp0017a', b'sp0017b', b'sp0018a', b'sp0018a2', b'sp0018b', b'sp0019a', b'sp0019b', b'sp0019c', b'sp0020a', b'sp0020b', b'sp0020c', b'sp0022', b'sp0023', b'sp0024', b'sp0025', b'sp0026az', b'sp0026bz', b'sp0026cz', b'sp0026dz', b'sp0029a', b'sp0029b', b'sp0029c', b'sp0031', b'sp0032', b'sp0036', b'sp0037a', b'sp0037b', b'sp0037c', b'sp0039', b'sp0040d', b'sp0040e', b'sp0041', b'sp0042a', b'sp0042b', b'sp0042c', b'sp0042d', b'sp0043', b'sp0044a', b'sp0048b', b'sp0048c', b'sp0048d', b'sp0048g', b'sp0048h', b'sp0048i', b'sp0049a', b'sp0049b', b'sp0049c', b'sp0049d', b'sp0054a', b'sp0054b', b'sp0054c', b'sp0054d', b'sp0054e', b'sp0058a', b'sp0058b', b'sp0059', b'sp0061', b'sp0063', b'sp0064', b'sp0065', b'sp0070', b'sp0072', b'sp0073', b'sp0078a', b'sp0078b', b'sp0078c', b'sp0078d', b'sp0079', b'sp0085a', b'sp0085b', b'sp0085c', b'sp0092', b'sp0093a', b'sp0093b', b'sp0094a', b'sp0094b', b'sp0095a', b'sp0095b', b'sp0097', b'sp0098', b'sp0104', b'sp0105', b'sp0106', b'sp0107a', b'sp0107c', b'sp0107d', b'sp0107e', b'sp0107f', b'sp0116a', b'sp0200a', b'sp0200b', b'sp0200c', b'sp0200e', b'sp0200f', b'sp0200g', b'sp0200h', b'sp0200i', b'sp0200j', b'sp0200k', b'sp0200l', b'sp0200m', b'sp0200n', b'sp0200o'))),
    'data02990.arc': (16816925, 'a6c40dd3243eed82e351e1c1831556498f34cb857943a1c113ad7616151a1a2d', frozenset((b'map001',))),
    'data02991.arc': (42017013, '41302035edb1f6c4433caa5663b9f52628951ab77b6d94626f44271037cf04fd', frozenset((b'bg1037a_l', b'bg1037e_l', b'bg1039a_l', b'bg1100a', b'bg1100b', b'bggod03a', b'bgmr_003', b'dive_sky', b'end7_base_l', b'ev1006_mask', b'ev5010a_l', b'ev5104i', b'ev5104j', b'ev6101d_l', b'ev7001_l', b'ev7003_l', b'ev7004a_l', b'ev8010_fall', b'footprint', b'hasaki_black', b'km0005a_l4', b'km_bt01', b'km_bt02', b'km_bt05', b'map003png', b'mask_yuki1', b'sp0200b2', b'sp200a', b'sp200b', b'sp200c', b'spsugar20'))),
    'data02996.arc': (5571992, 'd26ef058137a1bd1d030d11e5d1b1180e8165a06f4bdbe5c393ac582388260f0', frozenset((b'scene01', b'tum01-03', b'tum01-05', b'tum01-07', b'tum01-08', b'tum01-12', b'tum01-17', b'tum01-18', b'tum01-20', b'tum02-02', b'tum02-09', b'tum02-10', b'tum02-20', b'tum03-01', b'tum03-05', b'tum03-17', b'tum03-19', b'tum03-20', b'tum04-01', b'tum04-02', b'tum04-08', b'tum04-11', b'tum04-14', b'tum04-16', b'tum04-18', b'tum05-07', b'tum05-10', b'tum05-15', b'tum06-02', b'tum06-03', b'tum06-06', b'tum06-09', b'tum06-16', b'tum06-20', b'tum07-01', b'tum07-02', b'tum07-03', b'tum07-04', b'tum07-05', b'tum07-06', b'tum07-07', b'tum07-09', b'tum07-10', b'tum07-19', b'tum07-20', b'tum08-01', b'tum08-02', b'tum08-03', b'tum08-04', b'tum08-05', b'tum08-06', b'tum08-07', b'tum08-08', b'tum08-09', b'tum08-10', b'tum08-12', b'tum08-13', b'tum08-14', b'tum08-15', b'tum08-20', b'tum08-21'))),
    'data02999.arc': (13939332, '89cb6ea0cf5f66001f39663a20d259ea59d0ac5f7412ec8771fc24fcfb621e7b', frozenset((b'black', b'blackdog', b'logo1', b'logo2', b'red', b'warning', b'warning2', b'white'))),
}
