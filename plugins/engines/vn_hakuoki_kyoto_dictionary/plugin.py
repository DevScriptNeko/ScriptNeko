# SPDX-License-Identifier: GPL-3.0-only
from .dictionary import KyotoDictionary

def setup(context):
    context.register_format(KyotoDictionary())
    from .companion import KyotoCompanionGbin
    context.register_format(KyotoCompanionGbin())
