# SPDX-License-Identifier: GPL-3.0-only
"""Compile candidate bindings without importing a plugin or opening a game.

Build input: engine manifests, their Python *text*, and JSON examples in the
source tree. Only transport/codec options and suffixes survive. Examples are
not proof of compatibility. A runtime probe must still reject ambiguity and
verify the complete native write/read cycle before using a candidate.
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "src/scriptneko/vn_auto/catalog.json"
MAX_SIZE = 1 << 20
CAPABILITIES = {
    "archive": "archive_codecs", "package": "package_codecs",
    "dialogue": "formats", "image": "image_codecs",
}

# Inclusion requires a known data-only adapter *and* a matching declaration in
# plugins/engines. New executable, linked-cast or edition-specific transports
# must never become probes just because a profile happens to reference them.
def ids(spec: str) -> frozenset[str]:
    return frozenset(
        f"vn_{engine}:{name}"
        for line in spec.strip().splitlines()
        for engine, *names in [line.split()]
        for name in names
    )


TRANSPORTS = ids("""
advhd_plain will-v2 will-v2-pnap
agar wad
alicesoft_system4 afa2 evenicle-map-aar2
aquaplus_container sdat
bgi arc20-cbg1 arc20-dsc1
circus_crx dal-segno-independent-sprite-archive
cosmic_wheel loose txtr28
cri_iwaihime plain-itoc single-file system-itoc system-itoc-type-one scenario-package scenario-with-history
death_mark_exgr loose-exgr palette-rgb-zip pixel-source-zip source-zip ypac-portraits ypac-ui
dwpack archive
entis_plain noa nested-noa event-noa
everlasting_flowers native
falcom_trails plain sky-first-english-story sky-first-english-story-world-ui sky-first-japanese-story-world-ui
filename_texture loose pck
fvp_plain bin loose
gamemaker loose va11-native-png-pages
gamemaker_red_strings english-pair japanese-pair english-scene-pair japanese-scene-pair
gamemaker_txtr form-txtr12 form-txtr8 loose
godot_container pck
hypack hypack
hypack_local archive
innocent_grey iga
liar_plain xfl
luca pak loopers-pak little-busters-clear-art-pak little-busters-clear-english-story loopers-english-editor-story loopers-english-titles-story loopers-localized-editor-story-ja loopers-localized-editor-story-zh-hans loopers-localized-story-ja loopers-localized-story-zh-hans loopers-story
mages_container mpk mpk-zlib
majikoi face-pac3
majiro_plain arc-v3
manosaba native
mgscript loose
mgscript_guard loose
mt_gmd loose
nameless loose
nana_named indexed-arc
nexas pac3-zlib pac4
noexist native
nscript_nsp script-set
pjadv pac2
propeller_plain mpk
psychedelica_exi pck ashen-streamed-pck
psychedelica_packed_tex compact-pck
reallive single-file
sfl loose txtr16
silky_nana arc
softpal loose pac
spirit_hunter_ng_bra clear-event-system graphic-projection system-gl
sugar_cbg arc1 arc2
tavern_talk native
tempest native
uniscript bustafellows-native-package
unity_container serialized loose bundle-bc3-textures bundle-raw-textures tina-book-archive letter-xml-archive
unity_container circus-native circus-output-native circus-output-and-menu oxenfree-dialogue-archive
unity_container love-money-ui-archive love-money-texture-archive death-mark-ii-atlas-archive death-mark-ii-texture-archive
unity_container oxenfree-texture-archive oxenfree-note-textures oxenfree-large-scene-textures tina-rgba-raster-bundle
unity_container buried-native-graphics buried-native-inline-root buried-texture-archive
unity_container bustafellows-large-bc7-rgba bustafellows-root-sprite-textures bustafellows-root-textures bustafellows-texture-archive
unity_container death-mark-ii-linked-text death-mark-ii-linked-textures death-mark-ii-localized-database
unity_container iffound-en-stream-package oxenfree-contextual-text
unity_container love-money-contextual-story-ui love-money-contextual-three-locale love-money-contextual-four-locale love-money-linked-en
unity_container unbound-literals-images-initial-ui will-story-native-roles buried-linked-speech
yox_plain yox
zero_escape_cfsi archive
""")

TEXT = ids("""
agar lin2-fixed-text
alicesoft_system4 evenicle-pact-text-sprites
bgi scenario1-literal-runs
circus_crx nightshade-mes nightshade-mes-choices dal-segno-mes dal-segno-source-ui-and-choices
cosmic_wheel display
cri_iwaihime message-table message-table-with-history
entis_plain xscript
everlasting_flowers english
falcom_trails sky-first-native-text
filename_texture stsc4 stsc7
gamemaker va11-txt
gamemaker_red_strings percent-scene-table percent-table
godot_container until-then-optimized-translation until-then-karaoke
inkcpp until-then
hakuoki_fixed_controls dialogue
hihiru_book dialogue
hypack_local scene rain song
innocent_grey flowers-script
kirikiri seven-days-en-display-choice seven-days-ja-paired-display
liar_plain gsc-messages
luca script loopers-dialogue loopers-english-titles-dialogue loopers-localized-dialogue-ja loopers-localized-dialogue-zh-hans little-busters-english-dialogue
manosaba japanese
mgscript source
mgscript_guard source
mt_gmd plain
nana_named indexed-en fixed-en
nexas literal-messages
noexist english
nscript_nsp dialogue
sfl english
silky_nana mes
softpal sv20-dialogue
spirit_hunter_ng_bra clear-event-cp932
study_messages chat
tavern_talk english
uniscript bustafellows-text
unity_container buried-speech circus-scr-en circus-scr-output-en circus-scr-output-and-menu-en
unity_container death-mark-ii-text iffound-loca-en letter-native-text
unity_container love-money-contextual-four-locale-text love-money-contextual-three-locale-text love-money-contextual-story-or-ui love-money-en
unity_container oxenfree-contextual-text oxenfree-dialogue oxenfree-localization-reference oxenfree-scene-choice-literals
unity_container tina-adv-book tina-complete-adv-book unbound-i2-english-literal-runs will-contextual-po
unity_tina_context rows
unity_wee_xml rows
va11_locales story
yox_plain sce
zero_escape_cfsi subtitles
""")

IMAGES = ids("""
advhd_plain pnap raster
agar dr2-pak-tga dr2-tga
alicesoft_system4 evenicle-map-raster flat-qnt2 webp
aquaplus_container tex
bgi cbg1
circus_crx crxg dal-segno-independent-sprite
cosmic_wheel atlas png
cri_iwaihime xtx-image xtx-type-one
death_mark_exgr bgra32 exf1-mask indexed8-topdown-bmp palette-rgb ui-dds
dwpack png tid-raster
entis_plain eri-lossless eri-indicator-animation eri-two-frames eri-title-tiles
everlasting_flowers bc1 bc3 bc7 raw
falcom_trails png
filename_texture bgra
fvp_plain hzc
gamemaker va11-native-png
gamemaker_txtr raster txtr-fixed-png
godot_container gst2-loader-first-mip-views gst2-until-then-webp-la8 gst2-until-then-webp-unit-mip gst2-until-then-s3tc gst2-until-then-large-webp until-then-loose-png
hypack raster
hypack_local raster
innocent_grey raster
kirikiri png tlg5-opaque-additive tlg5-rgba
liar_plain lwg wcg wcg-palette-4096
luca cz png
mages_container dds-bc3-palette dds-bc3-recompress png
majiro_plain clear-image
manosaba bc1 bc3 bc7 raw
mgscript raster
nameless bmp
nana_named layer
nexas raster bmp-padding
noexist bc1 bc3 bc7 raw
pjadv raster
propeller_plain mgr mgr-large-bgra32 vix-thumbnails
psychedelica_exi raw-bgra
psychedelica_packed_tex bgra
reallive g00 g00-extended
sfl atlas raster
softpal raster tga ge-mode2
spirit_hunter_ng_bra exgr-bc7 exgr-system-gl
sugar_cbg cbg2
tavern_talk bc1 bc3 bc7 raw
tempest bc1 bc3 raw
tyrano_electron png jpeg
unity_container raster texture2d-alpha8-mask texture2d-bc1-explicit-palette texture2d-bc3-palette texture2d-inline-empty-stream texture2d-raw texture2d-raw-explicit
unity_container buried-native-bc1 buried-native-bc3 buried-native-bc7
unity_container bustafellows-bc7 bustafellows-root-alpha8 bustafellows-root-bc1 bustafellows-root-bc3 bustafellows-root-bc7 bustafellows-root-r8
unity_container circus-inline-rgb death-mark-ii-atlas-bc7 death-mark-ii-bc1 death-mark-ii-bc3 death-mark-ii-bc7
unity_container oxenfree-bc1 oxenfree-bc3 oxenfree-bc7 tina-lossless-rgba32
unity_container wee3-hd-large-bc3-tiles wee3-hd-texture-bc1 wee3-hd-texture-bc3
yox_plain bmp
zero_escape_cfsi dds png
""")
ALLOWED = {"archive": TRANSPORTS, "package": TRANSPORTS, "dialogue": TEXT, "image": IMAGES}
PRESET_BINDINGS = ids("""
cosmic_wheel english story
natsume japanese native
propeller_plain msc msc-multipart-voice
tempest literals japanese
tempest_en literals english
""")

# Use suffixes only. Even valid filenames must not introduce executable inputs
# or non-portable arbitrary strings. There is no catch-all probe.
EXTENSIONS = frozenset("." + ext for ext in """
003 afa arc assets bin bmp bra bundle bytes cfsi cpk crx csv dat eng-latn-us exg g00
gif gmd hash iga ini jpeg jpg json m mes mpk nkpack noa nsp pac pak pck pfs png
ress sdat tex txt unity3d ute wad webp win xfl xml xp3 xtx zip
akb ast atlas bc7 bgra cbg crn dds dib epa eri exfalpha flat gsc hzc id img iwaihime
iwaihime-history kgo ks lin linked loca lwg mgr mo msc msk native object pact pna
psb psd qnt rc8 rct rds rpt s smsg snpct snt srcxml strg table tbl text textasset
textdata texture2d tga tid tlg ui utf utxt view vix wcg
ctex inkb lrc translation 2zoq sce pgd sv20 rxdata
""".split())
# These physical suffixes are only used for passive discovery. No derived
# execution/configuration is permitted, even when a hint names a known codec.
HINT_EXTENSIONS = EXTENSIONS | frozenset("." + ext for ext in """
010 060 ab ani asar cmn-hans-cn cmn-hant-cn crm deu-latn-de en esp-span-es
exo fnl fra-fren-fr gyu hcb hpac icns ico jpn-jpan-jp kor-hang-kr memfs mg mvgl nsa
packedfont po por-latn-br red rpa rpy rpyc rpymc rus-russ-ru sar sq tsv
""".split())
PROJECTIONS = frozenset(".ctex .inkb .json .lrc .png .translation".split())
LANGUAGES = {
    "english": "en", "japanese": "ja", "jp": "ja", "cns": "zh-CN", "cnt": "zh-TW",
    "zhtw": "zh-Hant", "zh_tw": "zh-Hant", "zh_cn": "zh-Hans", "zh-cn": "zh-Hans",
    "zh-hans": "zh-Hans", "zh-hant": "zh-Hant", "pt-br": "pt-BR",
    **{s: s for s in "de en es es-419 fil fr ga it ja ko pl pt ru tr zh".split()},
}
LOCALE_KEYS = {"language", "locale", "source_locale", "source_language"}
TOKENS = {
    "encoding": {"utf-8", "utf-16-le", "cp932"},
    "name_encoding": {"utf-8", "cp932"},
    "projection": {"all", "dialogue", "graphics", "script"},
    "format": {"bmp", "jpeg", "png", "webp", "rc8", "rct", "bitmap"},
    "mode": {"mono", "rgb", "plain", "script"},
    "envelope": {"dsc1"},
}
RESTRICTED = re.compile(
    r"exact|pinned|reviewed|stock|encrypt|decrypt|cipher|xor|launcher|shell|managed|"
    r"publisher-cast|speaker-label|voice-channel|fixed-role|[0-9]{6}|[a-f0-9]{12}|"
    r"(?:^|[-_])(?:exe|dll|pe64|pe32|hash|protected|drm|actor|font|roster)(?:$|[-_])",
    re.I,
)


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def permitted(key, value, constants, codec):
    if key == "kind" and codec == "vn_yox_plain:yox":
        return value in ("script", "image")
    if key == "projection_suffixes" and codec == "vn_godot_container:pck":
        return (type(value) is list and 1 <= len(value) <= len(PROJECTIONS)
                and all(type(item) is str and item in PROJECTIONS for item in value)
                and value == sorted(set(value)))
    if key == "compressed" or (codec == "vn_softpal:pac" and key in ("graphics", "scenario")):
        return type(value) is bool
    if key == "format" and type(value) is int:
        return value in (1, 3, 5, 10, 12)
    if not isinstance(value, str):
        return False
    if key == "variant":
        return (value in constants and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,109}", value)
                and ".." not in value and not RESTRICTED.search(value))
    if key == "unity_version":
        return re.fullmatch(r"(?:[56]|20\d\d|6000)\.\d+\.\d+[fp]\d+(?:c\d+)?", value)
    if key in LOCALE_KEYS:
        return value.casefold() in LANGUAGES
    return value in TOKENS.get(key, ())


def suffix(name):
    leaf = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if "." not in leaf:
        # A bare '*' also matches names with suffixes. It is not evidence that
        # any particular suffix should be admitted, nor that none exists.
        return None if any(i in leaf for i in "*?[]") or not leaf else ""
    ext = re.sub(r"\[([a-z])\1\]", r"\1", "." + leaf.rsplit(".", 1)[1])
    return ext if ext in EXTENSIONS else None


def declarations(base):
    declared, constants = set(), {}
    for manifest in sorted((base / "plugins/engines").glob("*/plugin.json")):
        data = json.loads(manifest.read_bytes())
        engine = data["id"]
        if engine != manifest.parent.name:
            raise ValueError(f"{manifest}: engine id mismatch")
        for kind, field in CAPABILITIES.items():
            for codec in data.get(field, []):
                if not codec.startswith(engine + ":") or (codec, kind) in declared:
                    raise ValueError(f"{manifest}: duplicate or invalid declaration {codec}")
                declared.add((codec, kind))
        if not any(i.startswith(engine + ":") for i in (TRANSPORTS | TEXT | IMAGES)):
            continue
        # A profile cannot supply an arbitrary string as an engine variant.
        # Inspect literal tokens in provider source, never import the provider.
        constants[engine] = set()
        for py in manifest.parent.rglob("*.py"):
            constants[engine].update(re.findall(
                r"""["']([a-zA-Z0-9][a-zA-Z0-9_.-]{0,109})["']""", py.read_text(encoding="utf-8-sig")
            ))
    for engine, parent in (("vn_study_messages", "vn_entis_plain"), ("vn_nana_named", "vn_silky_nana")):
        if engine in constants and parent in constants:
            constants[engine].update(constants[parent])
    return declared, constants


