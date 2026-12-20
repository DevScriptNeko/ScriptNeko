# SPDX-License-Identifier: GPL-3.0-only
"""Optional editor labels for eight unambiguous single-quote narration records."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document

from .cast_display_sce import MusicusCastDisplaySce
from .sce import ARGS3, CALL, TEXT, VOICE, fail
from .voice_routines import code_pin


FORMAT = 'vn_yox_plain:musicus-sce-narrated-roles'
# Masked script digest, text address, exact clip, original pool index and length,
# stock text digest, and the same-record source attribution. No dialogue text.
LINKS = (
    ('605d845774425dc274eca72d09d88326da0137a04f643a5f1a04c1f4c2759d51', 10720, 3032, 273, 389, '7d09afbb5fbb2df06cf06338e6e3c49af945c1a3ecb09a7720752ae00d52a625', 'Nonaka-san'),
    ('816682ba1440cc4a1eadc3286ea8fa41c7950e9ded48c9c44d71e65996900dda', 2763, 3204, 60, 105, '24b5956f859c3901e0143abc6a84062d85c2ef61560fddc0366e3d6319c29743', 'Mari-san'),
    ('165ac6e3ee7197756cc60104384eeb69d39d087a37e79d5dbef08dbf8a85eb47', 10083, 3686, 220, 376, '7fb03494d19ca85e1a6e589d5153a9d52e05a945fb495f46874010b437e62c71', "Ogawa-san's mother"),
    ('8cbcaa8faf7ede36e5bf6ce3925d96ecd28532066af361c75dc54d068a56bc77', 6304, 4190, 135, 324, '0204f491a494f2d2ff6109d71cbf01a7307fa06abe551c47b14c31d707891eb2', 'Minokawa-san'),
    ('96ef2760825eb8bb76c54237ad96d3796d843e7f3cc2bbf50ab9f141a1db0978', 15364, 4537, 364, 365, '24e282c0c9645e5451f64527b84061a7d86fe0a5a3399607f05cf0934f447a49', "Ozaki-san's mother"),
    ('1ce7ed2e7e4aa1f9cd430ac5ba4df1159685c4cfa1424b7038cee5bb69588fb1', 3661, 4638, 77, 295, '12d563728434872a0c46650211ccdd4b5f9481c497caecad503bf1ccd5dfc97f', 'Nozaki-san'),
    ('1ce7ed2e7e4aa1f9cd430ac5ba4df1159685c4cfa1424b7038cee5bb69588fb1', 5201, 4639, 110, 295, '663a0da3d39674f44a2b671e9cf3107cfeef91699dcb16c30365376e6120b111', 'Nozaki-san'),
    ('d618380b5840d3170cbf8a79557184e6088e184bf6290a0776257041aa013e4d', 985, 5247, 19, 212, '315da998755dcf2ff6b37b78f67d05a2e542b94c187c6b86532d4441093c7565', 'Rok-kun'),
)


class NarratedRoles:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    validate_config = staticmethod(MusicusCastDisplaySce.validate_config)

    @staticmethod
    def _project(document):
        script = document.state[0]
        fingerprint = code_pin(script)
        labels = {}
        for pin, address, clip, original, count, text_hash, name in LINKS:
            if fingerprint != pin:
                continue
            key = f'sce-{address:06x}'
            position = next((i for i, row in enumerate(script.rows) if row[0] == address), -1)
            if (position < 2 or script.rows[position][1] != TEXT
                    or script.rows[position-1][1:] != (CALL, ((1, VOICE),))
                    or script.rows[position-2][1:] != (ARGS3, ((1, 30), (1, clip), (1, 0xffffffff)))
                    or len(script.offsets) < count or key in labels):
                fail('snapshot', 'The recorded MUSICUS! voice reference changed')
            active = script.rows[position][2][0][1]
            stock = script.pool[script.offsets[original]:].split(b'\0', 1)[0]
            if ((active < count and active != original) or sha256(stock).hexdigest() != text_hash
                    or sum(u.key == key and u.speaker == 'MOB/UNI' for u in document.units) != 1):
                fail('snapshot', 'The original MUSICUS! attribution is missing or changed')
            labels[key] = name
        units = tuple(replace(u, speaker=labels[u.key]) if u.key in labels else u for u in document.units)
        return replace(document, format_id=FORMAT, units=units)

    def parse(self, raw, config):
        return self._project(MusicusCastDisplaySce().parse(raw, config))

    def render(self, document, replacements, config):
        if type(document) is not Document:
            fail('contract', 'The narrated role format requires a native document')
        base = MusicusCastDisplaySce()
        baseline = base.parse(document.raw, config)
        if self._project(baseline) != document or document.state != baseline.state:
            fail('snapshot', 'The MUSICUS! roles or source snapshot changed')
        return base.render(baseline, replacements, config)
