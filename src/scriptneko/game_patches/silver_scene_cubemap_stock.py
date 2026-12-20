# SPDX-License-Identifier: GPL-3.0-only
"""Compile selected Silver Case scene pairs from their original on-disk stock."""

from hashlib import sha256
from struct import pack_into, unpack_from
from types import SimpleNamespace

from plugins.vn_unity_container.grasshopper_native import GrasshopperSerialized, V15_VARIANT
from scriptneko.game_patches import short_resize_stock_delta
from scriptneko.game_patches.delta import ALGORITHM, BLOCK
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.oxenfree_sharedassets7_stock import append_extents, encode, exact_stock_prefix
from scriptneko.game_patches.reader import hash_stream, require


PROFILE = ('profile_silver_case_cubemap:windows-steam-476650-material-scene-cubemaps','1.0.0')
CONFIG = {'variant':V15_VARIANT,'unity_version':'5.4.1p4'}
STOCK = {
    'TheSilverCase_Data/sharedassets104.assets': {'size': 1740052, 'sha256': '9185ddfe8506a368ad7ba9c8d6bbb6d136b6fbbf07fad9827d3b8438b2d9da4b'},
    'TheSilverCase_Data/sharedassets104.assets.resS': {'size': 32855764, 'sha256': '26ebf3350e9fdc58f20dfa4f1b38a9d4754b814b474d44336a79746e8bc8c49c'},
    'TheSilverCase_Data/sharedassets134.assets': {'size': 5738492, 'sha256': 'a199ee79ce9ea52ea7122b70e2e8dd233315b20c77a2af591c42b3431ec7deab'},
    'TheSilverCase_Data/sharedassets134.assets.resS': {'size': 51206528, 'sha256': '2f4f4fac7875af28d907c8e575e1c51b515fc28dd9bd820a5af088f4f4add7cc'},
    'TheSilverCase_Data/sharedassets144.assets': {'size': 1087156, 'sha256': 'c11b2ae35b457df8b850640833da7d0f34560beb9e8232e3d3e79cc5f9711bbf'},
    'TheSilverCase_Data/sharedassets144.assets.resS': {'size': 35346416, 'sha256': 'b67f06461e94599266841a9da3fdb5b341fd563c52ba683a8aaab8b0e1ec559f'},
    'TheSilverCase_Data/sharedassets149.assets': {'size': 1252664, 'sha256': 'cbb304f10f3abecb3f831f611146eac662abc54d73581b1da6aa04facdc2bf43'},
    'TheSilverCase_Data/sharedassets149.assets.resS': {'size': 62741064, 'sha256': '7da2daebfa4bf88cd570d13e20edbcc5d101adde4f513d9cebb6a041c375b640'},
    'TheSilverCase_Data/sharedassets150.assets': {'size': 12116, 'sha256': '864916e40d7d57e0c3377656636e1d0bc7ab7a2a7f585964502e089afc25ef99'},
    'TheSilverCase_Data/sharedassets150.assets.resS': {'size': 2446784, 'sha256': '07eaf696d8e13d4fb536172fb89888470669a99bc12fd3af53047e2e9a35a554'},
    'TheSilverCase_Data/sharedassets151.assets': {'size': 9148, 'sha256': '9c886fe5ab7127d1baa56724c9254caad14daf40e56eeca04b881f679fb8c8ad'},
    'TheSilverCase_Data/sharedassets151.assets.resS': {'size': 1048656, 'sha256': '51fb68ffb4276f97b1fe2ce26def77c149b470d3fe6ba26c1120c09d21c4244c'},
    'TheSilverCase_Data/sharedassets152.assets': {'size': 9988, 'sha256': 'b489217e9351381e7595ea558ceaa4f9efedbe2d8c053528ef9133aaa26c04ee'},
    'TheSilverCase_Data/sharedassets152.assets.resS': {'size': 1048656, 'sha256': '48ff4571e476b1785bf4d0c7d0d7d58a0920adc441c764becc9e0bc661b528fa'},
    'TheSilverCase_Data/sharedassets160.assets': {'size': 1309972, 'sha256': '1b0dbf302a018021d684d3b3f2ed10c6f6e99c91f18a5975c339a2760c4ee4e0'},
    'TheSilverCase_Data/sharedassets160.assets.resS': {'size': 38798152, 'sha256': 'f89a508bdfb99b0bad6b7419aad411b21305ed2a74feac8801ff6147ccfc02ef'},
    'TheSilverCase_Data/sharedassets193.assets': {'size': 831072, 'sha256': '39cf44307f5ab2ad74d02cf24c380a4a47a08514032c43a868fd87d180801887'},
    'TheSilverCase_Data/sharedassets193.assets.resS': {'size': 20099120, 'sha256': '2ff39699a6a6f03e67849e5cc61cb70829b45c61e73fa4ad1a08469a1e81cdc6'},
    'TheSilverCase_Data/sharedassets42.assets': {'size': 1034008, 'sha256': '06b291fc9e7c0cc971ca04f3b4f642bf3c24c8cb27d55fc1501fd53ef1731964'},
    'TheSilverCase_Data/sharedassets42.assets.resS': {'size': 30617128, 'sha256': 'efc57426fce15db0447fe6fc522e6c92c1ed0e505f260c6fd0e3d54d42e14f7c'},
    'TheSilverCase_Data/sharedassets51.assets': {'size': 2358872, 'sha256': '1e88758e038600c9e66d4257633c398956a8d0489253deec35b88655a223423a'},
    'TheSilverCase_Data/sharedassets51.assets.resS': {'size': 84423656, 'sha256': '835c4fad693717128b614bec39dcb3fef1c4cd875a46de80d706dbb8938d74c9'},
    'TheSilverCase_Data/sharedassets52.assets': {'size': 929984, 'sha256': 'bbb8d6adfe9d54a787951cc225f2364db016394e86f5bae81e113b6342b0ee6f'},
    'TheSilverCase_Data/sharedassets52.assets.resS': {'size': 33872552, 'sha256': 'dc1baf77d6f347bf82ecee3159196ca606a5eca9777473b9f6fdeae52bae7af9'},
    'TheSilverCase_Data/sharedassets67.assets': {'size': 509608, 'sha256': '760c5b54ba98b169be6cb2666a3ac62380b6508917da2136f0b8185cac0874b3'},
    'TheSilverCase_Data/sharedassets67.assets.resS': {'size': 23550072, 'sha256': 'cc731f9aff0e13d8d1259f7f94607464148d76e4a39aa48339f0721cdfb7bfb4'},
    'TheSilverCase_Data/sharedassets68.assets': {'size': 1471256, 'sha256': 'cf97067f4ff000a008eb6ad9687b8deca0499f626f4340e0e3403da7813f3a93'},
    'TheSilverCase_Data/sharedassets68.assets.resS': {'size': 53303680, 'sha256': 'f5f2c2ab1fb2de769d6be729f717bf972f10962802ef3ceb047d82185d1436ff'},
    'TheSilverCase_Data/sharedassets70.assets': {'size': 1708528, 'sha256': 'bdd3b84c6fd82ea5cdf414ec2f32a76af80235658940b172ef7ba4ee0e75dd41'},
    'TheSilverCase_Data/sharedassets70.assets.resS': {'size': 31632736, 'sha256': '2ee561af459cb776e4dd43b9a768b64f289bb4af3dafa4f0f2002307ec07d784'},
    'TheSilverCase_Data/sharedassets72.assets': {'size': 1689272, 'sha256': 'c49360847c22e2f940013c91923ba457161835787f92b6d52cb69b2f04cd1167'},
    'TheSilverCase_Data/sharedassets72.assets.resS': {'size': 22064848, 'sha256': '01fab0c336b7c66529f05d02b7d11335c27cf954b14621f956c3eb334c736b3d'},
    'TheSilverCase_Data/sharedassets74.assets': {'size': 1444560, 'sha256': '2bc6021020889c0ce3e6bc1634d34e7fb004822469d47e87e90a9a875f14b5dc'},
    'TheSilverCase_Data/sharedassets74.assets.resS': {'size': 25833480, 'sha256': '2b85796a8375f88edac15c8752e63d27e9451aba27a04b601ed6b12839e391cd'},
    'TheSilverCase_Data/sharedassets82.assets': {'size': 135544, 'sha256': '1d5558b4063451415f56a1e598016d335c1e1f50c298131a19389f86229984c1'},
    'TheSilverCase_Data/sharedassets82.assets.resS': {'size': 29710280, 'sha256': '04a35a1382418f0fb386a494d427c8d6abd328697ab88b9b560f4e8eef6fb145'},
}
SLOTS = {
    'TheSilverCase_Data/sharedassets104.assets': {254: (84, 26564312, 6291450, 'f4102774bde81bf0ea103b8c45395bc9b8c6770fc2b59620d8590f4fd8c0f0a2')},
    'TheSilverCase_Data/sharedassets134.assets': {146: (76, 47012144, 4194384, 'afe08873b2386a4d4d110865db679b962141c6b53f23f0cc6a04413e0b05a393')},
    'TheSilverCase_Data/sharedassets144.assets': {166: (80, 34953200, 393216, '7200770a6bd6cbbc7dbf0dba069eaecce384b2f5417e4f81cf248fe3f6ae6259')},
    'TheSilverCase_Data/sharedassets149.assets': {326: (72, 61692408, 1048656, '6033e59b530e8ea15051bcf25f67882cec12b5ee2727a36a38ad584a73fd58a0')},
    'TheSilverCase_Data/sharedassets150.assets': {8: (72, 1398128, 1048656, 'd0f16babb194df608f46f8f56e3443d7bdde4e4053259fc3846b7add055619ad')},
    'TheSilverCase_Data/sharedassets151.assets': {3: (72, 0, 1048656, '9430841f2267d8e6bc99c05c880e9665ae150f75102dfdf7deb7a989c36eaf36')},
    'TheSilverCase_Data/sharedassets152.assets': {4: (72, 0, 1048656, '3fdcf2a55d3a8d55e85886912c924af1a4cae09d45e480a9cf290f8ee53c5c33')},
    'TheSilverCase_Data/sharedassets160.assets': {82: (72, 37749496, 1048656, '1432ede97b3851a04fc1e1c9ce5163e0daa373f29eae601404d19ef64a1670f1')},
    'TheSilverCase_Data/sharedassets193.assets': {140: (80, 15773504, 4194384, '500b896ffdc8a6e67297921e178ebc303e8ea1f5d666710ef5fb08345e4cf1eb')},
    'TheSilverCase_Data/sharedassets42.assets': {115: (76, 30223912, 393216, '315321af68202c5bce23b538acbf79b122e5c1aef21f5d726bbebe8489b6c40a')},
    'TheSilverCase_Data/sharedassets51.assets': {254: (76, 84030440, 393216, '659005fb0cf1c8d63ad0f0b0557bf1274a4c2f216fff38b379c01b5c093d832d')},
    'TheSilverCase_Data/sharedassets52.assets': {167: (76, 33381032, 98304, '946574d006da4a9e9d34c4fa78539ed135f74965051080783714058ecfc5996b'), 168: (76, 33479336, 393216, 'b8ff30c78e3b7799067e3cf9d1aaef8529bcf99af11d25fb910e3bced8942c35')},
    'TheSilverCase_Data/sharedassets67.assets': {95: (80, 21452928, 2097144, '4110d4f2cfe6b51b2867ef74739c152a979efa55ec2dcfc7c5e3fa7e4817c1dd')},
    'TheSilverCase_Data/sharedassets68.assets': {192: (76, 44914912, 8388768, '8070829ee0d0a2ff2ff5bba24419c49137d68ae057c3c22160944e215f2c5397')},
    'TheSilverCase_Data/sharedassets70.assets': {324: (76, 30584080, 1048656, '3fb05393a47a410698052e52d5b0cc18d2cb2cb4d55b00cad5a96ed120c6e848')},
    'TheSilverCase_Data/sharedassets72.assets': {123: (80, 13676248, 8388600, '067dd3371f7e2cbfe3e7fb68dbaef1771a7ee8c0a54c1f81ab393c0dbe5a5ad0')},
    'TheSilverCase_Data/sharedassets74.assets': {157: (84, 25735176, 98304, 'e3d18df61b77c00e556ed0f5954e1dd855cac7808742863579157c7060b1e29b')},
    'TheSilverCase_Data/sharedassets82.assets': {55: (84, 28661624, 1048656, '6650c672535dd2bc5038f45872d948d875600c8993f220ab75c9064b526e0224')},
}


