# SPDX-License-Identifier: GPL-3.0-only
"""Allow the proven NORCO dialogue boundary in its exact English TextAsset."""
from .norco_locale_fields import NorcoLocaleFields, NorcoLocalePackage
from .norco_locale_slots import LOCALE_SLOTS
from .norco_yarn import signature


FORMAT = 'vn_unity_container:norco-yarn-colon-boundary'
PACKAGE = 'vn_unity_container:norco-native-colon-boundary'
IDENT = 'line:02851b9'


class NorcoColonFields(NorcoLocaleFields):
    format_id = FORMAT
    role_slots = {
        **LOCALE_SLOTS,
        IDENT: ('object-000234','object-000242','d78284d640bd57e9ccb8dacc492e8c3890cff8891b7ff61a44654624d99f1dd2'),
    }

    @staticmethod
    def role_signature(key,value):
        if key!=IDENT:
            return signature(value)
        if type(value) is not str:
            return None
        left,separator,right = value.partition(': ')
        if separator!=': ':
            return None
        controls = signature(left),signature(right)
        if None in controls:
            return None
        return controls


class NorcoColonPackage(NorcoLocalePackage):
    codec_id = PACKAGE

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.format = NorcoColonFields()
