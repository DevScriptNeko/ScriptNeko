# SPDX-License-Identifier: GPL-3.0-only
"""Optional exact STEINS;GATE paired-resolution prepared credits."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters import prepared_kb2j
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace
from scriptneko.adapters.prepared_kb2j_core import DONOR_LIMIT, MIB, OUTPUT_LIMIT, SCOPES, InvalidWindow, Scope, rebuild
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import steins_steam_full_mpk_delta as mpk
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream


PROFILE = ("profile_steins_gate_steam_credits:steam-412830-ar-prepared-720-or-1080","1.0.0")
FOLDER = "scriptneko-steins-gate-ar"
CLOCK = (30000,1001)


@dataclass(frozen=True)
class Slot:
    geometry: tuple[int,int]
    scope: Scope

    @property
    def path(self):
        return f"USRDIR/movie/{self.geometry[0]}x{self.geometry[1]}/{self.scope.filename}"

    @property
    def expected(self):
        return {"sha256":self.scope.stock_sha256,"size":self.scope.stock_size}


SLOTS = {
    f"{FOLDER}/720p.bk2": Slot((1280,720),SCOPES["970560"]),
    f"{FOLDER}/1080p.bk2": Slot((1920,1080),Scope(
        "53c84d1127d44349255d3546efb6aa96fab8169124e8ea929b6458e80ac588db",148412016,
        3498,1005,1088,CLOCK,18,"08fc13a5d7621e14570e893d9ab9c5959ae2afb694e9eaf921df017cb9043484",2900,
        "194ca016c63eb5d18c07cf2182aea3433838795579577c2e586a2e49240b7eef","ar.bk2")),
}


def matches(profile, *, identity=PROFILE):
    return (profile.get("profile_id"),profile.get("version"))==identity


def require(condition,detail,code="invalid"):
    if not condition:
        raise GameAssetError(code,detail)


def select(plan,extras,profile_lookup, *, identity=PROFILE,slots=SLOTS,folder=FOLDER):
    targeted = [item for item in extras if item["path"].partition("/")[0].casefold()==folder]
    reserved = {slot.path.casefold() for slot in slots.values()}
    conflicts = any(row["path"].casefold() in reserved for row in extras)
    if not targeted and not conflicts:
        return None
    profile=profile_lookup()
    if matches(profile,identity=identity):
        require(not conflicts,"The optional recipe only accepts prepared credit interval uploads","conflict")
    if not targeted:
        return None
    require(matches(profile,identity=identity),"Select the exact optional STEINS;GATE credit recipe","lineage")
    require(len(targeted)==1 and targeted[0]["path"] in slots,"Choose one prepared credit resolution")
    upload,=targeted
    require(52<upload["size"]<=DONOR_LIMIT,"Prepared STEINS;GATE credits exceed the upload budget","limit")
    for slot in slots.values():
        carriers=[source for source in plan["files"] if source["name"]==slot.path or source["path"].casefold()==slot.path.casefold()]
        declares=[row for row in profile["sources"] if row["name"]==slot.path]
        require(len(carriers)==len(declares)==1 and carriers[0]["name"]==carriers[0]["path"]==slot.path
                and all(carriers[0][key]==val for key,val in slot.expected.items())
                and declares[0]["archive"]["codec_id"]=="resource_loose_raster:single-file",
                "Capture both exact original movie resolutions in the optional recipe","lineage")
    return slots[upload["path"]],upload


def frames(tool, path, trace_path, slot, count, check):
    args=("-v","error","-nostdin","-xerror","-protocol_whitelist","file","-threads","2","-i",path,
          "-map","0:v:0","-an","-fps_mode","passthrough","-threads:v","2","-f","framehash","-hash","sha256","pipe:1")
    try:
        raw=trace(tool,args,trace_path,check,maximum=MIB)
    except GameAssetError as error:
        raise GameAssetError("invalid","STEINS;GATE credit decoder rejected a prepared stream") from error
    geometry=f"#dimensions 0: {slot.geometry[0]}x{slot.geometry[1]}".encode("ascii")
    clock=b"#tb 0: 1001/30000"
    table=raw.splitlines()
    segments=[tuple(cell.strip() for cell in line.split(b",")) for line in table if line and not line.startswith(b"#")]
    require(geometry in table and clock in table and len(segments)==count and all(
        len(row)==6 and row[0]==b"0" and all(cell.isdigit() for cell in row[1:5])
        and prepared_kb2j.HEX.fullmatch(row[5]) for row in segments),"Invalid frame table after decoding prepared credits")
    return (clock,geometry),segments


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,check, *, identity=PROFILE,slots=SLOTS,folder=FOLDER):
    selected=select(plan,extras,lambda:profile,identity=identity,slots=slots,folder=folder)
    if selected is None:
        yield outputs,extras
        return
    slot, upload = selected
    by_name={row["name"]:row for row in outputs}
    for item in slots.values():
        prior=by_name.get(item.path,{})
        require(all(prior.get(key)==value for key,value in item.expected.items()),
                "An edited movie overlaps the exact original credit source","conflict")
    stock=Path(originals[slot.path])
    with TemporaryDirectory(dir=scratch,prefix="sn-steins-credit-slot-") as temp, prepared_kb2j.decoder_lease(check) as decoder:
        room=Path(temp)
        donor=room/"prepared.bk2"
        result=room/"rebuilt.bk2"
        checked_copy(upload["source"],donor,{key:upload[key] for key in ("size","sha256")},DONOR_LIMIT,
                     check,code="upload_changed")
        with open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as original:
            require(hash_stream(original,slot.scope.stock_size,check)==slot.expected,"The original credit file changed","source_changed")
            try:
                with donor.open("rb") as replacement,result.open("xb") as target:
                    spans=rebuild(original,replacement,target,slot.scope,geometry=slot.geometry,check=check)
            except InvalidWindow as error:
                raise GameAssetError("invalid",str(error)) from error
            preceding=frames(decoder,stock,room/"baseline.txt",slot,slot.scope.count,check)
            replacement=frames(decoder,donor,room/"prepared.txt",slot,slot.scope.end-slot.scope.first,check)
            revised=frames(decoder,result,room/"revised.txt",slot,slot.scope.count,check)
            prepared_kb2j.compare_frames(preceding,replacement,revised,slot.scope.first,slot.scope.end)
        with result.open("rb") as payload:
            proof=hash_stream(payload,OUTPUT_LIMIT,check)
        patch={**by_name[slot.path],**proof,"path":result,"steins_credit_stock_spans":spans}
        yield [patch if row["name"]==slot.path else row for row in outputs],[row for row in extras if row is not upload]


@contextmanager
def after(previous,profile,plan,originals,scratch,check, *, identity=PROFILE,slots=SLOTS,folder=FOLDER):
    with previous as (outputs,extras):
        with prepare(profile,plan,outputs,originals,extras,scratch,check,identity=identity,slots=slots,folder=folder) as result:
            yield result


def write(profile,item,original,target,output,spans,check,progress, *, identity=PROFILE,slots=SLOTS):
    if not matches(profile,identity=identity):
        raise PatchError("invalid_outputs")
    for slot in slots.values():
        if item["name"]==item["path"]==slot.path:
            if item["original"]!=slot.expected or not spans:
                raise PatchError("source_changed")
            info=encode(original,target,output,item["original"]["size"],item["output"]["size"],spans,checkpoint=check)
            if info["original_sha256"]!=slot.expected["sha256"] or info["output_sha256"]!=item["output"]["sha256"] or info["literal_bytes"]:
                raise PatchError("invalid_outputs")
            return info
    if spans:
        raise PatchError("invalid_outputs")
    older={"profile_id":mpk.PROFILE[0],"version":mpk.PROFILE[1]}
    return mpk.write(original,target,output,older,item,check,progress)
