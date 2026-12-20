# SPDX-License-Identifier: GPL-3.0-only
"""Stage default-language fallback edits while keeping every authored lookup operand."""

import ast
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pickletools import genops
from struct import pack
from zlib import compress

from .archive import HEADER_SIZE
from .compiled_ui import attrs, symbol, ui_controls
from .distant_default_table import pickle_leaf
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .archive import RPA3Python2ArchiveCodec
from .compiled import _frame
from .compiled_graph import parse_graph
from .compiled_ui import CompiledDisplayText
from .distant_english_ui import HostCancellation

COMMON = "tl/None/common.rpymc"
PIN = "870aea0c667b43d659193c253044556545418857d72eaf0036e210490726905a"
RPA = {"variant": "rpa-3.0-python2-single-segment-v1"}
VARIANT = "rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3"


def native_parse(raw):
    frame = _frame(raw, VARIANT)
    return frame, parse_graph(frame.payload, symbolic_items=True)


def value(graph, index):
    node = graph.nodes[index]
    return node.value.decode("utf-8") if node.kind == "bytes" else node.value


def field(graph, fields, name):
    return value(graph, fields[name][0])


def rendered_codec():
    return CompiledDisplayText()


def projection(raw, config):
    return rendered_codec().parse(raw, config)


CODEC = "vn_renpy_container:our-life-default-lookups-rpa"
CONFIG = {"variant": "our-life-en-compiled-default-lookups-v1"}
COMMON_PIN = "78f337a97894e458a39c49b09394d5d465b6c78c86104d70dcb8b32104966f1d"
UI_CONFIG = {"variant": VARIANT, "projection": "ui-only"}
MAX_TABLE = 512 * 1024
LOCATION = "game/tl/None/common.rpym"
ORIGINAL_SIZE = 854088850
ORIGINAL_COMMON_EXTENT = (815174663, 17888)
ORIGINAL_BODY_SHA256 = "a6b8fee0e38f6d510c646d9071700a2f18a8fc5892cd60ccfc0262029e543f60"


def need(value, message, code="source_fingerprint"):
    if not value:
        raise GameAssetError(code, message)


def records(raw):
    frame, graph = native_parse(raw)
    root = graph.nodes[graph.root]
    need(root.kind == "tuple" and len(root.children) == 2, "Unexpected native initialization envelope")
    statements = graph.nodes[root.children[1]]
    need(statements.kind == "list" and len(statements.children) == 2, "Unexpected common module statements")
    init_index, return_index = statements.children
    need(symbol(graph, init_index) == ("renpy.ast", "Init") and symbol(graph, return_index) == ("renpy.ast", "Return"),
         "Unexpected native script initialization classes")
    fields = attrs(graph, init_index)
    block = graph.nodes[fields["block"][0]]
    need(block.kind == "list" and len(block.children) >= 192, "Shipped lookup block is missing")
    rows = []
    for index in block.children:
        need(symbol(graph, index) == ("renpy.ast", "TranslateString"), "Unexpected native initialization member")
        declarations = attrs(graph, index)
        need(declarations.keys() == {"new", "filename", "next", "old", "newloc", "linenumber", "language", "name"}
             and field(graph, declarations, "language") is None and field(graph, declarations, "filename") == LOCATION,
             "Only the physical default locale block is admitted")
        rows.append(tuple(field(graph, declarations, name) for name in ("old", "new")))
    need(len(set(key for key, _ in rows)) == len(rows), "Duplicate default lookup key")
    last = graph.nodes[block.children[-1]]
    edge = graph.nodes[last.state].stop
    end = graph.nodes[graph.nodes[init_index].state].start
    insertion, = (at for op, _, at in genops(frame.payload) if op.name == "APPENDS" and edge <= at < end)
    need(frame.payload[insertion-1:insertion+1] == b"be", "Default lookup block termination changed")
    return frame, rows, insertion


