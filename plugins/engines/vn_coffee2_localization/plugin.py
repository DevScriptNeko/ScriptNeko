"""Explicit registration only; no game profile or automatic lookup."""
from .dialogue import CoffeeDialogueCsv, CoffeeOriginalDialogueCsv
from .ui import CoffeeUICsv
from .package import CoffeePolishPackage, CoffeeOriginalPolishPackage

def setup(context):
    context.register_format(CoffeeDialogueCsv())
    context.register_format(CoffeeUICsv())
    context.register_package_codec(CoffeePolishPackage())
    context.register_format(CoffeeOriginalDialogueCsv())
    context.register_package_codec(CoffeeOriginalPolishPackage())
