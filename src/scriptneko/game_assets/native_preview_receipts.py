# SPDX-License-Identifier: GPL-3.0-only
"""Private host receipt implementation for atomic native image-document acceptance."""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from re import fullmatch

from scriptneko.sdk import GameAssetError, decode_png_rgba


MAX_PNG = 32 * 1024**2
MAX_REQUESTS = 128 * 1024**2


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code,message)


def digest(raw):
    return sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def cfg_digest(config):
    from scriptneko.game_assets.contracts import configuration
    return digest(canonical(configuration(config)))


def visible_png(png):
    require(type(png) is bytes and 0<len(png)<=MAX_PNG,'image_preview_bounds','Expected a bounded PNG image')
    return decode_png_rgba(png)


def pixel_digest(png):
    width,height,rgba = visible_png(png)
    return width,height,digest(rgba)


@dataclass(frozen=True)
class Source:
    project_id: str
    import_id: str
    asset_id: str
    source_locale: str
    target_locale: str
    native_sha256: str
    codec_id: str
    codec_version: str
    config_sha256: str
    implementation_sha256: str


@dataclass(frozen=True)
class Requested:
    frame_id: str
    source_version_id: str
    localized_before: str | None
    png_sha256: str


@dataclass(frozen=True)
class PreviewFacts:
    frame_id: str
    width: int
    height: int
    original_pixels_sha256: str
    preview_pixels_sha256: str


@dataclass(frozen=True)
class Pending:
    source: Source
    actor_id: int
    snapshot_sha256: str
    requested: tuple[Requested, ...]
    frames: tuple[PreviewFacts, ...]
    native_candidate_sha256: str

    @property
    def confirmation(self):
        return digest(canonical(asdict(self)))


@dataclass(frozen=True)
class Accepted:
    pending: Pending
    version_ids: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class FrozenExport:
    receipt: Accepted
    observed_source: Source
    approved_version_ids: tuple[tuple[str, str], ...]
    frozen_requests: tuple[tuple[str, bytes], ...]


def valid_hash(value):
    return type(value) is str and fullmatch(r'[a-f0-9]{64}',value) is not None


def request_bytes(items):
    require(type(items) is tuple and 1<=len(items)<=256,'image_preview_bounds','Expected a bounded frame set')
    unique = {}
    total = 0
    for key,png in items:
        require(type(key) is str and key and len(key)<=128 and key not in unique,
                'image_preview_frame','Invalid or repeated image frame identity')
        require(type(png) is bytes and 0<len(png)<=MAX_PNG,'image_preview_bounds','Requested PNG exceeds native preview budget')
        total += len(png)
        require(total<=MAX_REQUESTS,'image_preview_bounds','Native document requests exceed the aggregate byte budget')
        unique[key] = png
    return unique


def prepare(source,actor_id,snapshot_hash,document,requests,history,encode,decode):
    """Called only after the host resolves authenticated project/frame lineage."""
    pngs = request_bytes(requests)
    known = {frame.frame_id:frame for frame in document.frames}
    require(type(actor_id) is int and actor_id>0 and valid_hash(snapshot_hash)
            and source.native_sha256==digest(document.raw) and source.codec_id==document.codec_id
            and valid_hash(source.implementation_sha256),
            'image_preview_scope','Native preview source binding changed')
    require(set(pngs)==set(history) and set(pngs)<=set(known),'image_preview_frame','Requested tile set differs from source mappings')
    for key,png in pngs.items():
        require(pixel_digest(png)[:2]==(known[key].width,known[key].height),
                'image_preview_frame','Requested tiles must retain native frame dimensions')
    native = encode(document,pngs)
    verified = decode(native)
    require([(f.frame_id,f.width,f.height) for f in document.frames]==
            [(f.frame_id,f.width,f.height) for f in verified.frames],
            'image_preview_frame','Native preview changed frame identities')
    facts, previews = [], {}
    for before,after in zip(document.frames,verified.frames,strict=True):
        key = before.frame_id
        old = pixel_digest(before.png)[2]
        new = pixel_digest(after.png)[2]
        require(key in pngs or old==new,'image_preview_retained','Encoder changed pixels in an unselected tile')
        facts.append(PreviewFacts(key,before.width,before.height,old,new))
        if key in pngs:
            previews[key] = after.png
    witness = tuple(Requested(key,*history[key],digest(png)) for key,png in sorted(pngs.items()))
    pending = Pending(source,actor_id,snapshot_hash,witness,tuple(facts),digest(native))
    return pending,previews


def accept(pending, *, actor_id, current_source, current_snapshot_sha256, confirmation, confirm, saved_versions):
    """Called under the writer after the normal upload service allocates draft versions."""
    require(type(pending) is Pending and confirm is True and confirmation==pending.confirmation,
            'image_preview_confirmation','Confirm the exact displayed game-compatible tiles')
    require(actor_id==pending.actor_id and current_source==pending.source
            and current_snapshot_sha256==pending.snapshot_sha256,
            'image_preview_scope','Native preview permission or export lineage changed')
    ids = tuple(sorted(saved_versions.items()))
    require({key for key,_ in ids}=={request.frame_id for request in pending.requested}
            and len({key for _,key in ids})==len(ids)
            and all(type(version) is str and fullmatch(r'[a-f0-9]{32}',version) for _,version in ids),
            'image_preview_versions','Approval must bind exactly one new localized version per selected tile')
    return Accepted(pending,ids)


