"""Build a private native import plan from static evidence and real codec trials.

The original installation is opened only through the host's read-only paths.
No inferred rule is reused on a different file fingerprint or published in the
game catalog. A failed trial never makes an archive editable.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import PurePosixPath
from shutil import disk_usage
from tempfile import TemporaryFile, gettempdir
from unicodedata import normalize

from scriptneko.formats import FormatError
from scriptneko.formats.contracts import MAX_DOCUMENT_BYTES
from scriptneko.game_assets.contracts import (
    MAX_ARCHIVE_BYTES, MAX_ARCHIVE_MEMBERS, MAX_GAME_SOURCES, MAX_IMAGE_BYTES, CodecRef, GameAssetError,
    GameAssetRule, GamePackage, GameProfile, GameSource, configuration, member_name, profile_to_dict,
)
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.game_assets.registry import _ReadOnlyStream
from scriptneko.game_library.inventory import list_relative_files
from scriptneko.game_library.paths import (
    assert_unchanged, file_identity, open_readonly, validated_local_root,
)
from . import (amaterasu, extras_artemis, extras_bgi, extras_entis, extras_neko, hunex, kirikiri, kunado,
               fonts, loose_moon, loose_rpg, mes, ons, ons_text, renpy, roots, tyrano)
from .probes import inspect_member, probe
from . import kiri_autopath, kiri_kag, kiri_locales, kiri_reopen, kiri_seven_revision, kiri_stock
from . import kiri_chrono


ENGINES = (renpy, kirikiri, ons, ons_text, tyrano, hunex, amaterasu,
           extras_bgi, extras_entis, extras_artemis, loose_rpg, loose_moon, mes, extras_neko)
PREFIX = 'vn_auto:'
_CHUNK = 1024**2
_MAX_FILE = 2 * 1024**3
_MAX_RPA = 8 * 1024**3
_MAX_FILES = MAX_GAME_SOURCES
_MAX_TRIALS = 12
_MAX_TEMP_GROWTH = 128 * _CHUNK
_MUVLUV16_LAYOUT = frozenset({
    'muvluv16.exe', 'steam_appid.txt', 'muvluv16.rio', 'muvluv16.rio.002',
    'muvluv16.rio.ici', 'muvluv16.rio.ruo1',
})
_MUVLUV16_PATCH = frozenset({'muvluv16.exe', 'muvluv16.rio.drcruo1', 'ages3rest.dll'})
_TRIAL_TEXT = {
    'en': 'Neko test', 'it': 'Città più', 'cs': 'Příliš žluťoučký', 'sk': 'Ľúbim ťa',
    'nl': 'Geëerd', 'sv': 'Över ån', 'fi': 'Hyvää yötä', 'hu': 'Árvíztűrő tükörfúrógép',
    'ro': 'Știință', 'el': 'Καλημέρα', 'th': 'สวัสดี', 'he': 'שלום', 'id': 'Selamat pagi',
    'pl': 'Próba źdźbło', 'tr': 'İğne ışık', 'fr': 'Étoile rêvée', 'de': 'Grüße',
    'es': 'Mañana', 'ja': '日本語', 'zh': '你好世界', 'ko': '한글', 'ru': 'Привет',
    'uk': 'Привіт', 'ar': 'مرحبا', 'pt': 'Coração', 'vi': 'Tiếng Việt',
    'az': 'Gözəl gün', 'bg': 'Здравей', 'bn': 'শুভ সকাল', 'ca': 'Bon dia, món',
    'da': 'Rødgrød', 'et': 'Tõlge', 'fa': 'درود', 'hi': 'नमस्ते', 'hr': 'Čaša',
    'lt': 'Ačiū', 'lv': 'Paldies, draugiņ', 'ms': 'Selamat pagi', 'no': 'Blåbær',
    'sl': 'Živjo', 'sr': 'Здраво', 'am': 'ሰላም', 'gu': 'નમસ્તે', 'ha': 'Ƙaramin ɗaki',
    'jv': 'Sugeng énjing', 'kn': 'ನಮಸ್ಕಾರ', 'ml': 'നമസ്കാരം', 'mr': 'नमस्कार',
    'my': 'မင်္ဂလာပါ', 'ne': 'नमस्ते', 'pa': 'ਸਤ ਸ੍ਰੀ ਅਕਾਲ', 'pa-arab': 'پنجابی',
    'pcm': 'How you dey', 'ps': 'پښتو', 'sd': 'سنڌي', 'si': 'ආයුබෝවන්',
    'su': 'Wilujeng énjing', 'sw': 'Habari yako', 'ta': 'வணக்கம்', 'te': 'నమస్కారం',
    'tl': 'Kumusta ka', 'ur': 'کیسے ہیں', 'uz': 'Oʻzbekcha', 'yo': 'Ẹ káàárọ̀',
    'zh-hans': '你好，语言测试', 'zh-hant': '你好，語言測試', 'sr-latn': 'Đak čita',
    'az-cyrl': 'Салам үнван', 'uz-cyrl': 'Ўзбекча',
}
_FAILURES = (GameAssetError, FormatError)
_BASE_SCRIPTS = {
    'latn': 'az ca cs da de en es et fi fr ha hr hu id it jv lt lv ms nl no pcm pl pt ro sk sl su sv sw tl tr uz vi yo',
    'arab': 'ar fa ps sd ur', 'cyrl': 'bg ru sr uk', 'deva': 'hi mr ne',
    'beng': 'bn', 'ethi': 'am', 'grek': 'el', 'gujr': 'gu', 'guru': 'pa', 'hebr': 'he',
    'jpan': 'ja', 'knda': 'kn', 'kore': 'ko', 'mlym': 'ml', 'mymr': 'my', 'sinh': 'si',
    'taml': 'ta', 'telu': 'te', 'thai': 'th',
}


def _trial_text(locale):
    # Explicit scripts take precedence over a region or the base language.
    # Do not silently use the sample for a different writing system.
    parts = locale.casefold().split('-')
    if len(parts) > 1 and len(parts[1]) == 4 and parts[1].isalpha():
        if parts[0] in _BASE_SCRIPTS.get(parts[1], '').split():
            return _TRIAL_TEXT.get(parts[0])
        return _TRIAL_TEXT.get('-'.join(parts[:2]))
    if parts[:2] == ['pa', 'pk']:
        return _TRIAL_TEXT['pa-arab']
    if parts[0] == 'zh' and len(parts) > 1:
        if parts[1] in ('tw', 'hk', 'mo'):
            return _TRIAL_TEXT['zh-hant']
        if parts[1] in ('cn', 'sg'):
            return _TRIAL_TEXT['zh-hans']
    return _TRIAL_TEXT.get(parts[0])


@dataclass
class Result:
    engine: str = ''
    profile: GameProfile | None = None
    witnesses: list = field(default_factory=list)
    dependencies: dict = field(default_factory=dict)
    layout: str = ''
    issues: Counter = field(default_factory=Counter)
    evidence: list = field(default_factory=list)
    lines: int = 0
    speaker_lines: int = 0
    images: int = 0
    languages: set[str] = field(default_factory=set)
    fonts: dict = field(default_factory=dict)
    nested: bool = False
    subroot: str = ''
    conflicts: int = 0
    xp3_notes: set[str] = field(default_factory=set)
    xp3_indexes: set[str] = field(default_factory=set)
    candidates_engines: tuple[str, ...] = ()
    xp3_signatures: dict = field(default_factory=dict, repr=False)
    xp3_layouts: dict = field(default_factory=dict, repr=False)
    kag_unicode: str = ''
    kunado_shared_picker: str = ''
    wee3_music_metadata: str = ''

    def public(self):
        counts = {code: count for code, count in sorted(self.issues.items()) if count > 0}
        summary = dict(engine=self.engine, lines=self.lines, speaker_lines=self.speaker_lines,
                       images=self.images, skipped=sum(counts.values()), issues=list(counts))
        if counts:
            summary['issue_counts'] = counts
        if self.languages:
            summary['languages'] = sorted(self.languages)[:64]
        if self.fonts.get('found'):
            summary['fonts'] = dict(self.fonts)
        if self.nested:
            summary['nested'] = True
        if self.conflicts:
            summary['conflicts'] = self.conflicts
        if self.xp3_notes:
            summary['xp3_notes'] = sorted(self.xp3_notes)
        if self.kag_unicode:
            summary['kag_unicode'] = self.kag_unicode
        if self.kunado_shared_picker:
            summary['kunado_shared_picker'] = self.kunado_shared_picker
        if self.wee3_music_metadata:
            summary['wee3_music_metadata'] = self.wee3_music_metadata
        if self.xp3_indexes:
            summary['xp3_indexes'] = sorted(self.xp3_indexes)
        if self.candidates_engines:
            summary['candidates_engines'] = list(self.candidates_engines)
        return summary


def layout_digest(names):
    """Keep filename evidence, including absent competitors, private and compact."""
    digest = sha256()
    for path in names:
        # A newly installed file can change a group or introduce a rival
        # parser. Include names only, never inspect unrelated payloads.
        digest.update(path.encode('utf-8') + b'\0')
    return digest.hexdigest()


def _digest(stream, check):
    digest = sha256()
    stream.seek(0)
    while block := stream.read(_CHUNK):
        check()
        digest.update(block)
    return digest.hexdigest()


def _require(condition, code='roundtrip'):
    if not condition:
        raise GameAssetError(code, 'VN compatibility check failed')


def _portable(name):
    key = normalize('NFC', name).casefold()
    return key[:-1] if key.endswith('.rpyc') else key


def _pattern(name):
    return name.replace('[', '[[]')


def _excluded_patterns(names, common):
    """Collapse whole excluded subtrees, preserving every accepted sibling.

    The parent rule already restricts the suffix. A directory can be excluded
    exactly when none of this rule's selected paths has that directory prefix.
    Keep the order of the native index and never infer rules from substrings.
    """
    parents = set()
    for name in common:
        # Bound prefix storage even for deeply nested untrusted member names.
        parts = name.split('/', 4)
        for depth in range(1, len(parts)):
            parents.add('/'.join(parts[:depth]))
    patterns = {}
    for name in names:
        parts = name.split('/', 4)
        for depth in range(1, len(parts)):
            parent = '/'.join(parts[:depth])
            if parent not in parents:
                patterns[_pattern(parent) + '/*'] = None
                break
        else:
            patterns[_pattern(name)] = None
        if len(patterns) > 256:
            break
    return tuple(patterns)


def _rules(members, accepted, *, literal_tjs=False):
    # One wildcard for the dominant binding per suffix, with literal exceptions
    # for variant writers, ambiguous ownership, and rejected members. Rules
    # describe only this exact, fingerprinted archive.
    groups = defaultdict(list)
    for member in members:
        groups[PurePosixPath(member.name).suffix].append(member.name)
    if len(members) > 1 and set(groups) == {''} and len(accepted) == len(members):
        first = accepted.get(members[0].name)
        if first and all(accepted.get(m.name) == first for m in members):
            return (GameAssetRule('*', *first),)
    rules, exclusions = [], 0
    for suffix, names in groups.items():
        editable = [n for n in names if n in accepted]
        if not editable:
            continue
        if suffix and len(editable) > 1 and not (literal_tjs and suffix == '.tjs'):
            # At most one other group (suffixless dotfiles) may match *.ext.
            grouped = defaultdict(list)
            for name in editable:
                kind, ref = accepted[name]
                grouped[(kind, ref.codec_id, ref.version, json.dumps(configuration(ref.config), sort_keys=True))].append(name)
            common = set(max(grouped.values(), key=len))
            count = len(common)
            if count > 1:
                others = _excluded_patterns((m.name for m in members
                                             if m.name.endswith(suffix) and m.name not in common), common)
                if exclusions + len(others) <= 256:
                    rules.append(GameAssetRule('*' + _pattern(suffix), *accepted[next(iter(common))], excludes=others))
                    exclusions += len(others)
                    editable = [n for n in editable if n not in common]
        rules.extend(GameAssetRule(_pattern(n), *accepted[n]) for n in editable)
        _require(len(rules) <= 256, 'limit')
    return tuple(rules)


def _reference(binding, assets, formats):
    if binding.kind == 'dialogue':
        codec = formats.get(binding.codec_id)
    else:
        codec = assets.get_image_codec(binding.codec_id)
        _require(codec.can_write)
    return binding.kind, CodecRef(binding.codec_id, codec.version, binding.config)


def _signature(binding):
    return binding.codec_id, json.dumps(binding.config, sort_keys=True, ensure_ascii=False)


def _trial(assets, stream, index, spec, digest, tests, check, temp_dir, size, advance):
    """Rebuild in isolation, then discard the old index and check every member."""
    codec, config = spec.codec_id, spec.config
    _require(disk_usage(temp_dir or gettempdir()).free > size + _MAX_TEMP_GROWTH + 128 * _CHUNK, 'limit')
    with TemporaryFile(dir=temp_dir) as output:
        assets.rebuild(codec, stream, index, {}, output, config)
        _require(_digest(output, check) == digest)
        advance(60)
        output.seek(0)
        output.truncate()
        replacements = {key: BytesIO(test.modified) for key, test in tests.items()}
        assets.rebuild(codec, stream, index, replacements, output, config)
        check()
        rebuilt = assets.inspect(codec, output, config)
        if codec == 'vn_kirikiri:xp3' and config.get('variant') in kirikiri.ADDITIONAL_VARIANTS:
            _require(kirikiri.info_identity(index) == kirikiri.info_identity(rebuilt))
        def read(source, idx, keys, callback):
            assets.read_members(codec, source, idx, keys, callback, config)
        _verify_rebuild(stream, index, output, rebuilt, read, tests, check, advance)
        return _digest(output, check)


def _verify_rebuild(stream, index, output, rebuilt, read, tests, check, advance):
    _require([(m.key, m.name) for m in index.members] == [(m.key, m.name) for m in rebuilt.members])
    advance(70)
    expected = {key: sha256(test.modified).digest() for key, test in tests.items()}
    count = len(index.members)
    remaining = count - len(tests)

    def remember(member, raw):
        check()
        expected[member.key] = sha256(raw).digest()
        advance(70 + 13 * (len(expected) - len(tests)) // max(1, remaining))

    def verify(member, raw):
        check()
        _require(expected.pop(member.key, None) == sha256(raw).digest())
        if member.key in tests:
            tests[member.key].verify(raw)
        advance(83 + 14 * (count - len(expected)) // count)

    read(stream, index, [m.key for m in index.members if m.key not in tests], remember)
    advance(83)
    read(output, rebuilt, [m.key for m in rebuilt.members], verify)
    _require(not expected)
    advance(97)


def _qualify(engine, path, stream, index, spec, conflicts, options, assets, formats, check, text,
             result, temp_dir, identity, *, require_dialogue, advance, latin=False, package=None,
             reopened_pair=False, single_language_file=False):
    names = frozenset(m.name.casefold() for m in index.members)
    if hasattr(engine, 'options_for_index'):
        options = engine.options_for_index(path, index, spec, assets, stream, options)
    if engine is kirikiri and (options.get('slot') or options.get('stock')):
        options['jpeg'] = assets.get_image_codec('vn_kirikiri:seven-days-jpeg-metadata')
    if engine is tyrano:
        initial = [m for m in index.members if m.name.casefold() == tyrano.FIRST]
        if not tyrano.markers_present(names) or len(initial) != 1 or not 0 < initial[0].size <= 128 * 1024:
            result.issues['unsupported'] += 1
            return
        result.engine = tyrano.ENGINE
        data = BytesIO()
        assets.read_member(spec.codec_id, stream, index, initial[0].key, data, spec.config)
        if not tyrano.english(data.getvalue()):
            result.issues['unsupported'] += 1
            return
        options = dict(options, english=True)
    selected, accepted, tests, tested = [], {}, {}, {}
    jpeg_checked = names_checked = False
    totals = [0, 0, 0]
    for member in index.members:
        if engine is kirikiri:
            if not engine.member_candidate(path, member.name, **options):
                continue
        elif not engine.member_candidate(path, member.name):
            continue
        if hasattr(engine, 'selected_member') and not engine.selected_member(path, member.name, **options):
            continue
        if engine is renpy and renpy.language_variant(path, member.name, tracks=options.get('tracks')):
            result.issues['language_variant'] += 1
        elif _portable(member.name) in conflicts:
            result.issues['ambiguous'] += 1
        elif not member.size:
            result.issues['unsupported'] += 1
        elif member.size > MAX_IMAGE_BYTES:
            result.issues['limit'] += 1
        else:
            selected.append(member.key)
    if not selected:
        return

    seven = spec.config.get('variant') if engine is kirikiri else None
    local_seven = seven in kiri_seven_revision.VARIANTS

    def receive(member, raw):
        nonlocal jpeg_checked, names_checked
        check()
        try:
            binding = kiri_seven_revision.ui(seven, member.name) if local_seven else None
            if engine is kirikiri and kiri_chrono.local(spec.config.get('variant')):
                binding = kiri_chrono.binding(options.get('stock'), path, member.name)
            if binding is None:
                binding = engine.binding(path, member.name, raw, names, **options)
            if not binding:
                result.issues['unsupported'] += 1
                return
            if binding.kind == 'dialogue':
                _require(len(raw) <= MAX_DOCUMENT_BYTES, 'limit')
                encoding = binding.config.get('encoding', getattr(engine, 'TRIAL_ENCODING', 'utf-8'))
                # An ASCII fallback cannot qualify a legacy encoding for an
                # unfamiliar target language. Unicode codecs can represent it.
                if (engine is kirikiri and options.get('ordinary') and encoding == 'cp932'
                        and binding.config.get('variant') in ('kag-text-v1', 'insani-wrap-v1')):
                    result.kag_unicode = 'available'
                if text is None and not encoding.startswith('utf-'):
                    result.issues['encoding'] += 1
                    return
                if latin:
                    # The normal Python codec cannot encode the mapped letters.
                    # Probe the actual writer and parse the rebuilt member below.
                    binding = amaterasu.latin_binding(binding, raw, formats)
                else:
                    try:
                        (text or _TRIAL_TEXT['en']).encode(encoding)
                    except UnicodeEncodeError:
                        result.issues['encoding'] += 1
                        return
            signature = _signature(binding)
            is_jpeg = binding.codec_id == 'vn_kirikiri:seven-days-jpeg-metadata'
            # Each Hashihime story has its own source-name pin. Exercise
            # every writer below, retaining one archive witness per dialect.
            plates = (engine is kirikiri and binding.codec_id == 'vn_kirikiri:kag'
                      and binding.config.get('variant') == 'hashihime-plain-v1'
                      and 'speakers' in binding.config)
            repeat = (is_jpeg and jpeg_checked) or (plates and names_checked)
            if signature in tested:
                counts = inspect_member(binding, raw, assets, formats)
            else:
                _require(len(tests) < _MAX_TRIALS or repeat, 'limit')
                ref = _reference(binding, assets, formats)
                if local_seven:
                    trial_text = text or _TRIAL_TEXT['en']
                    if binding.kind == 'dialogue' and trial_text.encode('utf-16-le') in raw:
                        trial_text += ' 2'
                    test = probe(binding, raw, assets, formats, trial_text, transparent_png=True)
                elif engine is kirikiri and (options.get('kag') or options.get('reopened')):
                    test = probe(binding, raw, assets, formats, text or _TRIAL_TEXT['en'], transparent_png=True)
                else:
                    test = probe(binding, raw, assets, formats, text or _TRIAL_TEXT['en'])
                _require(sum(len(t.modified) for t in tests.values()) + len(test.modified) <= _MAX_TEMP_GROWTH, 'limit')
                counts = test.lines, test.speaker_lines, test.images
                if not repeat and not (
                        hasattr(engine, 'standalone_probe') and engine.standalone_probe(binding)):
                    tests[member.key] = test
                jpeg_checked |= is_jpeg
                names_checked |= plates
                tested[signature] = ref
            if counts[0] or counts[2]:
                accepted[member.name] = tested[signature]
                for i, count in enumerate(counts):
                    totals[i] += count
            else:
                result.issues['unsupported'] += 1
        except _FAILURES as error:
            check()
            if (spec.codec_id == kirikiri.WEE3_CODEC and member.name.endswith('.ks')
                    and isinstance(error, FormatError) and error.diagnostic.code == 'empty'):
                # This exact edition includes 15 scripts with no editable spans.
                # They stay in the archive and must still match on readback.
                return
            if latin and member.name.endswith('.scr'):
                # Glyph selection is global. Even one uninspected or colliding
                # script invalidates the plan for the whole archive.
                result.issues['encoding'] += 1
                return
            code = getattr(error, 'code', '')
            result.issues[code if code in ('ambiguous', 'limit', 'encoding') else 'unsupported'] += 1

    def read_batch(keys, start, end):
        # A few hundred compiled scripts can take longer than thousands of
        # images. Give the blocking text check its own progress interval.
        completed = 0

        def process(member, raw):
            nonlocal completed
            receive(member, raw)
            completed += 1
            advance(start + (end - start) * completed // len(keys))

        advance(start)
        if package is None:
            assets.read_members(spec.codec_id, stream, index, keys, process, spec.config)
        else:
            package.read(stream, index, keys, process)

    start = 1
    if require_dialogue and (engine in (kirikiri, tyrano, renpy, amaterasu) or hasattr(engine, 'dialogue')):
        # If this is the last possible script archive and no text qualified
        # yet, avoid decoding thousands of images for an unusable project.
        scripts = {m.key for m in index.members if (engine.dialogue(path, m.name) if hasattr(engine, 'dialogue')
                   else m.name.casefold().endswith(('.ks', '.rpy', '.rpyc', '.scr'))
                   or (engine is kirikiri and options.get('slot') and m.name.endswith('.scn')))}
        keys = [k for k in selected if k in scripts]
        if keys:
            end = 20 if len(keys) < len(selected) else 45
            read_batch(keys, start, end)
            start = end
        if not totals[0]:
            return
        selected = [k for k in selected if k not in scripts]
    if selected:
        read_batch(selected, start, 45)
    if latin and any(m.name.endswith('.scr') and m.name not in accepted for m in index.members):
        return
    if engine is kirikiri and spec.config.get('variant') in kirikiri.MARKED_VARIANTS:
        require_all = spec.config['variant'] == kirikiri.NOTICE_PLAIN
        if any((require_all or m.state.flags) and m.name not in accepted for m in index.members):
            return
    if not accepted or (hasattr(engine, 'qualified') and not engine.qualified(accepted)):
        return
    # Keep pinned system scripts explicit in the exported plan.
    locale_slot = options.get('slot') if engine is kirikiri else None
    literal_tjs = locale_slot and (
        (locale_slot.title in ('morgana', 'requiem') and locale_slot.locale.endswith('-window'))
        or (locale_slot.title == 'hashihime' and locale_slot.locale.endswith(('-labels', '-names'))))
    rules = (engine.verified_rules(index.members, accepted) if hasattr(engine, 'verified_rules')
             else _rules(index.members, accepted, literal_tjs=literal_tjs))
    if package is not None:
        return package.finish(stream, index, rules, tests, totals, len(accepted), result, advance)
    digest = _digest(stream, check)
    if engine is kirikiri and options.get('reopened') is not None:
        _require(accepted.keys() == options['reopened'].keys())
        if not reopened_pair:
            _require(kiri_reopen.layout(path, rules) == kiri_reopen.rules_digest(result.xp3_layouts[path]))
    if engine is kirikiri and (kag := options.get('kag')):
        _require(digest == kag.digest, 'source_changed')
        _require(sum(t[0] == 'dialogue' for t in accepted.values()) == kag.scripts + len(kiri_kag.menu_fields(kag))
                 and totals[2] == kag.images)
    if engine is kirikiri and (slot := options.get('slot')):
        _require(digest == slot.digest, 'source_changed')
        macro = accepted.get('scenario/macro.ks')
        plate = bool(macro and macro[1].config.get('dialect') == 'morgana-names-v1')
        _require(sum(t[0] == 'dialogue' for t in accepted.values()) == slot.stories + int(plate))
        if plate or kiri_locales.local_variant(slot) or single_language_file:
            kiri_locales.verify_layout(slot, rules)
    if engine is kirikiri and (stock := options.get('stock')):
        if local_seven:
            _require(stock == 'seven-' + kiri_seven_revision.VARIANTS[seven])
            _require(len(accepted) == {'seven-en': 3123, 'seven-ja': 3124}[stock])
            rules = kiri_seven_revision.exact_rules(index.members, accepted, rules)
            candidate = GameSource(path, CodecRef(spec.codec_id, '1.0.0', spec.config), rules, digest)
            kiri_seven_revision.language((candidate,))
        elif not kiri_chrono.local(spec.config.get('variant')):
            kiri_stock.validate(stock, path, digest)
        if path.casefold() == 'data.xp3':
            _require(sum(t[0] == 'dialogue' for t in accepted.values())
                     == {'chrono': 49, 'chrono-zh': 6, 'seven-en': 44, 'seven-ja': 45}[stock])
            if stock == 'chrono-zh':
                # Pin the six supplementary paths individually, with no wildcard that
                # could ever select a line from the English story on plan restoration.
                _require(set(kiri_stock.CHRONO_ZH) == {n for n, t in accepted.items() if t[0] == 'dialogue'})
                rules = tuple(r for r in rules if r.kind != 'dialogue') + tuple(
                    GameAssetRule(n, *accepted[n]) for n in kiri_stock.CHRONO_ZH)
        if kiri_chrono.local(spec.config.get('variant')):
            kiri_chrono.check_source(stock, path, digest, spec.config['variant'], rules)
    if spec.codec_id == kirikiri.WEE3_CODEC:
        local_wee = kirikiri.WEE3_LOCAL_LAYOUTS.get(spec.config.get('variant'))
        if local_wee:
            _require(path == 'data.xp3' and digest != kirikiri.WEE3_SHA256
                     and kiri_reopen.layout(path, rules) == local_wee, 'roundtrip')
        else:
            _require(digest == kirikiri.WEE3_SHA256, 'roundtrip')
        # Refuse a partial plan if any expected writer or editable file vanished.
        music = spec.config.get('variant') in kirikiri.WEE3_MUSIC_VARIANTS
        _require(len(accepted) == 1714 + music and totals == [9440 + 35 * music, 4182, 1646]
                 and len(tests) == 5 + music and 'main/Override.tjs' in accepted
                 and (kirikiri.WEE3_MUSIC in accepted) == music)
    advance(50)
    source = GameSource(path, CodecRef(spec.codec_id, assets.get_archive_codec(spec.codec_id).version,
                                       spec.config), rules, digest)
    edited = _trial(assets, stream, index, spec, digest, tests, check, temp_dir, identity['size'], advance)
    _require(dict(file_identity(stream)) == identity, 'source_changed')
    result.lines += totals[0]
    result.speaker_lines += totals[1]
    result.images += totals[2]
    result.witnesses.append(dict(name=path, relative_path=path, identity=identity, size=identity['size'],
                                 sha256=digest))
    result.evidence.append(dict(codec=spec.codec_id, bytes=identity['size'], members=len(index.members),
                                editable=len(accepted), trials=len(tests), lines=totals[0], images=totals[2],
                                original_sha256=digest, noop_sha256=digest, edited_sha256=edited))
    return source


def _inventory(root, engine, paths, assets, options, result, check, *, slots=None, wee3_music_metadata=False):
    archives, conflicts, seen = [], set(), set()
    total = expanded = members = 0
    skip_archived_sources = engine is renpy and renpy.skips_archived_sources(options['metadata'], options['runtime'])
    interested = [name for name in paths.values() if engine.interested(name)]
    if slots:
        interested = list(slots)
    _require(len(interested) <= _MAX_FILES, 'limit')
    for path in sorted(interested, key=str.casefold):
        check()
        if engine is renpy and renpy.language_variant(path, tracks=options.get('tracks')):
            if not (path.casefold().endswith('.rpyc') and path.casefold()[:-1] in paths):
                result.issues['language_variant'] += 1
            continue
        with open_readonly(root, path) as stream:
            identity = dict(file_identity(stream))
            head = stream.read(65536)
            specs = engine.candidates(path, head, paths.keys(), **options)
            if slots:
                specs = (kiri_locales.archive_spec(slots[path]),)
            elif engine is kirikiri and len(specs) == 1:
                # Only the full digest can select a reviewed plain archive.
                reviewed = kiri_kag.reviewed_archive(path, identity['size'], head)
                if reviewed and _digest(stream, check) == reviewed.digest:
                    specs = (replace(specs[0], config={'variant': reviewed.variant}),)
                elif not reviewed and (len(paths) == 1 or set(paths.values()) == {'data.xp3', 'patch.xp3'}):
                    prior = kiri_kag.edited_projection(path, identity['size'], head, stream, check)
                    if prior:
                        specs = (replace(specs[0], config={'variant': prior.variant}),)
            if not specs:
                if engine is kirikiri and head[:19] == bytes(19):
                    result.xp3_notes.add('zero_header')
                if (path.lower().endswith(('.xp3', '.rpa', '.sar', '.nsa', '.utf', '.asar', '.rpyc',
                                          '.rpy', '.txt', '.hfa', '.ami', '.noa', '.arc', '.pfs', '.mes', '.crx',
                                          '.nkpack'))
                        or '.pfs.' in path.lower()):
                    if path.casefold().endswith('.rpyc') and path.casefold()[:-1] in paths:
                        continue
                    result.issues['unsupported'] += 1
                continue
            member_name(path)
            total += identity['size']
            _require(total <= MAX_ARCHIVE_BYTES, 'limit')
            for spec in specs:
                try:
                    index = assets.inspect(spec.codec_id, stream, spec.config)
                except GameAssetError as error:
                    if error.code == 'cancelled':
                        raise
                    if slots:
                        result.issues['roundtrip'] += 1
                        result.xp3_notes.add('integrity')
                        break
                    if engine is kirikiri and error.code == 'limit':
                        try:
                            alternate = kirikiri.legacy_media(
                                path, paths, identity['size'], assets, stream, check,
                                wee3_music_metadata=wee3_music_metadata)
                        except GameAssetError as refused:
                            if refused.code == 'cancelled':
                                raise
                            alternate = None
                        if not alternate:
                            result.issues['limit'] += 1
                            break
                        spec, index = alternate
                    elif engine is kirikiri and error.code in ('protected', 'variant', 'index'):
                        variant = kirikiri.directory_variant(
                            assets.get_archive_codec(spec.codec_id), _ReadOnlyStream(stream, MAX_ARCHIVE_BYTES),
                            error, check, result)
                        if not variant:
                            break
                        spec = replace(spec, config={'variant': variant})
                        check()
                        try:
                            index = assets.inspect(spec.codec_id, stream, spec.config)
                        except GameAssetError as refused:
                            if refused.code == 'cancelled':
                                raise
                            if variant == kirikiri.NOTICE_PLAIN:
                                result.xp3_notes.add('notice')
                                if refused.code == 'checksum':
                                    result.xp3_notes.add('integrity')
                                if refused.code == 'member_name':
                                    result.xp3_notes.add('names')
                                result.issues['limit' if refused.code == 'limit' else 'unsupported'] += 1
                            elif variant in kirikiri.MARKED_VARIANTS:
                                result.issues['xp3_protected'] += 1
                            else:
                                result.issues['unsupported'] += 1
                            break
                    else:
                        continue
                if hasattr(engine, 'accept_index') and not engine.accept_index(index):
                    continue
                if engine is kirikiri and type(getattr(index.state, 'signature', None)) is bytes:
                    result.xp3_signatures[path] = index.state.signature.hex()
                    if not slots and spec.codec_id == 'vn_kirikiri:xp3':
                        result.xp3_layouts[path] = (kiri_seven_revision.directory(path, index, stream)
                                                    or kiri_chrono.directory(path, index) or kiri_reopen.directory(index))
                members += len(index.members)
                expanded += sum(m.size for m in index.members)
                _require(members <= MAX_ARCHIVE_MEMBERS and expanded <= MAX_ARCHIVE_BYTES, 'limit')
                if engine is renpy:
                    renpy.observe_members(path, index.members, options['tracks'], result)
                elif engine is loose_moon:
                    result.languages.update(loose_moon.available_slots(index))
                # Only a confirmed loader may disqualify an archived source
                # as a competitor. Loose sources and archived RPYC still count.
                skip_rpy = skip_archived_sources and path.casefold().endswith('.rpa')
                keys = set()
                shared = frozenset()
                if (slots and kiri_locales.language_file(slots[path])
                        and (len(slots) == 1 or kiri_locales.local_variant(slots[path]))):
                    codec = assets.get_archive_codec(spec.codec_id)
                    shared = codec.excluded_locale_keys(spec.config)
                for member in index.members:
                    if skip_rpy and member.name.casefold().endswith('.rpy'):
                        continue
                    key = _portable(member.name)
                    if (slots and path == 'patch.xp3' and slots[path].title == 'marco'
                            and slots[path].locale.startswith('patch-local-') and member.key == 'member-000002'):
                        # The alternate copy in evimage.xp3 differs. Keep the
                        # same exclusion even for a standalone local export.
                        conflicts.add(key)
                    if key in keys or member.key in shared:
                        conflicts.add(key)
                    keys.add(key)
                conflicts.update(seen & keys)
                seen.update(keys)
                # Keep public facts only. Re-open the original for the data pass.
                if slots:
                    script = bool(slots[path].stories)
                elif hasattr(engine, 'dialogue'):
                    script = any(engine.dialogue(path, m.name) for m in index.members)
                else:
                    script = any(m.name.lower().endswith(('.rpy', '.rpyc', '.ks', '.utf', '.txt', '.ctd', '.scr'))
                                 and engine.member_candidate(path, m.name) for m in index.members)
                archives.append((path, identity, spec, script))
                break
            else:
                result.issues['unsupported'] += 1
    return sorted(archives, key=lambda a: not a[3]), conflicts


def _progress_weights(engine, archives, script_count):
    sizes = [max(1, item['size']) for _, item, _, _ in archives]
    if engine is not renpy or not 0 < script_count < len(sizes):
        return sizes
    # The inventory is script-first. Parsing and rebuilding loose RPYC files
    # can take minutes even when they occupy less than 1% of the installation.
    # Reserve at least a fifth for the script phase, keeping the total stable.
    boundary = sum(sizes) // 5
    text_size = sum(sizes[:script_count])
    if text_size >= boundary:
        return sizes
    weights = []
    for group, budget in ((sizes[:script_count], boundary), (sizes[script_count:], sum(sizes) - boundary)):
        total, previous, seen = sum(group), 0, 0
        for size in group:
            seen += size
            current = budget * seen // total
            weights.append(current - previous)
            previous = current
    return weights


_JP_PAIRED = 'vn_kirikiri:seven-days-ja-paired-display'


def _dialogue_codecs(sources):
    return {r.codec.codec_id for s in sources for r in s.rules if r.kind == 'dialogue'}


def _language_revision(sources):
    return any(type(s) is GameSource and isinstance(name := s.archive.config.get('variant'), str)
               and (name.startswith('local-plain-') or kiri_locales.nora_revision(name)
                    or kiri_locales.marco_art_revision(name)) for s in sources)


def _plan(engine, sources, name):
    languages = {r.codec.config.get('source_language') for s in sources for r in s.rules
                 if r.kind == 'dialogue'}
    locales = tuple(languages) if len(languages) == 1 and None not in languages else None
    if engine is tyrano:
        locales = ('en',)
    if hasattr(engine, 'SOURCE_LOCALES'):
        locales = engine.SOURCE_LOCALES
    if hasattr(engine, 'source_locales'):
        locales = engine.source_locales(sources)
    kag_locale = None
    if engine is kirikiri:
        codecs = _dialogue_codecs(sources)
        if kiri_locales.nora_labels(sources):
            kag_locale = kiri_locales.localized_language(sources)
            _require(kag_locale in ('ja', 'en', 'zh-CN', 'zh-TW'), 'lineage')
        elif any(s.archive.config.get('variant') in kiri_seven_revision.VARIANTS for s in sources):
            kag_locale = kiri_seven_revision.language(sources)
        elif any(kiri_chrono.local(s.archive.config.get('variant')) for s in sources):
            kag_locale = kiri_chrono.language(sources)
        elif _language_revision(sources):
            kag_locale = kiri_locales.localized_language(sources)
            _require(kag_locale, 'lineage')
        elif any(r.codec and r.codec.config.get('dialect') == 'morgana-names-v1'
                 for s in sources for r in s.rules):
            kag_locale = kiri_locales.localized_language(sources)
            _require(kag_locale, 'lineage')
        elif any(r.codec and r.codec.config.get('variant') == 'hashihime-plain-v1' and 'speakers' in r.codec.config
                 for s in sources for r in s.rules):
            # Other routes must not short-circuit validation of the source map.
            kag_locale = kiri_locales.localized_language(sources)
            _require(kag_locale in ('en', 'zh-CN', 'zh-TW'), 'lineage')
        elif any(r.codec.config.get('variant') in (kiri_reopen.PAIR, kiri_reopen.VARIANT)
               for s in sources for r in s.rules):
            kag_locale = kiri_reopen.language(sources)
        else:
            kag_locale = kiri_kag.language(sources) or kiri_reopen.language(sources)
        selected = (kag_locale or kiri_locales.stock_language(sources, codecs)
                    or kiri_locales.localized_language(sources))
        if selected:
            locales = (selected,)
        elif _JP_PAIRED in codecs:
            _require(codecs == {_JP_PAIRED}, 'lineage')
            locales = ('ja',)
    if engine is kirikiri and any(s.archive.codec_id == kirikiri.WEE3_CODEC for s in sources):
        _require(len(sources) == 1 and type(sources[0]) is GameSource, 'lineage')
        source = sources[0]
        local_wee = kirikiri.WEE3_LOCAL_LAYOUTS.get(source.archive.config.get('variant'))
        if local_wee:
            _require(source.name == 'data.xp3' and source.archive.version == '1.0.0'
                     and set(source.archive.config) == {'variant'} and source.sha256
                     and source.sha256 != kirikiri.WEE3_SHA256
                     and all(r.codec for r in source.rules)
                     and kiri_reopen.layout(source.name, source.rules) == local_wee, 'lineage')
        else:
            _require(source.sha256 == kirikiri.WEE3_SHA256, 'lineage')
        music = source.archive.config.get('variant') in kirikiri.WEE3_MUSIC_VARIANTS
        titles = [r for r in source.rules if r.pattern == kirikiri.WEE3_MUSIC
                  or r.codec.config.get('variant') == kirikiri.WEE3_TITLES]
        _require(len(titles) == int(music) and (not music or (
            source.name == 'data.xp3' and titles[0].pattern == kirikiri.WEE3_MUSIC and not titles[0].excludes
            and titles[0].kind == 'dialogue' and titles[0].codec.codec_id == 'vn_kirikiri:wee3-legacy-tips'
            and titles[0].codec.config == {'variant': kirikiri.WEE3_TITLES})), 'lineage')
        locales = ('en',)
    if engine is kirikiri and any(type(s) is GamePackage for s in sources):
        locales = (kunado.locale_for(sources),)
    warning = 'Only tested file formats. Game execution, fonts and patch installation are unverified.'
    if engine is kirikiri and any(s.archive.config.get('variant') in kirikiri.WEE3_MUSIC_VARIANTS for s in sources):
        warning = ('Includes 35 music metadata titles, mostly in Japanese. '
                   'Their display in the game is unverified. ' + warning)
    if hasattr(engine, 'WARNING'):
        warning = engine.WARNING + ' ' + warning
    if engine is kirikiri and any(
            r.codec.config.get('variant') == 'kag-unicode-auto-v1' for s in sources for r in s.rules):
        warning = ('CP932 scripts may convert to UTF-16LE with BOM when edited. '
                   'Verify the game reader and fonts before distributing a patch. ' + warning)
    if engine is kirikiri and any(
            type(s) is GameSource and kiri_locales.nora_revision(s.archive.config.get('variant')) for s in sources):
        warning = ('Edited Nora archives. The current text is the new source. '
                   'The selected language may already contain translations. ' + warning)
    elif engine is kirikiri and any(
            type(s) is GameSource and kiri_locales.marco_art_revision(s.archive.config.get('variant')) for s in sources):
        warning = ('Edited Marco artwork. The current text is the new source. '
                   'The selected language may already contain translations. ' + warning)
    elif engine is kirikiri and (_language_revision(sources) or kiri_reopen.language(sources)
                               or any(s.archive.config.get('variant') in kiri_seven_revision.VARIANTS for s in sources)
                               or any(kiri_chrono.local(s.archive.config.get('variant')) for s in sources)
                               or any(s.archive.codec_id == kirikiri.WEE3_CODEC and
                                      s.archive.config.get('variant') in kirikiri.WEE3_LOCAL_LAYOUTS
                                      for s in sources)):
        warning = ('Edited KAG archive. The current text is the new source. '
                   'Its original language slot may already contain translations. ' + warning)
    if engine is kirikiri and any(
            type(s) is GamePackage and 'revision' in s.archive.config for s in sources):
        warning = ('Edited Kunado archive. The selected language may already contain translations. '
                   'The current text is the new source. ' + warning)
    if engine is kirikiri and any(
            type(s) is GamePackage and s.archive.config.get('variant') == kunado.PICKER_VARIANT
            for s in sources):
        warning = ('Kunado language picker labels are shared across English and both Chinese language slots. '
                   'Changing these labels keeps the same language slots. ' + warning)
    if engine is kirikiri and locales == ('zh-CN',) and kiri_stock._UI in _dialogue_codecs(sources):
        warning = ('Partial Chinese extras only. Four scenarios including test.ks, menus and four English '
                   'prompts in the schinese slot. Select English for the main story. ' + warning)
    if engine is kirikiri and any(
            r.kind == 'dialogue' and r.codec.config.get('variant') == kiri_stock._SEVEN_DISPLAY
            and r.codec.config.get('dialect') in ('ja-bookmark', 'en-bookmark')
            for s in sources for r in s.rules):
        warning = ('Seven Days save-slot chapter names are shared. Editing them affects both Japanese '
                   'and English. Page labels and tooltips follow the selected language. ' + warning)
    if engine is kirikiri and any(
            r.kind == 'dialogue' and r.pattern in kiri_stock._SEVEN_MESSAGES
            and r.codec.config.get('variant') == kiri_stock._SEVEN_DISPLAY
            for s in sources for r in s.rules):
        warning = ('System alerts are shared between languages. The English branch includes the launch alert. '
                   'The Japanese branch includes save, load and audio alerts. ' + warning)
    if (kag_locale == 'en' and len(sources) == 2 and not _language_revision(sources)
            and not any(r.codec.config.get('dialect') == 'morgana-names-v1' for s in sources for r in s.rules)):
        warning = ('English patch text and artwork plus non-overlapping base artwork. '
                   'Exported XP3 files are separate. Embedded game data is never replaced. ' + warning)
    if engine is amaterasu and any(r.codec.config.get('glyph_map') for s in sources for r in s.rules):
        warning = 'Requires Neko Latin Bridge v1. Game font selection and display are unverified.'
    profile = GameProfile(PREFIX + 'candidate', '1.0.0', name, engine.ENGINE,
                          'Experimental · detected formats', tuple(sources),
                          warning,
                          source_locales=locales)
    content = json.dumps(profile_to_dict(profile), sort_keys=True, ensure_ascii=False).encode()
    return replace(profile, profile_id=PREFIX + 'local-' + sha256(content).hexdigest()[:48])


def validate_plan(profile):
    """Recheck the sealed private plan, including all source and provider pins."""
    engine = next((e for e in ENGINES if e.ENGINE == profile.engine), None)
    _require(1 <= len(profile.sources) <= MAX_GAME_SOURCES, 'lineage')
    _require(any(r.kind == 'dialogue' for s in profile.sources for r in s.rules), 'lineage')
    if engine is None:
        from .catalogue import validate
        return validate(profile)
    if engine is kirikiri and any(type(s) is GamePackage for s in profile.sources):
        _require(profile == _plan(engine, profile.sources, profile.name), 'lineage')
        return engine.PLUGIN_IDS
    for source in profile.sources:
        _require(type(source) is GameSource and source.sha256, 'lineage')
        refs = [source.archive] + [rule.codec for rule in source.rules]
        _require(all(ref and ref.codec_id.split(':')[0] in engine.PLUGIN_IDS for ref in refs), 'lineage')
    _require(profile == _plan(engine, profile.sources, profile.name), 'lineage')
    return engine.PLUGIN_IDS


def scan(root, providers, *, name=None, target_locale='en', source_locale=None, check=lambda: None,
         progress=lambda done, total: None, temp_dir=None, amaterasu_latin=False, renpy_base=False,
         kunado_shared_picker=False, kag_unicode=False, wee3_music_metadata=False):
    root = validated_local_root(root)
    result = Result()
    paths = {path.casefold(): path for path in list_relative_files(root, check=check)}
    result.layout = layout_digest(paths.values())
    # Companion names in the same folder identify a RIO installation.
    # There is no qualified RIO adapter. Do not open these files or propose
    # importing an incidental text file or launcher as the game.
    dvd = amaterasu.dvd_layout(paths)
    if dvd:
        # A separately installed translation may be the only readable input.
        # A nested data.ami might belong to another installation.
        ami_paths = [p for p in paths if amaterasu.interested(p)]
        if ami_paths != ['data.ami']:
            result.engine = 'rUGP (RIO)'
            result.issues['ambiguous' if ami_paths else 'muvluv_dvd'] = 1
            return result
    elif any(p.endswith('.rio') and p + '.ici' in paths for p in paths):
        # A layout hint only. Do not infer the build or match mixed installations.
        muvluv = _MUVLUV16_LAYOUT.issubset(paths) and not any(
            p.endswith('.rio') and p != 'muvluv16.rio' for p in paths
        )
        result.engine = 'rUGP (RIO)' if muvluv else 'RIO'
        result.issues['muvluv_rio' if muvluv else 'rio_unsupported'] = 1
        return result
    routed = roots.route(root, paths, ENGINES, result, check)
    if routed is None:
        return result
    root, paths, engine = routed
    if result.issues['ambiguous']:
        # Only the XP3 directory can be checked for a protection warning.
        # Do not enumerate members, read payloads or build a profile here.
        if engine is kirikiri:
            path = paths['data.xp3']
            with open_readonly(root, path) as stream:
                if kirikiri.candidates(path, stream.read(65536), paths.keys()):
                    assets, _ = providers(kirikiri.PLUGIN_IDS)
                    codec = assets.get_archive_codec('vn_kirikiri:xp3')
                    stream.seek(0)
                    if kirikiri.protected_index(codec, _ReadOnlyStream(stream, MAX_ARCHIVE_BYTES), check):
                        result.issues['xp3_protected'] += 1
        return result
    if not engine and _MUVLUV16_PATCH.issubset(paths) and not any(p.endswith('.rio') for p in paths):
        result.engine = 'rUGP (RIO)'
        result.issues['muvluv_patch'] = 1
        return result
    if renpy_base and engine is not renpy:
        result.issues['track_unavailable'] = 1
        return result
    text = _trial_text(target_locale)
    result.fonts = fonts.inspect_fonts(root, paths, text, check)
    if not engine:
        from .catalogue import discover
        return discover(root, paths, providers, name or root.name, source_locale, target_locale,
                        check, progress, temp_dir, result)
    options = {}
    if getattr(engine, 'NEEDS_SOURCE', False) or getattr(engine, 'ACCEPTS_SOURCE', False):
        if not source_locale and getattr(engine, 'NEEDS_SOURCE', False) and engine is not loose_moon:
            result.candidates_engines = (engine.ENGINE,)
            result.issues['source_language'] = 1
            return result
        options['source_locale'] = source_locale
    if engine is ons:
        options['result'] = result
    if hasattr(engine, 'METADATA'):
        options['metadata'] = {}
        for key in engine.METADATA:
            if key in paths:
                with open_readonly(root, paths[key]) as stream:
                    result.dependencies[paths[key]] = dict(file_identity(stream))
                    options['metadata'][key] = stream.read(65536)
    if engine is renpy:
        options['runtime'] = renpy.runtime(paths.keys(), options['metadata'])
        options['tracks'] = renpy.prepare(root, paths, None if renpy_base is True else source_locale, result, check)
    assets, formats = providers(engine.PLUGIN_IDS)
    if getattr(engine, 'CHECK_WRITERS', False):
        options['formats'] = formats
    slots = (kiri_locales.choose(root, paths, assets, source_locale, check, result)
             if engine is kirikiri else None)
    if slots == {}:
        return result
    archives, conflicts = _inventory(root, engine, paths, assets, options, result, check, slots=slots,
                                     wee3_music_metadata=wee3_music_metadata)
    if slots and len(archives) != len(slots):
        result.issues['no_dialogue'] += 1
        return result
    # Suffixes are hints. Require native container evidence before labelling
    # an engine. A generic ASAR additionally needs Tyrano's internal files.
    if engine is not tyrano:
        if archives or result.issues.get('xp3_protected') or result.xp3_notes - {'zero_header'}:
            result.engine = engine.ENGINE
        else:
            result.candidates_engines = (engine.ENGINE,)
    result.conflicts = len(conflicts)
    if engine is kirikiri and archives and not slots and kirikiri.unreadable_patch(paths, archives):
        result.xp3_notes.add('patch_unknown')
        result.issues['ambiguous'] += 1
        return result
    stock_slots = {p: kiri_locales.original_slot(s) for p, s in slots.items()} if slots else slots
    localized = kiri_autopath.localized_images(stock_slots, paths, conflicts)
    if localized:
        # A partial scan may retain the language archive even if the base
        # later fails a codec probe. Authenticate both inputs independently.
        original = next(row for row in archives if row[0] == 'data.xp3')
        with open_readonly(root, original[0]) as stream:
            _require(dict(file_identity(stream)) == original[1], 'source_changed')
            _require(_digest(stream, check) == slots[original[0]].digest, 'source_changed')
            _require(dict(file_identity(stream)) == original[1], 'source_changed')
        result.dependencies[original[0]] = original[1]
    pair = None
    edited_pair = None
    reopen = None
    stock = None
    if engine is kirikiri and not slots:
        local_seven = kiri_seven_revision.choose(archives, paths, source_locale, result)
        stock = local_seven or kiri_chrono.route(archives, paths, source_locale, result)
        if stock is None:
            stock = kiri_stock.detect(archives, paths, source_locale, result, result.xp3_signatures)
        if stock == 'refused':
            return result
        if stock:
            if local_seven:
                for path, identity, _, _ in archives:
                    if path != 'data.xp3':
                        with open_readonly(root, path) as stream:
                            _require(dict(file_identity(stream)) == identity, 'source_changed')
                            kiri_stock.validate(stock, path, _digest(stream, check))
                            _require(dict(file_identity(stream)) == identity, 'source_changed')
            options['stock'] = stock
            for path, identity, _, _ in archives:
                result.dependencies[path] = identity
        else:
            try:
                edited_pair = kiri_reopen.paired(archives, paths, result.xp3_signatures, result.xp3_layouts)
                edition = edited_pair or kiri_kag.choose(archives, paths, result.xp3_signatures)
            except GameAssetError:
                result.issues['ambiguous'] += 1
                return result
            if isinstance(edition, kiri_kag.Pair):
                result.languages.add('en')
                if source_locale and source_locale != 'en':
                    result.issues['language_variant'] += 1
                    return result
                # Only this exact pair may use the patch's English text and
                # images. Omit base scripts, even when their paths differ.
                archives.sort(key=lambda row: row[0] != edition.patch.path)
                patch_path, identity, spec, _ = archives[0]
                with open_readonly(root, patch_path) as stream:
                    _require(dict(file_identity(stream)) == identity, 'source_changed')
                    if not edited_pair:
                        _require(_digest(stream, check) == edition.patch.digest, 'source_changed')
                    index = assets.inspect(spec.codec_id, stream, spec.config)
                    pair = edition.select(m.name for m in index.members)
                archives = [(p, ident, ref, p == patch_path) for p, ident, ref, _ in archives]
                result.dependencies.update({p: ident for p, ident, _, _ in archives})
                conflicts = set()
            elif edition:
                result.languages.add(edition.locale)
                if source_locale and source_locale != edition.locale:
                    result.issues['language_variant'] += 1
                    return result
                options['kag'] = edition
            else:
                try:
                    reopen = kiri_reopen.choose(archives, paths, result.xp3_layouts)
                except GameAssetError:
                    result.issues['ambiguous'] += 1
                    return result
    if engine is kirikiri and kunado.recognize(root, archives, assets, check):
        return kunado.discover(root, paths, archives, result, assets, formats, source_locale,
                               target_locale, name or root.name, check, progress, temp_dir,
                               shared_picker=kunado_shared_picker)
    if engine is kirikiri and {'g_senjou_no_maou.exe', 'g_senjou_no_maou.cf'}.issubset(paths):
        # Layout hints are names only. The reader still requires a literal
        # speaker in visible text in each script. Never run or parse the EXE.
        options['nm_layout'] = True
    if engine is kirikiri and any(spec.codec_id == kirikiri.WEE3_CODEC for _, _, spec, _ in archives):
        result.languages.add('en')
        if source_locale and source_locale != 'en':
            result.issues['language_variant'] += 1
            return result
    if engine is kirikiri and any(spec.config.get('variant') in kirikiri.ADDITIONAL_VARIANTS
                                  for _, _, spec, _ in archives):
        # An unreadable sibling may shadow a scenario. Never guess order.
        if conflicts or any(result.issues[k] for k in ('xp3_protected', 'unsupported', 'limit')):
            if conflicts:
                result.issues['ambiguous'] += 1
            return result
    if engine is loose_moon and source_locale not in result.languages:
        result.issues['language_variant' if source_locale else 'source_language'] = 1
        return result
    if engine is renpy:
        renpy.finalize(options['tracks'], conflicts, result)
    if hasattr(engine, 'checked_archives'):
        archives = engine.checked_archives(archives)
    sources = []
    script_count = sum(has_dialogue for _, _, _, has_dialogue in archives)
    latin = (engine is amaterasu and amaterasu_latin is True
             and target_locale.partition('-')[0].casefold() in ('pl', 'tr'))
    # Approximate file work by bytes, reporting validation and both rebuilds
    # separately even for a game shipped as one large archive.
    weights = _progress_weights(engine, archives, script_count)
    overall = sum(weights)
    finished = 0
    for pos, (path, identity, spec, dialogue) in enumerate(archives):
        check()
        start = finished
        size = max(1, identity['size'])
        finished += weights[pos]

        last_percent = -1

        def advance(percent, base=start, weight=weights[pos]):
            nonlocal last_percent
            if percent > last_percent:
                progress(base + weight * percent // 100, overall)
                last_percent = percent

        advance(0)
        if not dialogue and not result.lines:
            result.issues['no_dialogue'] += 1
            break
        if engine is ons and source_locale and pos == script_count:
            # All ONS text comes from the loose entry point. Its native
            # rules already settle the language before image-only archives.
            locales = _plan(engine, sources, name or root.name).source_locales
            if locales and source_locale not in locales:
                result.languages.update(locales)
                result.issues['language_variant'] += 1
                return replace(result, witnesses=[], evidence=[], lines=0, speaker_lines=0, images=0)
        # RPA3 writes the original payload followed by replacements and a
        # bounded new index. Other codecs keep their existing per-file limit.
        maximum = _MAX_RPA if engine is renpy and path.casefold().endswith('.rpa') else _MAX_FILE
        if size > maximum or (size > _MAX_FILE and disk_usage(temp_dir or gettempdir()).free
                              <= size + _MAX_TEMP_GROWTH + 128 * _CHUNK):
            result.issues['limit'] += 1
            continue
        try:
            with open_readonly(root, path) as stream:
                _require(dict(file_identity(stream)) == identity, 'source_changed')
                index = assets.inspect(spec.codec_id, stream, spec.config)
                active = dict(options, slot=slots[path]) if slots else options
                if engine is kirikiri and kag_unicode is True:
                    active = dict(active, kag_unicode=True)
                if edited_pair or reopen:
                    def visit(keys, receive):
                        assets.read_members(spec.codec_id, stream, index, keys, receive, spec.config)
                    if edited_pair:
                        reviewed = kiri_reopen.verify_pair(result.xp3_layouts, pair[path], index,
                                                           visit, assets, formats, check)
                    else:
                        reviewed = kiri_reopen.verify(result.xp3_layouts[path], reopen, index,
                                                      visit, assets, formats, check)
                        result.languages.add(reopen.locale)
                        if source_locale and source_locale != reopen.locale:
                            result.issues['language_variant'] += 1
                            return result
                    active = dict(options, reopened=reviewed)
                elif pair:
                    active = dict(options, kag=pair[path])
                if slots and slots[path].title in ('marco', 'nora'):
                    active['psb_locale'] = source_locale
                excluded = conflicts - localized[1] if localized and path == localized[0] else conflicts
                source = _qualify(engine, path, stream, index, spec, excluded, active, assets, formats,
                                  check, text, result, temp_dir, identity,
                                  require_dialogue=not result.lines and pos + 1 == script_count,
                                  advance=advance, latin=latin, reopened_pair=bool(edited_pair),
                                  single_language_file=bool(slots and len(slots) == 1))
            if source:
                if edited_pair:
                    kiri_reopen.check_pair_source(result.xp3_layouts, source, result.xp3_signatures[path])
                sources.append(source)
        except _FAILURES as error:
            check()
            code = getattr(error, 'code', '')
            if code in ('source_changed', 'cancelled'):
                raise
            if engine is kirikiri and code == 'checksum':
                result.xp3_notes.add('integrity')
            result.issues['limit' if code == 'limit' else 'roundtrip'] += 1
    local_group = slots and any(kiri_locales.nora_revision(s.variant) or kiri_locales.marco_art_revision(s.variant)
                                or s.variant.startswith('plain-marco-patch-local-') or getattr(s, 'base_track', '')
                                for s in slots.values())
    if ((pair and len(sources) != 2) or (local_group and len(sources) != len(slots))
            or (engine is kirikiri and kiri_locales.nora_labels(sources) and len(sources) != 4)
            or (engine is kirikiri and len(sources) != 4
                and any(kiri_chrono.local(row[2].config.get('variant')) for row in archives))):
        result.issues['roundtrip'] += 1
        return replace(result, witnesses=[], evidence=[], dependencies={}, lines=0, speaker_lines=0, images=0)
    if not result.lines:
        if engine is renpy and options['tracks'].selected:
            result.issues['track_unavailable'] = max(1, result.issues['track_unavailable'])
        if result.languages and (not source_locale or 'language_variant' in result.issues):
            result.issues['source_language'] = 1
        result.issues['no_dialogue'] = 1
        return result
    if (engine is kirikiri and not stock and _JP_PAIRED in (codecs := _dialogue_codecs(sources))
            and len(codecs) != 1):
        # A language-specific writer cannot establish the source language
        # of unrelated KAG branches discovered in the same installation.
        rejected = Result(engine=result.engine, layout=result.layout, issues=result.issues)
        rejected.issues['ambiguous'] += 1
        return rejected
    for path, identity in result.dependencies.items():
        assert_unchanged(root, path, identity)
    for item in result.witnesses:
        assert_unchanged(root, item['relative_path'], item['identity'])
    profile = _plan(engine, sources, name or root.name)
    capabilities = profile_capabilities(profile, assets, formats)
    _require(capabilities['read'] and capabilities['write'], 'codec_unavailable')
    result.profile = profile
    if engine is kirikiri and kag_unicode is True and any(
            r.codec.config.get('variant') == 'kag-unicode-auto-v1' for s in sources for r in s.rules):
        result.kag_unicode = 'selected'
    if profile.source_locales:
        result.languages.update(profile.source_locales)
        if source_locale and source_locale not in profile.source_locales:
            # The normal admission check would reject this selection after
            # activation. Give the user a chance to rescan before that point.
            result.issues['language_variant'] += 1
            return replace(result, profile=None, witnesses=[], evidence=[], lines=0, speaker_lines=0, images=0)
    if engine is kirikiri and len(sources) == 1 and sources[0].archive.codec_id == kirikiri.WEE3_CODEC:
        selected = sources[0].archive.config.get('variant') in kirikiri.WEE3_MUSIC_VARIANTS
        result.wee3_music_metadata = 'selected' if selected else 'available'
    return result