def append(raw, additions):
    if not additions:
        return raw
    frame, existing, offset = records(raw)
    need(not {key for key, _ in existing} & additions.keys(), "Existing native default lookup cannot be replaced")
    changes = []
    for position, (key, target) in enumerate(additions.items(), 1):
        line = 10000 + 2 * position
        fields = {"name": (LOCATION, 2140001019, position), "filename": LOCATION, "linenumber": line,
                  "next": None, "old": key, "new": target, "language": None, "newloc": (LOCATION, line + 1)}
        body = b"}(" + b"".join(pickle_leaf(name) + pickle_leaf(item) for name, item in fields.items()) + b"u"
        changes.append(b"crenpy.ast\nTranslateString\n)\x81N" + body + b"\x86b")
    payload = frame.payload[:offset] + b"".join(changes) + frame.payload[offset:]
    active = compress(payload, 9)
    rebuilt = (b"RENPY RPC2" + pack("<III", 1, 46, len(frame.inactive))
               + pack("<III", 2, 46 + len(frame.inactive), len(active)) + bytes(12)
               + frame.inactive + active + frame.trailer)
    final_frame, final_rows, _ = records(rebuilt)
    need(final_rows == existing + list(additions.items()) and len(rebuilt) <= MAX_TABLE
         and (final_frame.inactive, final_frame.trailer) == (frame.inactive, frame.trailer),
         "Compiled default table did not roundtrip exactly")
    return rebuilt


def table_seed(raw, fallback):
    need(len(fallback) == 58 and sha256(raw).hexdigest() == COMMON_PIN,
         "Expected the pinned stock module and exact 58 fallback keys")
    need(all((tokens := ui_controls(key, "translation")) is not None and tokens[1] for key in fallback),
         "A fallback has no safely editable body")
    seeded = append(raw, dict.fromkeys(fallback, ""))
    stock, extended = projection(raw, UI_CONFIG), projection(seeded, UI_CONFIG)
    need(extended.units[:len(stock.units)] == stock.units and
         tuple(row.source for row in extended.units[len(stock.units):]) == fallback,
         "Native existing lookup unit identity changed")
    return seeded


def table_rebuild(original, seeded, candidate, fallback):
    if candidate == seeded:
        return original
    engine = rendered_codec()
    stock, seed, updated = (engine.parse(raw, UI_CONFIG) for raw in (original, seeded, candidate))
    changes = {old.key: new.source for old, new in zip(seed.units, updated.units, strict=True) if old.source != new.source}
    want = engine.render(seed, changes, UI_CONFIG)
    need(candidate == want, "Default lookup candidate changed source keys or instructions", "native_replacement")
    stock_changes = {row.key: changes[row.key] for row in stock.units if row.key in changes}
    edited_stock = engine.render(stock, stock_changes, UI_CONFIG) if stock_changes else original
    additional = {key: changes[row.key] for key, row in zip(fallback, seed.units[len(stock.units):], strict=True)
                  if row.key in changes}
    return append(edited_stock, additional)


def projected_after(original, seeded, physical, fallback):
    if physical == original:
        return seeded
    _, baseline, _ = records(original)
    _, changed, _ = records(physical)
    need([key for key, _ in baseline] == [key for key, _ in changed[:192]],
         "Rebuilt table changed the existing native lookup keys")
    additions = dict(changed[192:])
    need(additions.keys() <= set(fallback) and all(additions.values()), "Foreign default fallback changes")
    engine = rendered_codec()
    document = engine.parse(seeded, UI_CONFIG)
    values = {**dict(changed[:192]), **additions}
    lookup_keys = [key for key, _ in baseline] + list(fallback)
    updates = {unit.key: values[key] for key, unit in zip(lookup_keys, document.units, strict=True)
               if key in values and values[key] and values[key] != unit.source}
    projected = engine.render(document, updates, UI_CONFIG)
    need(table_rebuild(original, seeded, projected, fallback) == physical,
         "Rebuilt table differs from canonical edited lookup declarations")
    return projected


WITNESS_EXTENTS = {'moment_selection_mobile.rpyc': (612898815, 5110, 'e42fa83bb002bb3c45419391ee76c6d1b4b61f6babe0e20dc78f87a039bdc6a5'),
 'moment_selection_screen.rpyc': (612929702, 44754, 'd057b0a387da2de0ab72bf62cedab74f19f6e4f45ba83212aa20b8632845e78b'),
 'screens.rpyc': (630382610, 161887, 'e1997c0ada10c68cc185696ae3374a8d8b9c784b13a007afa3852865a969f6c1'),
 'screens_mobile.rpyc': (630567773, 41990, 'ebdd51b7f7bfda73f3dff740054bf8e5f40d69e285bbcd4b2a06618954db6332'),
 'screens_relationship.rpyc': (630628786, 37346, '378570b7ffad62509b9deb1f0f08c15d8e930cdbcb45cd573c759be55644e89c'),
 'voiced_name_screen.rpyc': (815751864, 18294, 'b8cddffe7e2d23d074425892ad37e7536837a67c5671383e09d50ac4fbd562d7')}
