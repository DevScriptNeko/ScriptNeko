# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
import pytest
from scriptneko.sdk import FormatError
from plugins.vn_gamemaker_red_strings import native_testing_captions as module


def fixture(monkeypatch):
    raw=b'[one]\r\ncaption="Owned one"\r\nroute="A"\r\n[two]\r\ncaption="Owned two"\r\ncaption="Owned three"\r\n'
    text=raw.decode();matches=tuple(module.CAPTIONS.finditer(text));gaps=[];at=0
    for match in matches:gaps.append(text[at:match.start(1)]);at=match.end(1)
    gaps.append(text[at:]);monkeypatch.setattr(module,'TEMPLATE_SHA256',sha256(b'\0'.join(g.encode() for g in gaps)).hexdigest())
    return raw,module.NativeTestingCaptions(),{'variant':module.VARIANT}


def test_exact_ini_caption_fields_preserve_all_other_bytes_and_native_fresh(monkeypatch):
    raw,codec,cfg=fixture(monkeypatch);doc=codec.parse(raw,cfg);assert codec.render(doc,{},cfg)==raw
    targets={u.key:u.source+' longer 日本語' for u in doc.units};result=codec.render(doc,targets,cfg);fresh=codec.parse(result,cfg)
    assert fresh.state.gaps==doc.state.gaps and [u.source for u in fresh.units]==list(targets.values())
    for value in ('bad"quote','%NEW%','bad#layout','bad\r\nline','bad\0nul'):
        with pytest.raises(FormatError):codec.render(doc,{doc.units[0].key:value},cfg)


def test_ini_control_or_snapshot_edits_refuse(monkeypatch):
    raw,codec,cfg=fixture(monkeypatch);doc=codec.parse(raw,cfg)
    with pytest.raises(FormatError):codec.parse(raw.replace(b'route="A"',b'route="B"'),cfg)
    with pytest.raises(FormatError):codec.parse(raw.replace(b'\r\n',b'\n'),cfg)
    with pytest.raises(FormatError):codec.render(replace(doc,units=()),{},cfg)
    with pytest.raises(FormatError):codec.render(doc,{'caption-99999':'Unknown'},cfg)