def request_facts(receipt, requested):
    require(type(receipt) is Accepted,'image_preview_scope','Expected a durable accepted native preview receipt')
    expected = {entry.frame_id:entry.png_sha256 for entry in receipt.pending.requested}
    require({frame:digest(png) for frame,png in requested.items()}==expected,
            'image_preview_request','Native preview source PNGs changed')
    records = []
    for frame,png in sorted(requested.items()):
        key = digest(canonical([receipt.pending.source.asset_id,receipt.pending.confirmation,frame]))
        records.append({'frame':frame,'key':key,'sha256':expected[frame],'size':len(png)})
    return records


def seal_snapshot(receipt, requests, *, approved_versions, save):
    """Spool server-owned requests with deterministic names inside this export job."""
    requested = request_bytes(requests)
    require(type(receipt) is Accepted and approved_versions==receipt.version_ids,
            'image_preview_versions','The native preview group is no longer the approved selection')
    records = request_facts(receipt,requested)
    for fact in records:
        save(fact['key'],requested[fact['frame']])
    return {'schema':1,'receipt':receipt.pending.confirmation,'requests':records}


def restore_snapshot(snapshot,receipt,*,observed_source,approved_versions,read):
    """Restore only this accepted document's blobs from the job-owned spool."""
    require(type(receipt) is Accepted and receipt.pending.source==observed_source,
            'image_preview_scope','Native preview belongs to different project or encoder state')
    require(approved_versions==receipt.version_ids,'image_preview_versions','Approved localized version set changed')
    require(type(snapshot) is dict and set(snapshot)=={'schema','receipt','requests'}
            and type(snapshot['schema']) is int and snapshot['schema']==1
            and snapshot['receipt']==receipt.pending.confirmation and type(snapshot['requests']) is list
            and len(snapshot['requests'])==len(receipt.pending.requested),
            'image_preview_snapshot','Native conversion snapshot has invalid receipt metadata')
    total = 0
    requests = []
    for fact,witness in zip(snapshot['requests'],receipt.pending.requested,strict=True):
        key = digest(canonical([receipt.pending.source.asset_id,receipt.pending.confirmation,witness.frame_id]))
        require(type(fact) is dict and set(fact)=={'frame','key','sha256','size'}
                and (fact['frame'],fact['key'],fact['sha256'])==(witness.frame_id,key,witness.png_sha256)
                and type(fact['size']) is int and 0<fact['size']<=MAX_PNG,
                'image_preview_snapshot','Native conversion request has invalid snapshot metadata')
        total += fact['size']
        require(total<=MAX_REQUESTS,'image_preview_bounds','Frozen native image requests exceed the aggregate budget')
        png = read(key,fact['size'])
        require(type(png) is bytes and len(png)==fact['size'] and digest(png)==witness.png_sha256,
                'image_preview_snapshot','Frozen native image request was modified')
        requests.append((witness.frame_id,png))
    return FrozenExport(receipt,observed_source,approved_versions,tuple(requests))


def verify_capture(export, *, asset, context, current_config):
    """Reconcile capture state with the inspected workspace, without invoking the codec."""
    require(type(export) is FrozenExport and type(export.receipt) is Accepted,
            'image_preview_scope','Expected a sealed host-owned image conversion')
    before = export.receipt.pending.source
    expected = export.observed_source
    require(expected==before and (asset['asset_id'],asset['native_sha256'],asset['codec']['codec_id'],
                                  asset['codec']['version'],cfg_digest(current_config)) ==
            (before.asset_id,before.native_sha256,before.codec_id,before.codec_version,before.config_sha256)
            and (context.source_locale,context.target_locale)==(before.source_locale,before.target_locale),
            'image_preview_scope','Image conversion belongs to a different source, context or encoder')
    require(export.approved_version_ids==export.receipt.version_ids,
            'image_preview_versions','Approved localized version set changed after native preview')


def replay(export, *, asset, context, config, document, previews, encode, decode):
    verify_capture(export,asset=asset,context=context,current_config=config)
    pending = export.receipt.pending
    requests = request_bytes(export.frozen_requests)
    require({key:digest(value) for key,value in requests.items()}==
            {request.frame_id:request.png_sha256 for request in pending.requested},
            'image_preview_request','Native preview source PNGs changed')
    require(previews.keys()==requests.keys(),'image_preview_frame','The exported tile set differs from the accepted native preview')
    native = encode(document,requests)
    require(digest(native)==pending.native_candidate_sha256,'image_preview_encoder','Encoder changed the accepted native image bytes')
    verified = decode(native)
    require(len(verified.frames)==len(document.frames)==len(pending.frames),
            'image_preview_frame','Native image frame count changed after preview')
    for old,new,fact in zip(document.frames,verified.frames,pending.frames,strict=True):
        require((old.frame_id,old.width,old.height)==(new.frame_id,new.width,new.height)==(fact.frame_id,fact.width,fact.height),
                'image_preview_frame','Native frame identity changed after preview')
        require(pixel_digest(old.png)[2]==fact.original_pixels_sha256,
                'image_preview_scope','Original tile pixels changed after preview')
        wanted = previews.get(fact.frame_id,old.png)
        require(pixel_digest(wanted)[2]==pixel_digest(new.png)[2]==fact.preview_pixels_sha256,
                'image_preview_pixels','Exported PNG differs from the accepted or retained native tiles')
    return native
