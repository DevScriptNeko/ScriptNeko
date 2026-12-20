# SPDX-License-Identifier: GPL-3.0-only
"""Read exact practice source definitions as inert AST data."""

import ast
from hashlib import sha256

from .amrilato_dictionary_source import original_keys
from .amrilato_dictionary_wire import graph_for
from .compiled import _controls

EXPECTED_DISPLAY = "cca93c296b3b6339ff63f564ac3adf4af6f7340099dede0008d1e40f8dc1771d"


def ancestors(root):
    return {child: node for node in ast.walk(root) for child in ast.iter_child_nodes(node)}


def guard_is_chinese(node):
    return (isinstance(node, ast.Compare) and ast.unparse(node.left) == '_preferences.language'
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotIn)
            and isinstance(node.comparators[0], ast.List)
            and {ast.literal_eval(item) for item in node.comparators[0].elts} == {'sc', 'tc'})


def text(node):
    if isinstance(node,ast.Call):
        assert isinstance(node.func,ast.Name) and node.func.id=='_' and len(node.args)==1 and not node.keywords
        return text(node.args[0])
    assert isinstance(node,ast.Constant) and type(node.value) is str
    return node.value


def name_rows(raw):
    data = graph_for(raw)
    code, = [row.value for row in data.nodes if row.kind=='unicode' and len(row.value)==134626]
    tree = ast.parse(code)
    roles,_,_,_ = original_keys(raw)
    exposed = {old for old,role in roles.items() if role=='name'}
    pairs = []
    for statement in tree.body:
        if not isinstance(statement,ast.Assign):
            continue
        call = statement.value
        assert isinstance(call,ast.Call) and call.func.id=='JuliamoWord'
        name = text(call.args[0])
        if name not in exposed:
            continue
        assert isinstance(call.args[0],ast.Call)
        pairs.append((name,text(call.args[2])))
    assert len(exposed)==36 and {name for name,_ in pairs}==exposed
    return pairs


def symbol(node, name):
    return isinstance(node,ast.Attribute) and node.attr==name and isinstance(node.value,ast.Name) and node.value.id=='q'


def component(node):
    if isinstance(node,ast.Constant) and type(node.value) is str:
        return 'literal',node.value
    if symbol(node,'name'):
        return 'plain-name',''
    assert isinstance(node,ast.Call) and len(node.args)==1 and not node.keywords
    argument, = node.args
    if isinstance(node.func,ast.Name):
        assert node.func.id=='__' and symbol(argument,'ruby')
        return 'ruby',''
    assert isinstance(node.func,ast.Attribute) and node.func.attr=='translate' and symbol(node.func.value,'name')
    assert isinstance(argument,ast.Name) and argument.id=='convert_table'
    return 'converted-name',''


def concatenate(node):
    if isinstance(node,ast.BinOp):
        assert isinstance(node.op,ast.Add)
        return (*concatenate(node.left),*concatenate(node.right))
    return (component(node),)


def routes(raw):
    assert sha256(raw).hexdigest()==EXPECTED_DISPLAY
    graph = graph_for(raw)
    native, = [node.value for node in graph.nodes if node.kind=='unicode' and 'q.ruby' in node.value]
    tree = ast.parse(native)
    parents = ancestors(tree)
    rules = []
    ignored = 0
    for returned in (node for node in ast.walk(tree) if isinstance(node,ast.Return) and node.value):
        if not any(symbol(node,'name') for node in ast.walk(returned)):
            continue
        child = returned
        while not isinstance(parent:=parents[child],ast.FunctionDef):
            if isinstance(parent,ast.If) and guard_is_chinese(parent.test):
                assert child in parent.orelse
                ignored += 1
                break
            child = parent
        else:
            assert parent.name=='esp_test'
            rule = concatenate(returned.value)
            assert sum(role.endswith('-name') for role,_ in rule)==1
            rules.append(rule)
    conversion, = [node.value for node in ast.walk(tree) if isinstance(node,ast.Assign)
                   and any(isinstance(item,ast.Name) and item.id=='convert_table' for item in node.targets)]
    assert isinstance(conversion,ast.Call) and ast.unparse(conversion.func)=='dict' and not conversion.keywords
    zipped, = conversion.args
    assert isinstance(zipped,ast.Call) and ast.unparse(zipped.func)=='zip' and not zipped.keywords
    generator, replacement = zipped.args
    assert isinstance(generator,ast.GeneratorExp) and ast.unparse(generator.elt)=='ord(unicode(c))'
    scan, = generator.generators
    assert ast.unparse(scan.target)=='c' and not scan.ifs and not scan.is_async
    stock, new = text(scan.iter),text(replacement)
    assert len(stock)==len(new)==len(set(stock))==58 and len(rules)==6 and ignored==1
    return tuple(rules), str.maketrans(stock,new)


def render(rules, conversion, rows, aliases, ruby_edits):
    table = {}
    final_keys = set()
    for name,ruby in rows:
        alias = aliases.get(name,name)
        translated_ruby = ruby_edits.get(ruby,ruby)
        for rule in rules:
            a = {'plain-name':name,'converted-name':name.translate(conversion),'ruby':translated_ruby}
            b = {'plain-name':alias,'converted-name':alias.translate(conversion),'ruby':translated_ruby}
            old = ''.join(value if role=='literal' else a[role] for role,value in rule)
            new = ''.join(value if role=='literal' else b[role] for role,value in rule)
            assert old not in table or table[old]==new
            final_keys.add(old)
            if old!=new:
                assert _controls(old) is not None and _controls(new)==_controls(old)
                table[old] = new
    assert not set(table.values()) & final_keys, 'A replacement could translate twice'
    assert not (set(table)&set(ruby_edits)), 'A formatted key conflicts with its ruby component'
    return table
