# SPDX-License-Identifier: GPL-3.0-only
"""Host admission for exact Kunado bilingual font inputs and streamed archives."""

from pathlib import Path

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.errors import PatchError

from scriptneko.game_patches import kunado_ofl_native as native

DATA = 'data.xp3'
FIELD = 'kunado_ofl_proposal'
PINS = {
    DATA: (native.SIZE, native.STOCK),
    'plugin/addFont.dll': (81920, '66dcecbeb7980746a877670f64deb0201f0bf78cc97d70b190e077927d0be0e0'),
    'video.xp3': (946558437, '118918d333a1099530540e406d66c216445b60ef4561662584b66b64236c92df'),
}


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) in (native.PROFILE, native.TITLE_PROFILE)


def verify_plan(plan):
    rows = plan['files']
    paths = {row['name']: (row['size'], row['sha256']) for row in rows if row['path'] == row['name']}
    native.require(len(rows) == len(PINS) and paths == PINS, 'source_changed')


def choose(profile, locale, plan, rows):
    reserved = [row for row in rows if row['path'].casefold().startswith(native.PREFIX)]
    if not reserved:
        return {}, rows
    try:
        verify_plan(plan)
        # Initial authenticated declarations lack digests until sealing. Actual
        # bytes are verified under a locked handle before encoding the release.
        metadata = [row | {'sha256': native.FONTS.get(row['path'][len(native.PREFIX):], (0, ''))[1]}
                    if 'sha256' not in row else row for row in reserved]
        chosen, _ = native.selected_uploads(profile, locale, metadata)
    except PatchError as error:
        raise GameAssetError(error.code, 'Kunado OFL input must match the captured English source and exact Polish font pair') from None
    return chosen, [row for row in rows if row not in reserved]


def upload_paths(exports, actor, project, plan, rows):
    if not any(row['path'].casefold().startswith(native.PREFIX) for row in rows):
        return set()
    public, _, workspace, _ = exports._source(actor, project)
    choices, _ = choose(workspace.manifest['profile'], public['target_locale'], plan, rows)
    return {row['path'] for row in choices.values()}


def bind(original, exported, donors, checkpoint):
    prepared = native.prepare(original, exported, donors, checkpoint)
    virtual = native.PreparedView(exported, prepared)
    return prepared, native.hash_stream(virtual, prepared.output_size, checkpoint)


def prepare(profile, locale, plan, outputs, originals, extras, checkpoint):
    chosen, unrelated = choose(profile, locale, plan, extras)
    if not chosen:
        return outputs, extras, None
    if unrelated:
        raise GameAssetError('conflict', 'Qualify the Kunado font option separately from prepared movies or loose files')
    options = {}
    try:
        for name, row in chosen.items():
            # A physical uploader acknowledgement is required for each exact
            # licensed item before it can be included in the compiled patch.
            native.require((row['size'], row['sha256']) == native.FONTS[name], 'source_changed')
            path = row['source']
            with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as stream:
                checkpoint()
                options[name] = stream.read(row['size'] + 1)
        current, = (row for row in outputs if row['name'] == DATA)
        original, delivery = Path(originals[DATA]), current['path']
        with open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as baseline:
            with open_readonly(delivery.parent, delivery.name, prevent_changes=True, writable_parents=True) as edited:
                proposal, digest = bind(baseline, edited, options, checkpoint)
        final = current | {'size': proposal.output_size, 'sha256': digest, FIELD: proposal}
    except PatchError as error:
        raise GameAssetError(error.code, 'Kunado OFL release failed exact source or donor verification') from None
    return [final if row is current else row for row in outputs], [], options['OFL.txt']


def authorize(profile, locale, plan, outputs, extras, notice):
    claims = {item['name']: item[FIELD] for item in outputs if FIELD in item}
    if not claims:
        native.require(notice is None and not any(row['path'].casefold().startswith(native.PREFIX) for row in extras or ()))
        return None
    native.require(matches(profile) and locale == 'pl' and claims.keys() == {DATA} and not extras
                   and isinstance(claims[DATA], native.Proposal) and type(notice) is bytes
                   and native.stamp(notice) == native.FONTS['OFL.txt'])
    verify_plan(plan)
    native.donor_payloads(dict(zip(native.FONTS, claims[DATA].donors, strict=True)))
    native.require(claims[DATA].donors[-1] == notice)
    return claims[DATA]


def encode(original, exported, wire, proposal, checkpoint):
    return native.write_delta(original, native.PreparedView(exported, proposal), wire, proposal, checkpoint)
