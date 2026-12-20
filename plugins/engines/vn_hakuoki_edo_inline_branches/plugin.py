# SPDX-License-Identifier: GPL-3.0-only
from .bindings import BINDINGS
from .text import EdoInlineBranchText

def setup(context):
    context.register_format(EdoInlineBranchText(BINDINGS))
    from .punctuation_roles import EdoPunctuationRoles
    context.register_format(EdoPunctuationRoles(BINDINGS))
    from .reactions import EdoReactions
    context.register_format(EdoReactions(BINDINGS))
    from .branch_roles import EdoBranchRoles
    context.register_format(EdoBranchRoles())
