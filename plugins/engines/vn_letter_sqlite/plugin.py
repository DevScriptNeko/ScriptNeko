from .format import LetterSQLiteFormat
from .protected_ui import LetterProtectedUI

def setup(context):
    context.register_format(LetterSQLiteFormat())
    context.register_format(LetterProtectedUI())