CALL_POINTS = {'moment_selection_mobile.rpyc': [(215, 'c210bfdf28cec3d9edb636d798e0f2aaf0d1cfda0b7f8d469b1a40650686ec02'),
                                  (281, 'd438686e54df812d53df373e2ca6a962d0c9197dc869310499748cbe7af5de26'),
                                  (344, 'b7bdb84f49cf8953a9ba4262daef8ca12a429069300bcfb77d4363432a313527')],
 'moment_selection_screen.rpyc': [(3965, '8e3eefb66ff71950814ae5f49f5dcff0d7d2f2b64d50dfc00ee6668f451b9c83')],
 'screens.rpyc': [(20983, '4331ff46df7c3921934395de76dc79a602ed97395d19e3ac09dd3cef74ce4043'),
                  (21061, 'c11432302e4bc490acb8198757a7a62ffb9acecc038c450cbf5b55a1a346263b'),
                  (21967, '0286249762f7c94349cdc0ba3bb2255baf9a80036e2193ead1d77696f888582f'),
                  (26842, 'c10e52d492f601c3728ea8387e76a89d0267ce1a330546786b071b4f5c40cae8'),
                  (27917, '2316810a5de343dd59d15e5f5c4f47e4c5177540f68bc4747286cce83bfd5d39'),
                  (27956, '55c1520824a84d75076a69c1a4c9dfe03ef400b649fe8c774f68754300946940'),
                  (28264, 'dc8659db6d416dc32fcad510cc921af3c7eaf1176ddedfbe050ecf708fbac087'),
                  (28291, '8e5c5eed75556573182cf2ec7906ec12cc0b98350facf23abb4313d0f1bfc54f'),
                  (28335, '20eac5aae274985fd88629d19eddccbbec21dacd82a8c7a7dd99661f2135be02'),
                  (28362, 'd85b2c8bdd86cb8cacebe4a853aa171376c4ba4cc561f9330533b8c264c6e637'),
                  (28406, 'd708cd89af17f4a7acc1adc7f7a4020f432909f1ae8b8bf3babf905e13f5f0f7'),
                  (28433, 'c2057a1df25d748fbfec3a3750520a745e257adebebe9cdbbf0821ea6ffb4a97'),
                  (28477, '037c968467aa3fd7c059c7d0b57e3460aa332f30db816efcd98943724a1d8db0'),
                  (28504, 'b40dc2c3bc4e94b36fc18205d7041ebb7fc16e5d928de31ec4e3f84b5401c532'),
                  (28548, 'e2ee2909fe279f5cbcfc09de8e6daf6c238a3af213840182b679ac4997c50eab'),
                  (28575, '88b4522c2b1ecb43cfa04fe93d59f055e79ef8082565b33eba89e504eeb78005'),
                  (28619, '90ddf1963abb36c9921ce7f1ac9cbd94c9176d13e57c418d3d3c20ce44291c1c'),
                  (28646, '597caf157f3d2f163f728bcf1ae1e734eb7f16f1dfa1fce2232ce6da66dbd4f0'),
                  (28690, '6412aa4504ecb1579d91da329b573bf376c9a0028ac779e2a146d837d289f55f'),
                  (28717, '1c2026b05d8eb9ef74305fd859433e950f36aa6b2b25c543ca2e2f8a40f322aa'),
                  (28761, 'a80390cb496911cb9df102333c266d436eafda4e88bd4c98daed335a28a3901e'),
                  (28788, 'b01403bbc88904baa6393ff8e0f88f3912bf1a7a8aa89933b1c0bbc9e985a384'),
                  (28859, '9a1af293f145bea66037a6d85070c88197fd9dcf735a00b5e8c17fbe1b01172e'),
                  (28930, 'c5569c8acb7b350d1a3abfed90688d00f0b5c58e2e2cbbdbf6bbb362e4ed49f4'),
                  (29001, 'fda0ae43fd9b0da4d91f49e413697d8aeb78cd875b80bc428a5030a0a22fd079'),
                  (29089, '352649fdcb1f6c543e1d6e135853e986948fee1b2a9a2bcfa76cccb49ef05c03'),
                  (29160, '3fd256357792ad9f103cca45ad9350e9788c0612a7836c58b943a831d5390fb7'),
                  (29231, 'aed36b23066d40efaa52e3c16e29a0e6c40d779c03e07be22cc69d9f121a8d15'),
                  (29302, '43bd8b611dc7fa411d4df45c9f250ed86e7815aea09442d53d6cbf62bfc2004f'),
                  (29373, 'c114519afe51c78bb0b82bf7a825b11d61afc6e56d1453a37df026641ee42ced'),
                  (29488, '50b50e4c708b92674463a0af398727716656bc45bd539dec7bdf3d77456ff5ec'),
                  (29559, '56a17713cbe0c80c5819b731a23aa4beb55cc7bfb03e99a72bfa3d728c40aafa'),
                  (29630, 'b9107dbe5c3668346547239abc67c986ad1e2a3ed0a990af8fc54535d0dff12f'),
                  (29701, '16978f7a887dc91c1ac868493f4c7c100a14e8751e51464b55a668b24f2152ab'),
                  (29772, 'e455ea417fd986b881eba17eacc0d863c455df403ab09ddbf7e2ed49bc5487f7'),
                  (29843, '0b410d5bf24f1279d9b1a54cf9a3ea30e3fd7995a801f289630d1ff99d821cbb')],
 'screens_mobile.rpyc': [(1187, 'b8d31e852725afb1e26d53bab6095b2bff1749c9275be13ed1c05a56ed31ec09'),
                         (1229, 'b4dc66dde806261bdda8607d8707aa727d308cd80272381a5583f63899918467'),
                         (1440, '140bedbf9c3f6d56a9846d2ba7088798683f4da0c248231336e6a05679e4fdfe'),
                         (1479, '1a0dc227b5aa78f8400838aec14099a5e23b9da69ff5ee37dffd8b6b40003a95'),
                         (1547, 'c082456a7766e23a18db084cd34b6ff510baef506548b897cc80e9b7d3e121c8'),
                         (1586, '7b1291e7ed8a6f3e8aa82ce5a4176a5b1877b17e7cb62f638ac6fdddd8ecfe11'),
                         (1768, 'f6962ab50c502ab7d1e5f34e9eed9e19a058dac3c101cfdfb6d70bf2a3182384'),
                         (1807, 'b7cbb5857563a11101f91ef09ee9ecdc3fc56865b6b2d317220b2b8c6c491552'),
                         (1875, 'cb5d423adfcc2737841959d216be6bc44415ae11978bcf2e93e99669a7e7f08e'),
                         (1914, '279c2b70a8148f564fd371736f4a28ff0bd38bdfeeae75b3e2e731445d89b287'),
                         (2821, 'dc5420d3d995f5e30474a4a4dbff1554f716926f380b239871229f477bb1e67b'),
                         (7568, '519ba6fa518c20bd22308926a85ad7c1712cccf83168b4645e1ce88b2b7091dc'),
                         (7765, '0b533b7e234737d9be99304f4b94282468342e126f3756a68c5cc0aaf2cb67eb')],
 'screens_relationship.rpyc': [(588, '11364a4c8f174651156e7203a53f4c1a7ab0e17014bf238d9abef50c3ea6e3f6'),
                               (659, 'a872f67384948f79440eb93bc12a47d2f25f6e0067bc252559f9af76c9e8257e')],
 'voiced_name_screen.rpyc': [(421, '4f41cab36de85f102520cc109fcbadc413e44418134e4bde5afde49b8b0488bf')]}
