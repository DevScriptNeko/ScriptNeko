# SPDX-License-Identifier: GPL-3.0-only
from .dictionary import EdoEnglishDictionary

def setup(context):
    context.register_format(EdoEnglishDictionary())