def other(name):
    return name.removesuffix('.resS') if name.endswith('.resS') else name + '.resS'


def selected(profile,plan,outputs,extras):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE:
        return False
    found = {row['name']:row for row in plan['files']}
    require(not extras and len(found)==len(plan['files']) and found.keys()==outputs.keys()
            and found.keys()<=STOCK.keys(),'invalid_outputs')
    for name,row in found.items():
        peer = other(name)
        require(peer in found and name==row['path'],'invalid_outputs')
        require({key:row[key] for key in ('size','sha256')}==STOCK[name],'source_changed')
        changed = any(outputs[name][key]!=row[key] for key in ('size','sha256'))
        if changed:
            asset = name.removesuffix('.resS')
            limit = sum(slot[2] + 3 for slot in SLOTS[asset].values()) if name.endswith('.resS') else 1024
            require(row['size']<outputs[name]['size']<=row['size']+limit
                    and outputs[peer]['size']>found[peer]['size'],'output_changed')
    return True


def needs_short(plan,outputs):
    return any(row['size']<BLOCK and outputs[row['name']]['size']!=row['size'] for row in plan['files'])


def algorithm(name,original,result):
    require(name in STOCK and original==STOCK[name],'source_changed')
    if original['size']<BLOCK:
        if result==original or short_resize_stock_delta.valid_sizes(original['size'],result['size']):
            return short_resize_stock_delta.ALGORITHM
        require(False,'output_changed')
    return ALGORITHM


