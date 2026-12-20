# SPDX-License-Identifier: GPL-3.0-only
"""Read-only XP3 eligibility diagnostics for profile authors. No extraction."""
import argparse
from collections import Counter
import json
from pathlib import Path
import stat
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError

TEXT = {'.ks', '.txt', '.csv', '.json', '.xml', '.tsv'}
ART = {'.png', '.jpg', '.jpeg', '.bmp', '.tlg', '.tlg5', '.tlg6', '.webp', '.gif', '.psd'}
WARNING = '$$$ this is a protected archive. $$$'


def kind(record):
    if record.name.casefold().startswith(WARNING):
        return 'notice'
    suffix = Path(record.name).suffix.casefold()
    return 'text' if suffix in TEXT else 'art' if suffix in ART else 'other'


def diagnose(source, *, signed, verify_clear=False):
    """Report only counts. Metadata classification never authorizes member reads."""
    codec = XP3ArchiveCodec()
    result = {'signed_sidecar': signed, 'payloads_checked': 0}
    try:
        index = codec._parse(source, metadata_only=True, variant=CHAIN_VARIANT)
    except GameAssetError as exc:
        return dict(result, state='index_rejected', reason=exc.code)
    free = Counter(kind(row) for row in index.records if row.flags == 0)
    flags = Counter('protected' if row.flags & 0x80000000 else 'unknown'
                    for row in index.records if row.flags)
    result.update(members=len(index.records), unmarked=dict(free), flagged=dict(flags),
                  index_sha256=index.signature.hex())
    if signed or flags or free['notice'] or index.unknown or index.unsafe_names:
        return dict(result, state='metadata_only')
    if not verify_clear:
        return dict(result, state='unverified')
    # Use the normal strict parser. Never reuse the inventory snapshot to access data.
    config = {'variant': CHAIN_VARIANT}
    try:
        strict = codec.inspect(source, config)
        if strict.state.signature != index.signature or strict.state.unknown:
            return dict(result, state='index_changed')
        checked = Counter()
        for row in strict.state.records:
            category = kind(row)
            if category not in ('text', 'art'):
                continue
            try:
                # The SDK streams bounded raw/zlib segments and checks native Adler-32.
                codec._batch_payload_digest(source, row)
            except GameAssetError as exc:
                checked['rejected_' + exc.code] += 1
            else:
                checked[category + '_checksum_ok'] += 1
        codec._checked(source, strict, config)
    except GameAssetError as exc:
        return dict(result, state='strict_rejected', reason=exc.code)
    return dict(result, state='checksum_only', payloads_checked=sum(checked.values()), checks=dict(checked))


def check_path(path, *, verify_clear=False):
    path = Path(path)
    info = path.lstat()
    if (path.suffix.lower() != '.xp3' or not stat.S_ISREG(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or path.resolve() != path.absolute()):
        raise ValueError('Expected an ordinary local XP3 file')
    sidecars = {path.name.casefold() + '.sig', path.stem.casefold() + '.sig'}
    signed = any(p.name.casefold() in sidecars for p in path.parent.iterdir())
    with path.open('rb') as source:
        return diagnose(source, signed=signed, verify_clear=verify_clear)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archives', type=Path, nargs='+')
    cli.add_argument('--verify-clear', action='store_true',
                     help='Check standard text and art member checksums only for eligible unsigned archives')
    args = cli.parse_args()
    print(json.dumps([check_path(p, verify_clear=args.verify_clear) for p in args.archives], indent=2))
