# SPDX-License-Identifier: GPL-3.0-only
"""Suppress concealed names in editor data. Keep authored-only branches out of global speaker fields."""
from dataclasses import replace
from scriptneko.sdk import FormatError,GameAssetError
from .additional_labels import layout,sha,AdditionalPackage,AdditionalText
from .measured_labels import MeasuredText,MeasuredPackage
from .chara_metadata import actors
from .additional_labels import CONFIG as EN_CONFIG
from .measured_labels import CONFIG as LOCAL_CONFIG

HIDDEN=(3, 25, 37, 53, 71, 72, 86, 87, 88, 89, 90, 91, 95, 96, 97, 106, 107, 108, 119)
PROTECTED=frozenset(['0420de06ee2824b82ccf847374688ade549daf1a1db2251d234597d0209a0937', '20e956576b7a76acca694f20c5da967af937439271b4f0ff6f28f99bab019a06', '2eafe016b4feb3ac4a87497e977c10716458de4a2e88f7ff1a756ff6e36fe6a8', '4c071d388ee4aad40518cc157a86a598141071e757937aeec9ff8f21df67f53e', '4e5c192c38ddcbc92205c9e5db7dbe0b090d84145619dc2d37004486cfce07dd', '5080255f07acbec797e8f3b75d9542bdfce93c2ab8dfa9613b2fb9424dd5a064', '56f4349ecf99333e7ec2bbf168c6e73a63310841a609a8ca6ea4288d55ac2b95', '5b5d5329acc1ae5d9e0faae711eb25af9c1de7847fc87d672b6f123d5071c706', '5c5282f2ae25cb246dd99bd88101941579f474b66d86d717e4e307ea17ee27fc', '65c804c9695bf926fad027592dcbe0ca5d37587a368901771f499044197e442a', '84e3cb7d1e48f72566ff8e3a5f088a21c40ccae62228167dc17bd4e2538a49bf', '9ddd5ebe2f55362334719f3cd8f7a7d947928bf8623a92da67b493404c3ece66', 'a168ed49be7b7f65d4fb36e3e9c9b6b4e522e0f09a51df815018a4e65860ee91', 'ab54335e248980c2487d2456e794bf2400b29dfd6aad013cfc3190aecc388eca', 'ccc4516a23a98c93097c9a2a9b56c442be130d877fe24403a87b781b68b59885', 'd3aa8648e3373216850a0d5cf3e7af909f6f39d9d9c0dae38672d7cd254de4a0', 'dda7cc8b42ce0f310792889162c8d35ccdad0e3cbccaa9313b56da21a743c1f0', 'deb4eacf9037f81cc70757f26e2ab060922977e51514766cd78292bddcccbfc8', 'f94f712e841bfa06c13c1c32e2c014e9e62503767f9abb99e18d501309a69f44'])
CONFLICTS={'88a1231f4f6f1b055845b9e3450226914c96b2cd9de775795049e1f7e0682151': ['004_001', '008_001'], '73291f27d4753e4b0c8822b25e11d5b6bc5ddf937b2bd4d6d94fc1424549f883': ['001_001', '001_002'], '7e0c2e78d374b8a97f0f58c77f95c190e325c932f248e9bae136319acb77e4b7': ['053_009']}
COMMON='73291f27d4753e4b0c8822b25e11d5b6bc5ddf937b2bd4d6d94fc1424549f883'
AUTHORSHIP=(("001_001",17,"authored-only"),("001_002",5,"authored-only"))


class SafeText:
    def parse(self,raw,config):
        doc=super().parse(raw,config)
        source,labels=doc.state
        sig=layout(source.raw)
        if any(sha(name.encode()) in PROTECTED or k in CONFLICTS.get(sig,()) for k,name in labels):
            raise FormatError("layout","Unexpected masked or context-specific role")
        # Existing SDK units have no field for uncertain reachability. Preserve it in codec state only.
        return replace(doc,state=(source,labels,AUTHORSHIP if sig==COMMON else ()))

    def render(self,document,replacements,config):
        original=self.parse(document.raw,config)
        if original!=document or original.state!=document.state:
            raise FormatError("snapshot","The actor metadata changed")
        inner=self.parent_format()
        result=inner.render(inner.parse(document.raw,self.parent_config),replacements,self.parent_config)
        if self.parse(result,config).state[1:]!=original.state[1:]:
            raise FormatError("layout","Actor metadata differs after the edit")
        return result

    @classmethod
    def validate_config(cls,config):
        if dict(config)!=cls.text_config:
            raise FormatError("config","Expected the masked-name profile")


class EnglishSafeText(SafeText,AdditionalText):
    parent_format=AdditionalText
    parent_config=EN_CONFIG
    format_id="vn_nosleep_msgpack:safe-english-text"
    text_config={"variant":"nosleep-v47-safe-english-v1"}


class LocalizedSafeText(SafeText,MeasuredText):
    parent_format=MeasuredText
    parent_config=LOCAL_CONFIG
    format_id="vn_nosleep_msgpack:safe-localized-text"
    text_config={"variant":"nosleep-v47-safe-localized-v1"}


class SafePackage:
    def __init__(self,check=lambda:None):
        super().__init__(check)
        self.format=self.text_type()

    def roster(self,metadata,code,signature):
        current=super().roster(metadata,code,signature)
        native=actors(metadata)
        hidden={native[k] for k in HIDDEN}
        if {sha(v.encode()) for v in hidden}!=PROTECTED:
            raise GameAssetError("layout","Concealed role records differ")
        return {scene:{k:name for k,name in m.items() if name not in hidden} for scene,m in current.items()}

    def snapshot(self,sources,config,context):
        index,data,projection=super().snapshot(sources,config,context)
        if [m.name for m in index.members if layout(data[m.state.source])==COMMON]!=["PsyncA_Common"]:
            raise GameAssetError("layout","Unexpected common dialogue table")
        return index,data,projection


class EnglishSafePackage(SafePackage,AdditionalPackage):
    codec_id="vn_nosleep_msgpack:safe-english-package"
    text_type=EnglishSafeText
    text_config=EnglishSafeText.text_config


class LocalizedSafePackage(SafePackage,MeasuredPackage):
    codec_id="vn_nosleep_msgpack:safe-localized-package"
    text_type=LocalizedSafeText
    text_config=LocalizedSafeText.text_config
