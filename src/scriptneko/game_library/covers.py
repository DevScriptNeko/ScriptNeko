"""Optional local launcher artwork. No HTTP, account databases or game assets.

Artwork is a preview hint, never evidence of a game edition. Missing, changing
or unrecognized caches leave the installation usable with its title fallback.
"""
import base64
import binascii
from hashlib import md5, sha256
import re

from .metadata import MAX_METADATA_BYTES, READ_ERRORS, parse_json, read_metadata
from .models import CoverSource
from .paths import directory_entries, file_identity, open_readonly, validated_local_root

MAX_COVER_BYTES = 8 * 1024 * 1024
MAX_COVER_SOURCES = 16
_EXTENSIONS = ('jpg', 'jpeg', 'png', 'webp')


def _existing(root, relatives):
    result = []
    for relative in relatives:
        try:
            with open_readonly(root, relative) as stream:
                size = file_identity(stream)['size']
            if 0 < size <= MAX_COVER_BYTES:
                result.append(CoverSource(root, relative))
        except READ_ERRORS:
            continue
        if len(result) >= MAX_COVER_SOURCES:
            break
    return tuple(result)


def steam_covers(client_roots, appid):
    """Support current product/hash folders and older flat library caches."""
    if not re.fullmatch(r'[0-9]{1,20}', appid):
        return ()
    names = tuple(f'{stem}.{ext}' for stem in
                  ('library_600x900', 'library_600x900_2x', 'library_header', 'header')
                  for ext in _EXTENSIONS)
    result = []
    for client in client_roots:
        cache = client / 'appcache/librarycache'
        folders = [appid]
        try:
            folders.extend(f'{appid}/{name}' for name, directory in
                           sorted(directory_entries(cache / appid, max_entries=128))
                           if directory and re.fullmatch(r'[a-fA-F0-9]{40}', name))
        except READ_ERRORS:
            pass
        # Prefer portraits even when a header is stored in another hash folder.
        relatives = [f'{folder}/{name}' for name in names for folder in folders[:17]]
        relatives.extend(f'{appid}_{name}' for name in names)
        result.extend(_existing(cache, relatives))
        if len(result) >= MAX_COVER_SOURCES:
            break
    return tuple(result[:MAX_COVER_SOURCES])


def gog_covers(sources, product_id):
    if not re.fullmatch(r'[0-9]{1,20}', product_id):
        return ()
    value = sources.environ.get('ProgramData') or sources.environ.get('PROGRAMDATA')
    if not value:
        return ()
    try:
        cache = validated_local_root(value) / 'GOG.com/Galaxy/webcache'
        buckets = sorted(directory_entries(cache, max_entries=128))
    except READ_ERRORS:
        return ()
    result = []
    for bucket, directory in buckets:
        # Only product artwork folders; never the common browser/account cache.
        if not directory or not re.fullmatch(r'[0-9]{1,20}', bucket):
            continue
        folder = f'{bucket}/gog/{product_id}'
        try:
            entries = directory_entries(cache / folder, max_entries=128)
        except READ_ERRORS:
            continue
        for kind in ('vertical_cover', 'square_icon_v2'):
            names = sorted(name for name, directory in entries if not directory
                           and re.fullmatch(r'[a-fA-F0-9]{64}_glx_' + kind + r'\.(?:webp|jpe?g|png)', name))
            result.extend(_existing(cache, (f'{folder}/{name}' for name in names)))
        if len(result) >= MAX_COVER_SOURCES:
            break
    return tuple(result[:MAX_COVER_SOURCES])


def epic_covers(base, catalog_ids):
    """Associate cached files by the launcher's image MD5, without fetching URLs.

    MD5 is only a catalog lookup here. A SHA-256 pins the exact matched bytes for
    later safe decoding. Scanning is bounded once per discovery, not per game.
    """
    identities = {pair for pair in catalog_ids if all(isinstance(value, str) and
                  re.fullmatch(r'[A-Za-z0-9_.-]{1,255}', value) for value in pair)}
    if not identities:
        return {}
    try:
        raw, _ = read_metadata(base, 'Epic/EpicGamesLauncher/Data/Catalog/catcache.bin',
                               'epic_art_catalog', limit=MAX_METADATA_BYTES)
        decoded = base64.b64decode(raw, validate=True)
        entries = parse_json(decoded)
    except (*READ_ERRORS, binascii.Error):
        return {}
    if not isinstance(entries, list) or len(entries) > 10000:
        return {}
    wanted = {}
    priority = ('DieselGameBoxTall', 'DieselGameBox', 'Thumbnail')
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        pair = (entry.get('namespace'), entry.get('id'))
        if any(not isinstance(value, str) for value in pair) or pair not in identities:
            continue
        images = entry.get('keyImages', [])
        if not isinstance(images, list) or len(images) > 64:
            continue
        hashes = []
        for kind in priority:
            for item in images:
                if not isinstance(item, dict) or item.get('type') != kind:
                    continue
                digest = item.get('md5')
                if isinstance(digest, str) and re.fullmatch(r'[a-fA-F0-9]{32}', digest):
                    hashes.append(digest.lower())
        wanted[pair] = tuple(dict.fromkeys(hashes))[:MAX_COVER_SOURCES]
    digests = {digest for hashes in wanted.values() for digest in hashes}
    if not digests:
        return {}
    cache = base / 'Epic/EpicGamesLauncher/Data/ContentCache'
    try:
        files = sorted(directory_entries(cache, max_entries=512))
    except READ_ERRORS:
        return {}
    found, total = {}, 0
    for name, directory in files:
        if directory or not re.fullmatch(r'[a-fA-F0-9-]{32,36}\.(?:jpe?g|png|webp)', name, re.I):
            continue
        try:
            with open_readonly(cache, name) as stream:
                before = file_identity(stream)
                size = before['size']
                if not 0 < size <= MAX_COVER_BYTES:
                    continue
                if total + size > 32 * 1024 * 1024:
                    break
                total += size
                raw = stream.read(size + 1)
                if len(raw) != size or file_identity(stream) != before:
                    continue
            digest = md5(raw, usedforsecurity=False).hexdigest()
            if digest in digests:
                found.setdefault(digest, CoverSource(cache, name, sha256(raw).hexdigest()))
                if digests <= found.keys():
                    break
        except READ_ERRORS:
            continue
    return {pair: tuple(found[digest] for digest in hashes if digest in found)
            for pair, hashes in wanted.items()}