def resource_extents(asset,source,after,stock_side,after_side,after_size,check):
    old_size,side_size = STOCK[asset]['size'],STOCK[asset+'.resS']['size']
    codec = GrasshopperSerialized(SimpleNamespace(check=check))
    prior,current = (codec.inspect(handle,CONFIG) for handle in (source,after))
    first = prior.state.data_offset
    require(prior.state.format==current.state.format==15 and current.state.data_offset==first
            and len(prior.state.records)==len(current.state.records)
            and prior.state.size==old_size and current.state.size==after_size,'output_changed')
    exact_stock_prefix(source,after,first,old_size-first,check)
    exact_stock_prefix(stock_side,after_side,0,side_size,check)
    header = bytearray(prior.state.prefix)
    pack_into('>I',header,4,after_size)
    native_spans,side_spans = [(0,0,old_size)],[(0,0,side_size)]
    slots = SLOTS[asset]
    for old,new in zip(prior.state.records,current.state.records,strict=True):
        check()
        if old==new:
            continue
        require(old.path_id in slots and old.class_id==89 and old.size==new.size
                and (old.class_id,old.path_id,old.type_id,old.ordinal,old.offset_field,old.size_field)
                  ==(new.class_id,new.path_id,new.type_id,new.ordinal,new.offset_field,new.size_field),'output_changed')
        at,stock_offset,count,descriptor_hash = slots[old.path_id]
        start,destination = first+old.relative_offset,first+new.relative_offset
        stock_raw,new_raw = exact(source,start,old.size),exact(after,destination,new.size)
        require(sha256(stock_raw).hexdigest()==descriptor_hash
                and stock_raw[:at]==new_raw[:at] and stock_raw[at+4:]==new_raw[at+4:],'output_changed')
        require(unpack_from('<II',stock_raw,at)==(stock_offset,count),'source_changed')
        next_offset, = unpack_from('<I',new_raw,at)
        require(stock_offset<=side_size-count and next_offset>=side_size and destination>=old_size,'output_changed')
        pack_into('<I',header,old.offset_field,new.relative_offset)
        native_spans.append((start,destination,old.size))
        side_spans.append((stock_offset,next_offset,count))
    require(1<len(native_spans)==len(side_spans)<=1+len(slots) and bytes(header)==current.state.prefix,'output_changed')
    return native_spans,side_spans