def examples(base):
    for manifest in sorted((base / "plugins/games").glob("*/*/profiles.json")):
        for profile in json.loads(manifest.read_bytes())["profiles"]:
            yield from profile["sources"]


def dedicated(base):
    directory = base / "src/scriptneko/vn_auto"
    found = set()
    modules = [directory / (name + ".py") for name in
               ("amaterasu", "hunex", "kirikiri", "mes", "ons", "ons_text", "renpy", "tyrano")]
    modules.extend(directory.glob("extras_*.py"))
    modules.extend(directory.glob("loose_*.py"))
    for path in modules:
        if path.is_file():
            for node in ast.walk(ast.parse(path.read_bytes())):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    found.add(node.value)
    if "vn_bgi:arc20-" in found:
        found.update(("vn_bgi:arc20-dsc1", "vn_bgi:arc20-cbg1"))
    return found


def generic_binding(transport, member, config, ext):
    # Documented older NeXAS reader is deliberately narrower than the codec
    # that depends on a profile's explicit voice map. No map is transferred.
    if (transport == "vn_nexas:pac4" and config.get("projection") == "script"
            and member == "vn_nexas:controlled-literal-messages" and ext == ".bin"):
        return {"codec_id": "vn_nexas:literal-messages",
                "config": {"variant": "nexas-baldr-u32-pairs-single-properties-v1"}}
    return None


