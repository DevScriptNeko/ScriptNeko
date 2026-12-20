# SPDX-License-Identifier: GPL-3.0-only
"""Read exact source dictionary roles as inert data from the admitted edition."""

import ast
from collections import Counter, defaultdict

from .arcade_continuation import field
from .compiled_ui import symbol
from .amrilato_dictionary_wire import graph_for


def original_keys(raw):
    graph = graph_for(raw)
    node, = (i for i in range(len(graph.nodes)) if symbol(graph,i)==('renpy.ast','Python'))
    code = graph.nodes[field(graph,node,'code')]
    assert symbol(graph,field(graph,node,'code'))==('renpy.ast','PyCode')
    state = graph.nodes[code.state]
    source = graph.nodes[state.children[1]]
    assert source.kind=='unicode' and len(source.value)==134626
    parsed = ast.parse(source.value)
    dictionary, = (entry for entry in parsed.body if isinstance(entry,ast.ClassDef))
    constructor, = (entry for entry in dictionary.body if isinstance(entry,ast.FunctionDef))
    assert dictionary.name=='JuliamoWord' and constructor.name=='__init__'
    roles = ('name','ename','ruby','kw','exp')
    assert [item.arg for item in constructor.args.args]==['self',*roles]
    fixed = [entry for entry in parsed.body if isinstance(entry,ast.Assign)]
    assignments = Counter(entry.targets[0].id for entry in fixed)
    assert len(fixed)==1519 and Counter(assignments.values())=={1:1497,2:11}
    keys = defaultdict(set)
    total = Counter()
    guarded = Counter()
    for element in fixed:
        call = element.value
        assert isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id==dictionary.name
        assert (len(call.args),tuple(item.arg for item in call.keywords)) in {(4,()),(3,('exp',))}
        if len(call.args)==4:
            assert isinstance(call.args[3],ast.Constant) and type(call.args[3].value) is str and call.args[3].value
            guarded['kw']+=1
        else:
            expression = call.keywords[0].value
            assert isinstance(expression,ast.Constant)
            assert expression.value is True or type(expression.value) is str and expression.value
            guarded['exp_boolean_true' if expression.value is True else 'exp_expression_string']+=1
        for role,value in zip(roles,call.args):
            if isinstance(value,ast.Constant):
                continue
            assert (isinstance(value,ast.Call) and isinstance(value.func,ast.Name) and value.func.id=='_'
                    and len(value.args)==1 and isinstance(value.args[0],ast.Constant)
                    and type(value.args[0].value) is str and not value.keywords)
            keys[value.args[0].value].add(role)
            total[role]+=1
    assert len(keys)==2937 and sum(total.values())==2979
    assert all(len(value)==1 for value in keys.values())
    return {key:next(iter(roles)) for key,roles in keys.items()},total,assignments,guarded