def write(profile,item,original,target,companion,companion_target,companion_output,destination,checkpoint=None):
    name = item['name']
    require((profile.get('profile_id'),profile.get('version'))==PROFILE and name==item['path']
            and name in STOCK and item['original']==STOCK[name],'source_changed')
    check = checkpoint or (lambda:None)
    peers = {name:(original,target,item['output']),other(name):(companion,companion_target,companion_output)}
    asset = name.removesuffix('.resS')
    side = asset+'.resS'
    for key,(stock,revised,result) in peers.items():
        stock.seek(0)
        require(hash_stream(stock,STOCK[key]['size'],check)==STOCK[key],'source_changed')
        revised.seek(0)
        cap = sum(slot[2]+3 for slot in SLOTS[asset].values()) if key==side else 1024
        require(hash_stream(revised,STOCK[key]['size']+cap,check)==result,'output_changed')
    stock_asset,new_asset,asset_info = peers[asset]
    stock_side,new_side,side_info = peers[side]
    assets,resources = resource_extents(asset,stock_asset,new_asset,stock_side,new_side,asset_info['size'],check)
    extents = {asset:append_extents(new_asset,assets,asset_info['size'],7),
               side:append_extents(new_side,resources,side_info['size'],3)}
    selected_algorithm = algorithm(name,item['original'],item['output'])
    require(item['payload']['algorithm']==selected_algorithm,'invalid_outputs')
    if selected_algorithm==short_resize_stock_delta.ALGORITHM:
        raw = exact(original,0,item['original']['size'])
        changed = exact(target,0,item['output']['size'])
        wire = short_resize_stock_delta.encode(raw,changed)
        require(destination.write(wire) in (None,len(wire)),'output_changed')
        return {'original_sha256':item['original']['sha256'],'output_sha256':item['output']['sha256'],
                'stock_copy_bytes':0,'stock_xor_bytes':len(changed),'literal_bytes':0}
    return encode(original,target,destination,STOCK[name],item['output'],extents[name],check)
