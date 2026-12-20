# SPDX-License-Identifier: GPL-3.0-only
"""Limit continuation to reachable exact local control-flow blocks with one actor on every path."""
from collections import defaultdict, Counter
from hashlib import sha256
import json
from scriptneko.sdk import GameAssetError
from .mermaid_conditional_en import SCENE_DIGEST
from .mermaid_dominant_branch import MermaidDominantBranchEnglishPackage
from .mermaid_localized_branch import JapaneseBranch, SimplifiedBranch, TraditionalBranch
import re
from .mermaid_speakers import COMMAND,LABEL,TEXT_KEY,fields,clear_window_command
from .mermaid_conditional_en import scalar_fallthrough
AUTO=re.compile(r'hazy_system_(?:ifelse|endif)_[0-9]{1,6}\Z')
TOK=re.compile(r'(?<![\w-])hazy_system_(?:ifelse|endif)_[0-9]{1,6}(?![\w-])')
def resolve(scene,names,*,branch=scalar_fallthrough):
    lines=scene.splitlines()
    labels={x.split('.lbl.',1)[1]:i for i,x in enumerate(lines) if LABEL.fullmatch(x)}
    if len(labels)!=sum(bool(LABEL.fullmatch(x)) for x in lines):
        raise GameAssetError('lineage','Hazy labels are not locally unique')
    raw=Counter(tok for line in lines for tok in TOK.findall(line))
    targets={}
    for i,line in enumerate(lines):
        match=COMMAND.fullmatch(line)
        if not match: continue
        op,args=match.groups()
        if op=='sys.jump' and args in labels:
            targets[i]=args
        if branch(line,labels):
            targets[i]=args.split(',')[-1] if op=='dt.if' else fields(args)['label']
    counts=Counter(targets.values())
    safe={label for label,start in labels.items() if AUTO.fullmatch(label) and counts[label]+1==raw[label] and all(i<start for i,x in targets.items() if x==label)}
    incoming=defaultdict(set)
    state={None}
    result=defaultdict(set)
    for i,line in enumerate(lines):
        if LABEL.fullmatch(line):
            key=line.split('.lbl.',1)[1]
            state=state|incoming[key] if key in safe else {None}
            continue
        m=COMMAND.fullmatch(line)
        if not m:
            if line and not line.startswith(('$','&','//')):state={None}
            continue
        op,args=m.groups()
        if op=='adv.talker':
            f=fields(args) or {}
            key=f.get('txtid')
            label=names.get(key)
            state={key} if 'name' in f and label and label.strip() and label not in ('???','？？？') and len(label)<=128 and label.isprintable() else {None}
        elif op=='ui.openAdvText':
            key=TEXT_KEY.search(args)
            if key:result[key[1]].update(state or {None})
        elif i in targets:
            incoming[targets[i]].update(state)
            if op=='sys.jump':state=set()
        elif op=='adv.clearText' and clear_window_command(args):continue
        elif op=='adv.waitTap' and args=='':continue
        elif op not in ('adv.setVar','adv.clearVar','sys.wait') and not op.startswith(('cam.','chr.','snd.','spr.')):
            state={None}
    return result
def traced(scripts,names,*,branch=scalar_fallthrough):
    refs=defaultdict(set)
    for s in scripts:
        for k,r in resolve(s,names,branch=branch).items():refs[k].update(r)
    return {k:next(iter(v)) for k,v in refs.items() if len(v)==1 and None not in v}

DELTA_PINS={'en': 'baaacd08e66acfc3333d2ca1c2c15ead4350aaabe90d49196b09eeacaab27b4a',
 'ja': '067fc880bcbf7fc458d84cbd1727522293f34b41ba8b1301fb14f4ef99ad8232',
 'zh-Hans': '0378349e4f3c88c15143f0ebb245580bf3f94b0d8beab5d9c5b8ad467da41bd7',
 'zh-Hant': '1bbe59b6ee9e829c1f07fd259801138a23e7f2e9ae0bed4e988db49bf334c069'}