def compile_catalog(declared, constants, sources, existing=()):
    reasons, groups = defaultdict(Counter), defaultdict(set)
    observed, hints = set(), defaultdict(set)
    cache = {}

    def qualify(ref, kind, source=None):
        codec = ref["codec_id"]
        observed.add(codec)
        if codec not in ALLOWED[kind] or (codec, kind) not in declared:
            reasons[codec]["not opted in as a portable data-only adapter"] += 1
            return None
        config = ref.get("config", {})
        dynamic = "member_name" in config
        if dynamic:
            name = config["member_name"]
            if (kind != "archive" or set(config) != {"member_name"} or not isinstance(name, str)
                    or name.rsplit("/", 1)[-1] != source.rsplit("/", 1)[-1]):
                reasons[codec]["fixed or unrelated member path"] += 1
                return None
            config = {}
        # Cache only successful small, immutable option objects.
        if any(type(v) not in (int, str, bool) and k != "projection_suffixes" for k, v in config.items()):
            reasons[codec]["structured or external config dependency"] += 1
            return None
        key = (codec, dynamic, pack(config))
        if key in cache:
            return cache[key]
        options = constants[codec.partition(":")[0]]
        for k, v in config.items():
            if not permitted(k, v, options, codec):
                reasons[codec]["nonportable or unconfirmed option " + k] += 1
                return None
        item = {"codec_id": codec, "config": config}
        if dynamic:
            item["dynamic_member_name"] = True
        cache[key] = item
        return item

    for source in sources:
        kind = "archive" if "archive" in source else "package"
        codec = source[kind]["codec_id"]
        hint_ext = "." + source["name"].rsplit("/", 1)[-1].rpartition(".")[2].lower()
        hint = ((codec, kind) in declared and "." in source["name"].rsplit("/", 1)[-1]
                and hint_ext in HINT_EXTENSIONS)
        if hint:
            hints[hint_ext].add((codec, kind))
        transport = qualify(source[kind], kind, source["name"])
        if transport:
            extension = suffix(source["name"])
            files = [suffix(f["name"]) for f in source.get("files", [])]
            if not extension:
                reasons[codec]["unsafe or missing file suffix"] += 1
                transport = None
            elif kind == "package" and (not files or not all(files) or extension not in files):
                reasons[codec]["incomplete or non-data package composition"] += 1
                transport = None
            else:
                row = {**transport, "extensions": [extension]}
                if kind == "package":
                    row.update(file_extensions=sorted(files), single_file=len(files) == 1)
                group = kind, pack(row)
        for rule in source["rules"]:
            profile_ref = rule.get("codec")
            if not profile_ref:
                continue
            member = profile_ref["codec_id"]
            observed.add(member)
            if hint and (member, rule["kind"]) in declared:
                hints[hint_ext].add((member, rule["kind"]))
            if not transport:
                reasons[member]["no eligible data transport for this binding"] += 1
                continue
            rule_kind = rule["kind"]
            if rule_kind not in ("dialogue", "image"):
                reasons[member]["not dialogue or image"] += 1
                continue
            ext = suffix(rule["pattern"])
            fallback = generic_binding(codec, member, transport["config"], ext)
            item = qualify(fallback or profile_ref, rule_kind)
            if not item:
                continue
            # LUCA uses bare indexed virtual members, e.g. numbered scenarios.
            if (codec.startswith("vn_luca:loopers-") and not rule.get("excludes")
                    and "." not in rule["pattern"].rsplit("/", 1)[-1]):
                ext = ""
            if transport.get("dynamic_member_name") and rule["pattern"] == "*":
                ext = extension
            if (ext is None or rule.get("excludes")
                    or (transport.get("dynamic_member_name") and ext != extension)):
                reasons[member]["ambiguous pattern or required exclusions"] += 1
                continue
            binding = {**item, "kind": rule_kind, "extensions": [ext] if ext else []}
            if not ext:
                binding["extensionless"] = True
            if rule_kind == "dialogue":
                locales = {LANGUAGES[val.casefold()]
                           for entry in (transport, item)
                           for key, val in entry["config"].items() if key in LOCALE_KEYS}
                if len(locales) > 1:
                    reasons[member]["conflicting locale options"] += 1
                    continue
                if locales:
                    binding["source_locale"] = next(iter(locales))
            groups[group].add(pack(binding))

    result = {"schema_version": 1, "archives": [], "packages": [], "hints": {}}
    selected = defaultdict(set)
    active = set()
    # A standalone image provider cannot establish which game owns a file.
    # Keep those declarations as passive diagnostics until a compatible
    # dialogue transport can anchor their optional second pass.
    families = {json.loads(group)["codec_id"].partition(":")[0]
                for (_, group), members in groups.items()
                if any(json.loads(m)["kind"] == "dialogue" for m in members)}
    for (kind, group), members in sorted(groups.items()):
        row = json.loads(group)
        row["members"] = [json.loads(item) for item in sorted(members)]
        if row["codec_id"].partition(":")[0] not in families or len(row.get("file_extensions", ())) > 480:
            for entry in [row, *row["members"]]:
                reasons[entry["codec_id"]]["no bounded matching dialogue family"] += 1
            continue
        result[kind + "s"].append(row)
        has_dialogue = any(m["kind"] == "dialogue" for m in row["members"])
        for entry in [row, *row["members"]]:
            selected[entry["codec_id"], entry.get("kind", kind)].add(kind)
            if has_dialogue:
                active.add((entry["codec_id"], entry.get("kind", kind)))

    passive = defaultdict(set)
    for ext, refs in sorted(hints.items()):
        entries = []
        for codec, kind in sorted(refs - active):
            if codec not in existing and not re.search(r"\d{6,}|[0-9a-f]{12,}", codec):
                entries.append({"codec_id": codec, "kind": kind})
                passive[codec, kind].add(ext)
        if entries:
            result["hints"][ext] = entries

    audit = []
    for codec, kind in sorted(declared):
        if codec in existing:
            status, reason = "dedicated", "separate engine-specific scanner"
            if (codec, kind) in selected:
                reason += " | also available via generic probes"
        elif (codec, kind) in selected:
            status = "candidate"
            reason = " + ".join(sorted(selected[codec, kind])) + " probe only; runtime round trip required"
        elif codec in PRESET_BINDINGS:
            status, reason = "excluded", "provider requires an edition-specific speaker map or index plan"
        elif RESTRICTED.search(codec):
            status, reason = "excluded", "restricted, executable, preset role or edition-specific variant"
        elif codec not in observed:
            status, reason = "excluded", "no shipped source-to-binding example"
        elif codec not in ALLOWED[kind]:
            status, reason = "excluded", "no portable data-only adapter opted in"
            if re.search(r"actor|speaker|narrator|roster|voice|cast|role|character", codec):
                reason = "contextual speaker attribution requires explicit evidence"
            elif re.search(r"linked|shared|pair|atlas|map|projection|partition|group|cohort", codec):
                reason = "linked resources or conditional selection require a specific layout"
            elif re.search(r"baseline|movie|mpeg|mp4|video|caption|icon|boot|window", codec):
                reason = "supplemental runtime, presentation or media dependency"
            elif re.search(r"ui|menus?|title|label|prompt|name|config", codec):
                reason = "presentation-only element requiring game-specific context"
        elif reasons[codec]:
            status = "excluded"
            reason = " | ".join(sorted(reasons[codec]))
        else:
            status, reason = "excluded", "no eligible member binding"
        if (codec, kind) in passive:
            if status == "excluded":
                status = "hint-only"
            reason += " | passive " + " ".join(sorted(passive[codec, kind]))
        elif status == "excluded" and codec in observed:
            reason += " | no permitted physical suffix or neutral codec id"
        audit.append((codec, kind, status, reason))
    return result, audit


def build(base=ROOT):
    return compile_catalog(*declarations(base), examples(base), dedicated(base))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare instead of rewriting")
    parser.add_argument("--audit", type=Path, help="optional CSV of all engine codec decisions")
    args = parser.parse_args()
    catalog, audit = build()
    payload = (pack(catalog) + "\n").encode()
    if len(payload) > MAX_SIZE:
        raise SystemExit("probe catalog exceeds 1 MiB")
    if args.check:
        if CATALOG.read_bytes() != payload:
            raise SystemExit("stale probe catalog")
    else:
        CATALOG.write_bytes(payload)
    if args.audit:
        with args.audit.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("codec_id", "kind", "status", "reason"))
            writer.writerows(audit)
    print(f"{len(payload)} bytes, {len(catalog['archives'])} archives, "
          f"{len(catalog['packages'])} packages, {len(audit)} declarations")
    print(Counter((kind, status) for _, kind, status, _ in audit))


if __name__ == "__main__":
    main()