STEP_HELPER = ('moment_selection_screen.rpyc',
 521,
 ('41dd3ff82558057e7e6df52e049cd7037238ad525d26582288467d63ed506781',
  '80afe9a11fd0787fbbd7a203ad0990fd70051501adbf876d742a35069187738a'))
KEY_ORDER = ('c210bfdf28cec3d9edb636d798e0f2aaf0d1cfda0b7f8d469b1a40650686ec02',
 'd438686e54df812d53df373e2ca6a962d0c9197dc869310499748cbe7af5de26',
 'b7bdb84f49cf8953a9ba4262daef8ca12a429069300bcfb77d4363432a313527',
 'b8d31e852725afb1e26d53bab6095b2bff1749c9275be13ed1c05a56ed31ec09',
 'b4dc66dde806261bdda8607d8707aa727d308cd80272381a5583f63899918467',
 '140bedbf9c3f6d56a9846d2ba7088798683f4da0c248231336e6a05679e4fdfe',
 '1a0dc227b5aa78f8400838aec14099a5e23b9da69ff5ee37dffd8b6b40003a95',
 'c082456a7766e23a18db084cd34b6ff510baef506548b897cc80e9b7d3e121c8',
 '7b1291e7ed8a6f3e8aa82ce5a4176a5b1877b17e7cb62f638ac6fdddd8ecfe11',
 'f6962ab50c502ab7d1e5f34e9eed9e19a058dac3c101cfdfb6d70bf2a3182384',
 'b7cbb5857563a11101f91ef09ee9ecdc3fc56865b6b2d317220b2b8c6c491552',
 'cb5d423adfcc2737841959d216be6bc44415ae11978bcf2e93e99669a7e7f08e',
 '279c2b70a8148f564fd371736f4a28ff0bd38bdfeeae75b3e2e731445d89b287',
 'dc5420d3d995f5e30474a4a4dbff1554f716926f380b239871229f477bb1e67b',
 '519ba6fa518c20bd22308926a85ad7c1712cccf83168b4645e1ce88b2b7091dc',
 '0b533b7e234737d9be99304f4b94282468342e126f3756a68c5cc0aaf2cb67eb',
 '4f41cab36de85f102520cc109fcbadc413e44418134e4bde5afde49b8b0488bf',
 '4331ff46df7c3921934395de76dc79a602ed97395d19e3ac09dd3cef74ce4043',
 'c11432302e4bc490acb8198757a7a62ffb9acecc038c450cbf5b55a1a346263b',
 '0286249762f7c94349cdc0ba3bb2255baf9a80036e2193ead1d77696f888582f',
 'c10e52d492f601c3728ea8387e76a89d0267ce1a330546786b071b4f5c40cae8',
 '2316810a5de343dd59d15e5f5c4f47e4c5177540f68bc4747286cce83bfd5d39',
 '55c1520824a84d75076a69c1a4c9dfe03ef400b649fe8c774f68754300946940',
 'dc8659db6d416dc32fcad510cc921af3c7eaf1176ddedfbe050ecf708fbac087',
 '8e5c5eed75556573182cf2ec7906ec12cc0b98350facf23abb4313d0f1bfc54f',
 '20eac5aae274985fd88629d19eddccbbec21dacd82a8c7a7dd99661f2135be02',
 'd85b2c8bdd86cb8cacebe4a853aa171376c4ba4cc561f9330533b8c264c6e637',
 'd708cd89af17f4a7acc1adc7f7a4020f432909f1ae8b8bf3babf905e13f5f0f7',
 'c2057a1df25d748fbfec3a3750520a745e257adebebe9cdbbf0821ea6ffb4a97',
 '037c968467aa3fd7c059c7d0b57e3460aa332f30db816efcd98943724a1d8db0',
 'b40dc2c3bc4e94b36fc18205d7041ebb7fc16e5d928de31ec4e3f84b5401c532',
 'e2ee2909fe279f5cbcfc09de8e6daf6c238a3af213840182b679ac4997c50eab',
 '88b4522c2b1ecb43cfa04fe93d59f055e79ef8082565b33eba89e504eeb78005',
 '90ddf1963abb36c9921ce7f1ac9cbd94c9176d13e57c418d3d3c20ce44291c1c',
 '597caf157f3d2f163f728bcf1ae1e734eb7f16f1dfa1fce2232ce6da66dbd4f0',
 '6412aa4504ecb1579d91da329b573bf376c9a0028ac779e2a146d837d289f55f',
 '1c2026b05d8eb9ef74305fd859433e950f36aa6b2b25c543ca2e2f8a40f322aa',
 'a80390cb496911cb9df102333c266d436eafda4e88bd4c98daed335a28a3901e',
 'b01403bbc88904baa6393ff8e0f88f3912bf1a7a8aa89933b1c0bbc9e985a384',
 '9a1af293f145bea66037a6d85070c88197fd9dcf735a00b5e8c17fbe1b01172e',
 'c5569c8acb7b350d1a3abfed90688d00f0b5c58e2e2cbbdbf6bbb362e4ed49f4',
 'fda0ae43fd9b0da4d91f49e413697d8aeb78cd875b80bc428a5030a0a22fd079',
 '352649fdcb1f6c543e1d6e135853e986948fee1b2a9a2bcfa76cccb49ef05c03',
 '3fd256357792ad9f103cca45ad9350e9788c0612a7836c58b943a831d5390fb7',
 'aed36b23066d40efaa52e3c16e29a0e6c40d779c03e07be22cc69d9f121a8d15',
 '43bd8b611dc7fa411d4df45c9f250ed86e7815aea09442d53d6cbf62bfc2004f',
 'c114519afe51c78bb0b82bf7a825b11d61afc6e56d1453a37df026641ee42ced',
 '50b50e4c708b92674463a0af398727716656bc45bd539dec7bdf3d77456ff5ec',
 '56a17713cbe0c80c5819b731a23aa4beb55cc7bfb03e99a72bfa3d728c40aafa',
 'b9107dbe5c3668346547239abc67c986ad1e2a3ed0a990af8fc54535d0dff12f',
 '16978f7a887dc91c1ac868493f4c7c100a14e8751e51464b55a668b24f2152ab',
 'e455ea417fd986b881eba17eacc0d863c455df403ab09ddbf7e2ed49bc5487f7',
 '0b410d5bf24f1279d9b1a54cf9a3ea30e3fd7995a801f289630d1ff99d821cbb',
 '8e3eefb66ff71950814ae5f49f5dcff0d7d2f2b64d50dfc00ee6668f451b9c83',
 '11364a4c8f174651156e7203a53f4c1a7ab0e17014bf238d9abef50c3ea6e3f6',
 'a872f67384948f79440eb93bc12a47d2f25f6e0067bc252559f9af76c9e8257e',
 '41dd3ff82558057e7e6df52e049cd7037238ad525d26582288467d63ed506781',
 '80afe9a11fd0787fbbd7a203ad0990fd70051501adbf876d742a35069187738a')

