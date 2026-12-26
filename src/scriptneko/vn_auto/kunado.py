"""One known plain XP3 edition, using the existing native package providers.

No executable is loaded. The codec requires one immutable, pinned edition
marker, which must be identical after both rebuilds. No catalogue-wide DLL
selection and no game registration are involved.
"""
from contextlib import ExitStack
from dataclasses import dataclass
from fnmatch import fnmatchcase

from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.contracts import (
    CodecRef, GameAssetRule, GamePackage, NativeFile, MAX_ARCHIVE_BYTES, MAX_ARCHIVE_MEMBERS,
)
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.game_library.paths import assert_unchanged, file_identity, open_readonly
from .model import Binding, Container
from . import kirikiri

DATA = 'data.xp3'
STOCK_SIZE = 2_140_255_315
REVISION = 'kunado-local-v1'
MARKER = 'plugin/addFont.dll'
FILES = (NativeFile(DATA, 'db8ce0984a1e4302a87e5c78af61ad0e51165dc6568dac5a8b432afa974e8ced'),
         NativeFile(MARKER, '66dcecbeb7980746a877670f64deb0201f0bf78cc97d70b190e077927d0be0e0'))
INDEXES = {
    DATA: '2718c675f3c317dabc0c618f986206284745f00f6b708335c5472be0146702ba',
    'video.xp3': '3b2bff5a14324a478e43fd200f554d822c2878bf48ed7fa885b4ffb588551c21',
    'voice.xp3': '27c0961e2dc184e98708086df5d2c9f59a3b686b2d6de234ebda496376b80cbe',
}
LOCALES = {'en': ('en', 'kunado-linked-native-display-name-package'),
           'zh-CN': ('zhcn', 'kunado-zh-cn-stock-package'),
           'zh-TW': ('zhtw', 'kunado-zh-tw-stock-package')}
TABLES = ('_nameLang', '_selectLang', '_systemLang', '_musicLang', '_titleLang')
PICKER = 'macro/YesNoDialogLayer.ks'
PICKER_VARIANT = 'kunado-language-picker-v1'


def _ref(codec, **config):
    return CodecRef('vn_kirikiri:' + codec, '1.0.0', config)


def package(locale, *, shared_picker=False, digest=None):
    if type(shared_picker) is not bool:
        raise ValueError('The shared Kunado language picker requires an explicit boolean')
    slot, codec = LOCALES[locale]
    parent = 'lang/lang_' + slot + '/'
    if locale == 'en':
        story = _ref('kunado-linked-native-display-name-dictionary',
                     variant='kunado-linked-native-display-name-dictionary-v1')
        table = 'kunado-display-table'
    else:
        story = _ref('kunado-linked-chinese-story', variant='stock-kunado-linked-chinese-story-v1')
        table = 'kunado-chinese-display-table'
    rules = (
        GameAssetRule(parent + '*.tjs', 'dialogue', story),
        GameAssetRule('*.png', 'image', _ref('png', format='png')),
        GameAssetRule('system/Ham/assets/userconf/sectionbutton.tlg', 'image',
                      _ref('tlg5-rgba', variant='tlg5-four-channel-straight-alpha-v1')),
        GameAssetRule('system/Ham/assets/bookmark/img_nodata.tlg', 'image',
                      _ref('tlg5-opaque-additive', variant='tlg5-sds-rgb-addalpha-opaque-v1')),
        *(GameAssetRule(parent + key + '.ks', 'dialogue', _ref(table, table=key)) for key in TABLES),
    )
    if shared_picker:
        rules += (GameAssetRule(PICKER, 'dialogue', _ref('kunado-display-table', table='_languagePicker')),)
    variant = PICKER_VARIANT if shared_picker else 'kunado-en-unprotected-xp3-v1'
    files, revision = FILES, {}
    if digest is not None and digest != FILES[0].sha256:
        files = (NativeFile(DATA, digest), FILES[1])
        revision = {'revision': REVISION + ':' + digest}
    ref = _ref(codec, variant=variant, archive_file=DATA, marker_file=MARKER, **revision)
    return GamePackage(DATA, ref, files, rules)


def locale_for(sources):
    from .scan import _require
    supplied = tuple(sources)
    _require(len(supplied) == 1 and type(supplied[0]) is GamePackage and len(supplied[0].files) == 2, 'lineage')
    digest = supplied[0].files[0].sha256
    matches = [locale for locale in LOCALES for enabled in (False, True)
               if supplied == (package(locale, shared_picker=enabled, digest=digest),)]
    _require(len(matches) == 1, 'lineage')
    return matches[0]


@dataclass
class _Bindings:
    rules: tuple

    def _rule(self, name):
        return next((r for r in self.rules if fnmatchcase(name, r.pattern)), None)

    def dialogue(self, path, name):
        return bool((r := self._rule(name)) and r.kind == 'dialogue')

    def member_candidate(self, path, name):
        return self._rule(name) is not None

    def binding(self, path, name, raw, names):
        r = self._rule(name)
        return Binding(r.kind, r.codec.codec_id, dict(r.codec.config))

    @staticmethod
    def standalone_probe(binding):
        # The name table changes the derived speaker metadata in the other
        # 38 documents. Check its writer independently, then keep it unchanged
        # in the joint archive trial so every other edit is verifiable.
        return binding.config.get('table') == '_nameLang'

    def verified_rules(self, members, accepted):
        from .scan import _require
        totals = [0] * len(self.rules)
        for m in members:
            rule = self._rule(m.name)
            if rule:
                _require(accepted.get(m.name) == (rule.kind, rule.codec))
                totals[self.rules.index(rule)] += 1
        expected = [38, 15637, 1, 1, 1, 1, 1, 1, 1]
        if self.rules[-1].pattern == PICKER:
            expected.append(1)
        _require(totals == expected and sum(totals) == len(accepted))
        return self.rules


