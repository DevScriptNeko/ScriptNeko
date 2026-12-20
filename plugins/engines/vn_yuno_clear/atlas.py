# SPDX-License-Identifier: GPL-3.0-only
"""Literal YU-NO Steam 912450 atlas transcription. No dictionary corrections."""
from dataclasses import replace
from hashlib import sha256
from plugins.vn_mages_sc3 import scenario
from scriptneko.sdk import FormatError

# Reserve three internal scalars for the multi-scalar forms and the earlier
# circled-16 style. Neither the host nor the script sees these noncharacters.
_EARLY = '\ufdd0'
_MARKS = {_EARLY:'⑯', '\ufdd1':'ρ\u0305', '\ufdd2':'φ\u0305'}
_PIN = 'f1e61be1f54c9dea389d86270b25c2d50df121a4a93abec4aea3d92128a8d9ed'


def require(ok):
    if not ok:
        raise FormatError('atlas', 'Expected the qualified YU-NO font and glyph sequence')


def settings(config):
    cfg = dict(scenario._configuration(config))
    require(cfg['variant'] == scenario.SPEAKER_VARIANT and sha256(cfg['charset'].encode()).hexdigest() == _PIN)
    chars = list(cfg['charset'])
    chars[269:272] = list(_MARKS)
    chars[3649], chars[3807], chars[3817] = '‐', '祓', '鑽'
    cfg['charset'] = ''.join(chars)
    return cfg


def visible(inner):
    def unit(u):
        # Both ⑯ styles are native and occur in separate units. Refuse a
        # mixed unit instead of silently merging styles during a later edit.
        require(_EARLY not in u.source or '⑯' not in u.source)
        require(not u.speaker or not any(c in u.speaker for c in _MARKS))
        return replace(u, source=u.source.translate(str.maketrans(_MARKS)))
    return replace(inner, units=tuple(unit(u) for u in inner.units))


def internal(value, original):
    require(not any(c in value for c in _MARKS))
    for code, text in _MARKS.items():
        if code != _EARLY or code in original:
            value = value.replace(text, code)
    return value


class Atlas(scenario.Sc3Adapter):
    format_id = 'vn_yuno_clear:atlas'

    def validate_config(self, config):
        settings(config)

    def parse(self, raw, config):
        return visible(super().parse(raw, settings(config)))

    def render(self, document, translations, config):
        captured = scenario._identity(document)
        cfg = settings(config)
        parsed = super().parse(document.raw, cfg)
        require(captured == scenario._identity(visible(parsed)))
        originals = {u.key:u.source for u in parsed.units}
        targets = scenario._targets(translations, originals)
        changes = {key:internal(text, originals[key]) for key,text in targets.items()}
        result = super().render(parsed, changes, cfg)
        require(scenario._identity(document) == captured)
        return result