def key_digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def authored_fallbacks(codec, source, cancellation):
    keys = {}
    helper_member, helper_index, branch_pins = STEP_HELPER
    for member_name, (offset, length, expected) in WITNESS_EXTENTS.items():
        cancellation.check()
        output = BytesIO()
        need(codec.copy(source, offset, length, output).hex() == expected, "Original UI witness changed")
        frame = _frame(output.getvalue(), VARIANT)
        graph = parse_graph(frame.payload,cancellation,symbolic_items=True)
        try:
            for node, expected_key in CALL_POINTS[member_name]:
                sequence = graph.nodes[attrs(graph,node)["positional"][0]]
                expr = graph.nodes[sequence.children[0]]
                leaf = graph.nodes[expr.children[1]].children[0]
                call = ast.parse(value(graph,leaf),mode="eval").body
                need(isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id=="_"
                     and len(call.args)==1 and not call.keywords and type(call.args[0]) is ast.Constant
                     and type(call.args[0].value) is str, "Original fallback call shape changed")
                text=call.args[0].value
                need(key_digest(text)==expected_key and expected_key not in keys, "Original fallback key changed")
                keys[expected_key]=text
            if member_name == helper_member:
                block=ast.parse(value(graph,helper_index))
                candidate, = [node for node in ast.walk(block) if isinstance(node,ast.FunctionDef) and node.name=="GetStepText"]
                constants=[node.value.value for node in ast.walk(candidate)
                           if isinstance(node,ast.Return) and isinstance(node.value,ast.Constant)
                           and type(node.value.value) is str]
                need(tuple(map(key_digest,constants))==branch_pins,
                     "Original step-label static return branches changed")
                keys.update(zip(branch_pins,constants,strict=True))
        except (ValueError, AttributeError, SyntaxError, TypeError, IndexError, KeyError) as error:
            raise GameAssetError("source_fingerprint","Malformed exact Our Life UI witness") from error
    need(set(keys)==set(KEY_ORDER),"Original fallback key set changed")
    return tuple(keys[key] for key in KEY_ORDER)


