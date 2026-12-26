# SPDX-License-Identifier: GPL-3.0-only
"""Read the game's exact collective display label, never an inferred cast."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import json

from scriptneko.sdk import Document, FormatError

from . import nora, psb_plain


VARIANT = 'nora-labels-v1'
# Internal scenario ID -> (scene, row, immutable attribution digest, eligible columns).
# The archive independently checks the original directory, payload and language.
_PINS = {
    '007b5c08fe292b9894c400606e32d37aec395e476636d5db0696f70cfcb16de5': (
        (0, 57, 'aa40afe1c0c51d76c5f3f8a4d71a958bb98df2db95274824ebbdd276009e155c', (0, 1, 2, 3)),
        (0, 58, '17a39fb146257616f29e3ea896517ef84dba42475951e595220d4ff3ac6995ae', (1, 2, 3)),
        (0, 64, 'd1f0a6f58c3f77c44bcadf3afc3b7895b1f684cfaed896189a4923935f343377', (1, 2, 3)),
    ),
    '29e3f9bc8bcc3c662db8c385d74c4420088adca39d206cada61b0c411b00b00b': (
        (2, 16, '3b1f4a1591231b19217c8e2f3e228d0e592542e349ef8589ce07096f39ed113a', (0, 1, 2, 3)),
    ),
    '33742c733a11a2cfc9fe2eb29dbafeea8da0dbb3399988d7ebe49c83b0169503': (
        (0, 10, '117fa2637e5bca1123554f5c922a3c4332007834f7cb86d99a25e0f56ff53847', (1, 2, 3)),
        (0, 12, '9822b09454ed47b8ee0040c10e8395fe4b265acb912ef7acd5c00150a24b5bce', (1, 2, 3)),
        (0, 28, 'e03c13211b982e08e015cd0ac62cd2bb4cf8e0ffa6e66550d4c344f323c1fe65', (1, 2, 3)),
    ),
    '384c104b2d6870d63347591e8af0b29c50430b7dba878b46b38405bfed54a15f': (
        (0, 223, '5b630bdad6f1963b288da0d42f22aa05653fa0268509eedd89c35ba8e3d82adf', (1, 2, 3)),
    ),
    '46084dc0883fbadd615ff562171848c89e67258e6d0e01bef0bd21c89fe78a4a': (
        (0, 104, 'b98caf15cc535ab691e641f5afd009c97e7d883cba0114cb0af866fa735058ea', (1, 2, 3)),
    ),
    '4a431595ac964b67aa8d8303908959a6a4ca8816ed94cdf69b1a00061dd62e8d': (
        (0, 74, '0a54e7b399d5f5f5b58dd256e110c6c89b3a1c2be5506ff6de6b2d3d3d9d8bc2', (0, 1, 2, 3)),
    ),
    '5185481338c4234591870df794ddd838a0fd303c9474b1eeab18f245e1ec43cc': (
        (1, 32, '1c2e7c2e727ad9c347c109148d6748dc67e2cc5fbb7beb14f273ab6730956677', (0, 1, 2, 3)),
    ),
    '67169e5b4464ba7f2c5d5e3b0c1ffeb12c0914ee313de1fc567650a4f5be4f2f': (
        (0, 153, 'af04efad1f23bade4eb42ef65a2dbfc94c0f1bbf2206fa1a136f0bc937747f19', (1,)),
    ),
    '7dbf5e06c5cca9128c79bcab6dc7ae9e0f0bdd138b184c6a4ff7016ccb218cae': (
        (0, 145, 'e8bd5c5085a2493e98ad5c97ba44f7565af4c048d129f9ded3e62f305b0d6344', (1, 2, 3)),
        (0, 159, 'b8d66b1cc9dcf0d715474cd5f413440a6b70ed2964e8a67fa608d88d24807e9b', (1, 2, 3)),
        (0, 215, '90054ede0100cbf68453b15e1236618ee5c03b1a8f4b05ac06351c3377b70cd5', (1, 2, 3)),
    ),
    'ad0f360cbb9712fc4b0bcbc7cdd99f52ab563a5661a6a347b886fb1b8c876baf': (
        (0, 35, 'dcb1b9bba88f9732b2152165b6777ac466b2ae9ec760e0d356a43713cca95fc3', (0, 1, 2, 3)),
    ),
    'ad17cfe184f1af2117941f924cf0cbd4432f60ca61f88778728cb9d1c3d6bcd2': (
        (0, 127, '16377fc686d31e696aca1de0a3f9564c98b1ff6ad5df7e79d2534fcba846e423', (0, 1, 2, 3)),
    ),
    'b2402500eb794a638f3f69d62cb03c6b002f16ce78a40f724ed1df99ac954312': (
        (0, 103, 'a1b11efe48e299ef63c8827232209cb75e588d24b02acd0692f69eb9f40fd3c3', (0, 1, 2, 3)),
        (0, 108, '7e33d190cf87b835175bfd8bb91b8aead1eb2eb407ef0dced5a3903e2ad70156', (0, 1, 2, 3)),
        (0, 110, '7578e505ce72a3dd1ab3203cfbba92fef455d1cda0d8b103a42eb73649773836', (0, 1, 2, 3)),
    ),
    'b82965e52c973a725ff25981730fc1ce34c935aac15fe04f81f6593ed69b6322': (
        (0, 266, '76d70e198be03d38b468eb29604212ad71fb0805cb2d5cc873a9ffd25e567ec3', (1,)),
    ),
    'd11d010190b46c7f5b06ee6fe534d8b963b0bb1babf89b376abee10816127d1e': (
        (0, 89, 'd0176cadd194058565ee775c52ac62f48ad0c4a29a7e61f4b002024a90265918', (1, 2, 3)),
        (0, 91, '9ec725e1467d052b19f1e6c9bb9edf6376a1016436d77c697839374c50c30407', (1, 2, 3)),
    ),
    'dcf10ab64dc8eb6783898f7e6fcd357d1051692f6960040f88a5dab2801ad476': (
        (0, 229, '9def1f3a1f4f8ceaf076e815f8bc3f73273516e499ae936f153fd5aa2e13fd8e', (1, 2, 3)),
    ),
    'e1c4690fb1f93ba68ee731365ac3c5e4604298a35069d9325607d4acb0647c2d': (
        (1, 16, 'cbf3ab40efa78c48faa65cc8e6c50a31b89178b149ba71656122a172945df081', (0, 1, 2, 3)),
    ),
    'f4e209ca3196fe6f2a43c15e80a38b61660b16c870e70298c2675dbdc0de889a': (
        (0, 129, '6c858ccca295f7152f85307b67102e24500bc1e486e9b9c8713638b6ddf6c588', (1, 2, 3)),
    ),
}


@dataclass(frozen=True)
class _State:
    source: nora._State
    labels: tuple


def _check(ok):
    if not ok:
        raise FormatError('structure', 'Expected the reviewed Nora group label and voice metadata')


def config(locale):
    return {**nora.config(locale), 'variant': VARIANT}


def _capture(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected a Nora label language selection')
    options = {}
    for key in settings:
        if type(key) is not str or key not in ('variant', 'locale') or key in options:
            raise FormatError('config', 'Unexpected Nora label option')
        options[key] = settings[key]
    if type(options.get('variant')) is not str or options['variant'] != VARIANT:
        raise FormatError('config', 'Invalid Nora label variant')
    return config(options.get('locale'))['locale']


def validate_config(settings):
    _capture(settings)


def _identity(name, scene, ordinal, row):
    # Include the exact voice records, mirrored alias and all four names,
    # including absent ones. Never depend on any editable text or pool offsets.
    info = [name, scene, ordinal, row[0], row[1], [c[0] for c in row[2]], row[3], row[4]]
    digest = sha256()
    size = 0
    for part in json.JSONEncoder(sort_keys=True, separators=(',', ':'), allow_nan=False).iterencode(info):
        size += len(part)
        _check(size <= 65536)
        digest.update(part.encode('ascii'))
    return digest.hexdigest()


def _read(raw, locale):
    root = psb_plain.parse(raw).root
    source = nora._project(raw, root, locale)
    language = nora._LOCALES.index(locale)
    pins = _PINS.get(sha256(root['name'].encode()).hexdigest())
    _check(pins)
    names = {}
    for scene, ordinal, expected, columns in pins:
        _check(scene < len(root['scenes']))
        rows = root['scenes'][scene].get('texts', ())
        _check(ordinal < len(rows))
        row = rows[ordinal]
        _check(_identity(root['name'], scene, ordinal, row) == expected)
        if language not in columns:
            continue
        label = row[2][language][0]
        _check(label and len(label) <= 160 and label == label.strip()
               and nora._safe(label.replace('&', '＆')))
        names[(scene, ordinal)] = str(label)
    labels = {}
    used = set()
    for path, _, _, refs in source.state.groups:
        position = path[1], path[3]
        if path[2] == 'texts' and position in names:
            used.add(position)
            for key, _ in refs:
                labels[key] = names[position]
    _check(names and names.keys() == used)
    _check(all(u.speaker is None for u in source.units if u.key in labels))
    units = tuple(replace(u, speaker=labels[u.key]) if u.key in labels else u for u in source.units)
    state = _State(source.state, tuple(labels.items()))
    return source, Document(source.format_id, raw, units, state)


def parse(raw, config):
    return _read(raw, _capture(config))[1]


def render(document, translations, config):
    if type(document) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected a reviewed Nora dialogue document')
    locale = _capture(config)
    source, checked = _read(document.raw, locale)

    def verify():
        if (type(document.raw) is not bytes or type(document.api_version) is not int or document != checked
                or type(document.state) is not _State or document.state != checked.state):
            raise FormatError('snapshot', 'The Nora dialogue or group label changed')

    verify()
    output = nora.render(source, translations, nora.config(locale))
    verify()
    if output != checked.raw:
        fresh = _read(output, locale)[1]
        _check(checked.state.labels == fresh.state.labels)
    return output