class LocalRoleLinks:
    def speaker_bindings(self,scripts,names,editable,scene):
        if scene.state.digest!=SCENE_DIGEST:
            raise GameAssetError('lineage','Unknown Hazy scene source')
        source=tuple(scripts)
        original=super().speaker_bindings(source,names,editable,scene)
        refs=traced(source,names)
        extra={key:names[refs[key]] for key in editable-original.keys() if key in refs}
        signature=sha256(json.dumps(extra,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()).hexdigest()
        if (len(extra)!=143 or signature!=DELTA_PINS[self.language]
            or any(names[refs[key]]!=original[key] for key in editable & refs.keys() & original.keys())):
            raise GameAssetError('lineage','Unexpected Hazy speaker transition')
        return original | extra


class EnglishLinks(LocalRoleLinks,MermaidDominantBranchEnglishPackage):
    language='en'
    codec_id='vn_unity_container:mermaid-hazy-local-paths-en'


class JapaneseLinks(LocalRoleLinks,JapaneseBranch):
    language='ja'
    codec_id='vn_unity_container:mermaid-hazy-local-paths-ja'


class SimplifiedLinks(LocalRoleLinks,SimplifiedBranch):
    language='zh-Hans'
    codec_id='vn_unity_container:mermaid-hazy-local-paths-zh-hans'


class TraditionalLinks(LocalRoleLinks,TraditionalBranch):
    language='zh-Hant'
    codec_id='vn_unity_container:mermaid-hazy-local-paths-zh-hant'


# Numeric comparisons use both local edges. No condition is evaluated.
_NUMERIC = re.compile(r'\$[A-Za-z0-9_]{1,96}(?:==|=)-?[0-9]{1,9}')
_NARRATOR_KEYS = frozenset(
    [f'a095_{i:04d}' for i in range(32,36)] + [f'a130_{i:04d}' for i in range(168,174)]
)


def numeric_branch(raw,labels):
    if scalar_fallthrough(raw,labels):
        return True
    match=COMMAND.fullmatch(raw)
    if not match or match[1]!='dt.if':
        return False
    *parts,label=match[2].split(',')
    return (len(parts) in (1,5) and re.fullmatch(r'hazy_system_ifelse_[0-9]{1,6}',label) and label in labels
            and all(_NUMERIC.fullmatch(t) for t in parts[::2]) and all(t=='&&' for t in parts[1::2]))


class NumericNarrator:
    def speaker_bindings(self,scripts,names,editable,scene):
        source=tuple(scripts)
        original=super().speaker_bindings(source,names,editable,scene)
        refs=traced(source,names,branch=numeric_branch)
        added=(editable-original.keys()) & refs.keys()
        if (added!=_NARRATOR_KEYS or any(refs[k]!='common_talker_000' for k in added)
                or any(names[refs[k]]!=original[k] for k in editable & refs.keys() & original.keys())):
            raise GameAssetError('lineage','Unexpected Hazy narrator projection')
        return original | {key:names[refs[key]] for key in added}


class EnglishNumeric(NumericNarrator,EnglishLinks):
    codec_id='vn_unity_container:mermaid-hazy-numeric-paths-en'


class JapaneseNumeric(NumericNarrator,JapaneseLinks):
    codec_id='vn_unity_container:mermaid-hazy-numeric-paths-ja'


class SimplifiedNumeric(NumericNarrator,SimplifiedLinks):
    codec_id='vn_unity_container:mermaid-hazy-numeric-paths-zh-hans'


class TraditionalNumeric(NumericNarrator,TraditionalLinks):
    codec_id='vn_unity_container:mermaid-hazy-numeric-paths-zh-hant'


# Exact-source control flow. Every branch contributes both outcomes. A speaker
# must be a singleton at every display site, including repeated uses of a key.
_ROUTE_LABEL = re.compile(r'(?:^|,)(?:label|cancelLabel|btn[12]_label|cancel_label)="?([^,"]+)')
_CALLBACKS = frozenset({
    'adv.interrupt', 'sys.call', 'adv.setTapWorld', 'adv.setTapChara',
    'adv.setTapButton', 'adv.setTapScreen', 'adv.setMapPoint', 'adv.startMap',
    'adv.startTap', 'adv.scrollText', 'adv.msgbox',
})
_NEUTRAL = frozenset({
    'adv.clearText', 'adv.clearTapItem', 'adv.waitTap', 'adv.setVar', 'adv.clearVar',
    'adv.setVarRnd', 'adv.setVarCamera', 'adv.textarea', 'adv.save', 'sys.wait',
    'adv.achievement', 'adv.input', 'UI.menu',
})


def _actor_flow(scene):
    """Trace source-authored labels only, without executing any script or condition."""
    from collections import deque
    rows = scene.splitlines()
    labels = {row.partition('.lbl.')[2]: i for i, row in enumerate(rows) if LABEL.fullmatch(row)}
    if len(labels) != sum(bool(LABEL.fullmatch(row)) for row in rows):
        raise GameAssetError('lineage', 'Duplicate Hazy branch label')
    branches, ops, roles, lines = defaultdict(set), {}, {}, {}
    entries, referenced, selection = {0}, set(), set()
    for i, row in enumerate(rows):
        match = COMMAND.fullmatch(row)
        if not match:
            if (row and not LABEL.fullmatch(row) and not re.fullmatch(r'[0-9]+\.', row)
                    and not row.startswith(('$', '&', '%', '//'))):
                entries.add(i)
            continue
        op, args = match.groups()
        ops[i] = op
        targets = set(_ROUTE_LABEL.findall(args))
        if op == 'sys.jump':
            targets.add(args)
        elif op == 'dt.if':
            targets.add(args.rsplit(',', 1)[-1])
        elif op == 'adv.talker':
            values = fields(args) or {}
            roles[i] = values.get('txtid') if values.get('name') else None
        elif op in ('ui.openAdvText', 'ui.addAdvText'):
            key = TEXT_KEY.search(args)
            if key:
                lines[i] = key[1]
        elif not (op in _NEUTRAL or op in _CALLBACKS or op.startswith(('cam.', 'chr.', 'snd.', 'spr.'))
                  or op in ('dt.jumpIf', 'sys.end', 'sys.jumpSub', 'adv.return', 'sys.loadScript',
                            'adv.setSelectItem', 'adv.startSelect', 'ui.resultLabel')):
            entries.add(i)
        for label in targets:
            if label not in labels:
                raise GameAssetError('lineage', 'Unknown Hazy branch label')
            target = labels[label]
            referenced.add(target)
            branches[i].add(target)
            if op in _CALLBACKS:
                # A deferred event may start without the registering actor.
                entries.add(target)
            if op == 'adv.setSelectItem':
                selection.add(target)
        if op in ('adv.startSelect', 'ui.resultLabel'):
            # Both registration and dispatch must agree on the same actor.
            branches[i].update(selection)
            if op == 'ui.resultLabel':
                selection.clear()
    if selection:
        raise GameAssetError('lineage', 'Unfinished Hazy selection')
    entries.update(i for label, i in labels.items()
                   if i not in referenced and not label.startswith('hazy_system_'))
    # A return can resume each reachable caller. Keep the union when the same
    # subroutine has multiple callers. Traverse nested calls via their resume point.
    for index, op in ops.items():
        if op != 'sys.jumpSub':
            continue
        stack, visited = list(branches[index]), set()
        while stack:
            pos = stack.pop()
            if pos >= len(rows) or pos in visited:
                continue
            visited.add(pos)
            kind = ops.get(pos)
            if kind == 'adv.return':
                branches[pos].add(index + 1)
                continue
            if kind not in ('sys.jump', 'sys.end'):
                stack.append(pos + 1)
            if kind != 'sys.jumpSub':
                stack.extend(branches[pos])
    incoming, work = defaultdict(set), deque()

    def merge(index, state):
        if index < len(rows) and state - incoming[index]:
            incoming[index].update(state)
            work.append(index)

    for index in entries:
        merge(index, {None})
    while work:
        index = work.popleft()
        op = ops.get(index)
        state = {roles[index]} if index in roles else incoming[index]
        for target in branches[index]:
            merge(target, state)
        if op in ('sys.call', 'sys.loadScript'):
            state = {None}
        if op not in ('sys.jump', 'sys.end', 'adv.return') and (
                op != 'sys.jumpSub' or 'cond' in rows[index]):
            merge(index + 1, state)
    result = defaultdict(set)
    for index, key in lines.items():
        result[key].update(incoming[index] or {None})
    return result


def shared_actor_routes(scripts):
    routes = defaultdict(set)
    for script in scripts:
        for key, candidates in _actor_flow(script).items():
            routes[key].update(candidates)
    return {key: next(iter(v)) for key, v in routes.items() if len(v) == 1 and None not in v}


_ROUTE_PINS = {
    'en': '73676f94a9e2a6a6607ee9e1e76c23d6c1c3b733807d0e3b3d6024042cb07440',
    'ja': 'd15625154785151a46545069ec12f7feb7adcefba807f51f9870e98a1c8d2a7b',
    'zh-Hans': 'f6e4d7131c81f0da0d1b818a20a71051fdb67d3d4b75aa4968e938a5576b6456',
    'zh-Hant': '505da4145101d462aa24bc4e6e5396b899e87468efdf4816077d8b7c3605b5cb',
}


class SharedActorRoutes:
    def speaker_bindings(self, scripts, names, editable, scene):
        if scene.state.digest != SCENE_DIGEST:
            raise GameAssetError('lineage', 'Unknown Hazy scene source')
        source = tuple(scripts)
        original = super().speaker_bindings(source, names, editable, scene)
        refs = shared_actor_routes(source)
        new = {key: refs[key] for key in editable - original.keys() if key in refs}
        labels = {key: names.get(actor) for key, actor in new.items()}

        def signature(table):
            raw = json.dumps(table, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
            return sha256(raw.encode('utf8')).hexdigest()

        if (len(new) != 113 or len(original) != 10237
                or signature(new) != '3734c6d0414969221843712279180440c8d7b7d41eab8f298d8c7d48132a777b'
                or signature(labels) != _ROUTE_PINS[self.language]
                or any(names[refs[key]] != original[key] for key in original
                       if key in refs and refs[key] in names)):
            raise GameAssetError('lineage', 'Unexpected Hazy speaker routes')
        return original | labels


class EnglishRoutes(SharedActorRoutes, EnglishNumeric):
    codec_id = 'vn_unity_container:mermaid-hazy-routes-en'


class JapaneseRoutes(SharedActorRoutes, JapaneseNumeric):
    codec_id = 'vn_unity_container:mermaid-hazy-routes-ja'


class SimplifiedRoutes(SharedActorRoutes, SimplifiedNumeric):
    codec_id = 'vn_unity_container:mermaid-hazy-routes-zh-hans'


class TraditionalRoutes(SharedActorRoutes, TraditionalNumeric):
    codec_id = 'vn_unity_container:mermaid-hazy-routes-zh-hant'