def recognize(root, archives, assets, check):
    by_path = {path: (ident, spec) for path, ident, spec, _ in archives}
    if DATA not in by_path or by_path[DATA][0]['size'] < STOCK_SIZE:
        return False
    identity, spec = by_path[DATA]
    if identity['size'] > STOCK_SIZE:
        # A routing hint only. The package reader independently proves the
        # full stock prefix, every added byte, each native edit and the marker.
        if (by_path.keys() != INDEXES.keys() or spec.codec_id != 'vn_kirikiri:xp3'
                or spec.config.get('variant') != 'standard-unprotected-chain-v1'):
            return False
        for path in ('video.xp3', 'voice.xp3'):
            sibling_id, container = by_path[path]
            check()
            with open_readonly(root, path) as stream:
                from .scan import _require
                _require(dict(file_identity(stream)) == sibling_id, 'source_changed')
                sibling = assets.inspect(container.codec_id, stream, container.config)
                if sibling.state.signature.hex() != INDEXES[path]:
                    return False
        return True
    check()
    with open_readonly(root, DATA) as stream:
        if dict(file_identity(stream)) != identity:
            from scriptneko.game_assets.contracts import GameAssetError
            raise GameAssetError('source_changed', 'XP3 input changed during recognition')
        index = assets.inspect(spec.codec_id, stream, spec.config)
        return index.state.signature.hex() == INDEXES[DATA]


def discover(root, paths, archives, result, assets, formats, source, target, name, check, progress, temp_dir,
             *, shared_picker=False):
    from . import scan as core
    from .package_trial import PackageTrial
    result.languages.update(LOCALES)
    xp3 = {p for p in paths.values() if kirikiri.interested(p)}
    if (result.issues or result.conflicts or xp3 != INDEXES.keys()
            or {a[0] for a in archives} != xp3 or paths.get(MARKER.casefold()) != MARKER
            or any(p.endswith(('.ks', '.tjs')) for p in paths)):
        result.issues['ambiguous'] += 1
        return result
    if source not in LOCALES:
        result.issues['language_variant' if source else 'source_language'] += 1
        return result
    context = NativePackageContext(source, target)
    try:
        for path, identity, container, _ in archives:
            check()
            if path != DATA:
                with open_readonly(root, path) as stream:
                    core._require(dict(file_identity(stream)) == identity, 'source_changed')
                    sibling = assets.inspect(container.codec_id, stream, container.config)
                    core._require(sibling.state.signature.hex() == INDEXES[path], 'ambiguous')
                result.dependencies[path] = identity
        with ExitStack() as stack:
            streams, identities = {}, {}
            for file, size in zip(FILES, (STOCK_SIZE, 81920), strict=True):
                stream = stack.enter_context(open_readonly(root, file.name))
                identities[file.name] = dict(file_identity(stream))
                length = identities[file.name]['size']
                local = file.name == DATA and STOCK_SIZE < length < MAX_ARCHIVE_BYTES
                core._require(local or length == size, 'unsupported')
                digest = core._digest(stream, check)
                core._require(local or digest == file.sha256, 'unsupported')
                if file.name == DATA:
                    expected = package(source, shared_picker=shared_picker, digest=digest)
                stream.seek(0)
                streams[file.name] = stream
            core._require(identities[DATA] == next(a[1] for a in archives if a[0] == DATA), 'source_changed')
            spec = Container(expected.archive.codec_id, dict(expected.archive.config))
            assets.validate_package_context(spec.codec_id, spec.config, context=context)
            trial = PackageTrial(DATA, spec, assets, context, identities, check, temp_dir)
            index = trial.inspect(streams)
            core._require(len(index.members) <= MAX_ARCHIVE_MEMBERS
                          and sum(m.size for m in index.members) <= MAX_ARCHIVE_BYTES, 'limit')
            attempt = core.Result()
            item = core._qualify(_Bindings(expected.rules), DATA, streams, index, spec, set(), {},
                                 assets, formats, check, core._trial_text(target), attempt, temp_dir,
                                 identities[DATA], require_dialogue=True,
                                 advance=lambda n: progress(n, 100), package=trial)
            core._require(item == expected and not attempt.issues and attempt.lines > 0
                          and attempt.images == 15639 and attempt.speaker_lines > 0)
            evidence = attempt.evidence[0]
            core._require(evidence['trials'] == 8 + int(shared_picker)
                          and evidence['edited_sha256'][MARKER] == FILES[1].sha256
                          and evidence['edited_sha256'][DATA] != expected.files[0].sha256)
            for path, identity in {**identities, **result.dependencies}.items():
                assert_unchanged(root, path, identity)
            profile = core._plan(kirikiri, (item,), name)
            capabilities = profile_capabilities(profile, assets, formats)
            core._require(capabilities['read'] and capabilities['write'], 'codec_unavailable')
    except core._FAILURES as error:
        check()
        code = getattr(error, 'code', '')
        if code in ('source_changed', 'cancelled', 'codec_unavailable'):
            raise
        result.issues[code if code in ('ambiguous', 'unsupported', 'limit') else 'roundtrip'] += 1
        return result
    result.lines, result.speaker_lines, result.images = attempt.lines, attempt.speaker_lines, attempt.images
    result.witnesses, result.evidence, result.profile = attempt.witnesses, attempt.evidence, profile
    result.kunado_shared_picker = 'selected' if shared_picker else 'available'
    progress(100, 100)
    return result
