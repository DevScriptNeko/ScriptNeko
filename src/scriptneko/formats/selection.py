"""One explicit recipe selection policy shared by imports and discovery."""

import json

from .contracts import FormatError


def select_recipe(registry, recipes, file_key, raw, name=None):
    """Return an assigned recipe; never resolve multiple matches by priority."""
    if name is not None:
        selected = next((recipe for recipe in recipes if recipe['name'] == name), None)
    else:
        candidates = [recipe for recipe in recipes
                      if file_key.lower().endswith(recipe['file_extension'].lower())]
        matches, diagnostics = registry.identify(raw, candidates)
        if len(matches) > 1:
            raise FormatError('ambiguous_recipe', 'Choose the document format explicitly', json.dumps(matches))
        if not matches and diagnostics:
            first = diagnostics[0]
            raise FormatError(first.code, first.message, first.location)
        selected = next((recipe for recipe in candidates if recipe['name'] in matches), None)
    if selected is None:
        raise FormatError('recipe', 'Select a matching format recipe assigned to the project')
    return selected