def register(context):
    context.register_archive_codec(OurLifeFallbackArchive(HostCancellation(context.host, GameAssetError)))

@dataclass(frozen=True, slots=True)
class Snapshot:
    index: ArchiveIndex
    native: ArchiveMember
    projected: ArchiveMember
    original: bytes
    physical: bytes
    projected_raw: bytes
    stock: bool
    fallback: tuple[str, ...]


class OurLifeFallbackArchive:
    """Read the installed RPA with a projected overlay of its default table."""
    api_version = 1
    version = "1.0.0"
    codec_id = CODEC
    can_write = True
    batch_read_api_version = 1

    def __init__(self,cancellation):
        self.cancellation = cancellation
        self.native = RPA3Python2ArchiveCodec(cancellation)

    def inspect(self, source, config):
        need(dict(config) == CONFIG, "Expected the exact Our Life fallback variant", "config")
        index = self.native.inspect(source, RPA)
        stock = index.state.size == ORIGINAL_SIZE
        if stock:
            need(self.native.copy(source, 0, index.state.size).hex() == PIN, "Installed archive differs")
        else:
            need(index.state.size > ORIGINAL_SIZE and self.native.copy(
                source, HEADER_SIZE, ORIGINAL_SIZE - HEADER_SIZE).hex() == ORIGINAL_BODY_SHA256,
                "Rebuilt archive does not conserve the exact original member body")
        common, = (member for member in index.members if member.name == COMMON)
        need(common.size <= MAX_TABLE, "Native lookup table exceeds the proven bound", "limit")
        output = BytesIO()
        self.native.read_member(source, index, common.key, output, RPA)
        physical = output.getvalue()
        original = physical
        if not stock:
            original_buffer = BytesIO()
            self.native.copy(source, *ORIGINAL_COMMON_EXTENT, original_buffer)
            original = original_buffer.getvalue()
        fallback = authored_fallbacks(self.native, source, self.cancellation)
        seeded = table_seed(original, fallback)
        projected_raw = seeded if stock else projected_after(original, seeded, physical, fallback)
        projected = ArchiveMember(common.key, common.name, len(projected_raw))
        members = tuple(projected if item is common else item for item in index.members)
        return ArchiveIndex(CODEC, members, Snapshot(index, common, projected, original, physical, projected_raw, stock, fallback))

    def checked(self, index, config):
        need(dict(config) == CONFIG and type(index) is ArchiveIndex and index.codec_id == CODEC
             and type(index.state) is Snapshot and index.member(index.state.native.key) is index.state.projected,
             "Expected the exact original Our Life archive projection", "index")
        return index.state

    def read_member(self, source, index, member_key, output, config):
        state = self.checked(index, config)
        if member_key != state.native.key:
            return self.native.read_member(source, state.index, member_key, output, RPA)
        check = BytesIO()
        self.native.read_member(source, state.index, member_key, check, RPA)
        need(check.getvalue() == state.physical, "Physical default locale module changed")
        self.native.output(source, output)
        self.native.write(output, state.projected_raw)

    def read_members(self, source, index, member_keys, open_output, config):
        state = self.checked(index, config)
        if state.native.key not in member_keys:
            return self.native.read_members(source, state.index, member_keys, open_output, RPA)
        anchor = member_keys.index(state.native.key)
        if anchor:
            self.native.read_members(source, state.index, member_keys[:anchor], open_output, RPA)
        with open_output(state.native.key) as output:
            self.read_member(source, index, state.native.key, output, config)
        if anchor + 1 < len(member_keys):
            self.native.read_members(source, state.index, member_keys[anchor+1:], open_output, RPA)
        fresh = BytesIO()
        self.native.read_member(source, state.index, state.native.key, fresh, RPA)
        need(fresh.getvalue() == state.physical, "Game lookup source changed during SDK batch")

    def rebuild(self, source, index, replacements, output, config):
        state = self.checked(index, config)
        need(isinstance(replacements, Mapping), "Expected native replacement streams", "contract")
        need(state.stock, "Rebuild requires the exact original pinned archive")
        fresh = self.inspect(source, config)
        need(fresh.members == index.members and fresh.state.projected_raw == state.projected_raw,
             "Archive source changed")
        pending = dict(replacements)
        candidate = pending.pop(state.native.key, None)
        if candidate is not None:
            candidate.seek(0)
            raw = candidate.read(MAX_TABLE+1)
            need(len(raw) <= MAX_TABLE, "Default table exceeds the qualification limit", "limit")
            edited = table_rebuild(state.original, state.projected_raw, raw, state.fallback)
            if edited != state.original:
                pending[state.native.key] = BytesIO(edited)
        return self.native.rebuild(source, fresh.state.index, pending, output, RPA)
