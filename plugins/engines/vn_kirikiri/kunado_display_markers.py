# SPDX-License-Identifier: GPL-3.0-only
"""Recognize five remaining plain English dictionary literals in Kunado."""
import re

from .kunado_dictionary import fail
from .kunado_linked_dictionary import LinkedKunadoPunctuationDictionary
from .kunado_linked_package import LinkedKunadoPunctuationPackage, LinkedNativeKunadoPunctuation
from .kunado_punctuation import PunctuationDictionary, admissible, markers

from .kunado_actor_routes import native_display_assignments


DICTIONARY = 'vn_kirikiri:kunado-linked-display-markers-dictionary'
PACKAGE = 'vn_kirikiri:kunado-linked-display-markers-package'
NATIVE = 'static-en-dictionary-display-markers-v1'
VARIANT = 'kunado-linked-display-markers-dictionary-v1'
PERCENT = re.compile(r'\b[0-9]{1,4}%(?=[.,!?;)”"\s]|$)')
AMPERSAND = re.compile(r'\b[A-Za-z]{1,12}&[A-Za-z]{1,12}\b')
BRACKET = re.compile(r'\[([^\[\]\r\n\\%&]+)\]')


def exceptions(value):
    # A TJS quoting delimiter and every pre-existing punctuation marker must
    # still be checked by the original dictionary guard. Only these three
    # stock display patterns are admitted here.
    if type(value) is not str:
        return None
    numbers = tuple(match.group() for match in PERCENT.finditer(value))
    initials = tuple(match.group() for match in AMPERSAND.finditer(value))
    brackets = tuple(BRACKET.finditer(value))
    if (len(numbers)>1 or len(initials)>1 or len(brackets)>1 or value.count('&')!=len(initials)
            or value.count('[')!=len(brackets) or value.count(']')!=len(brackets)
            or not (numbers or initials or brackets)):
        return None
    if any(len(m[1])>100 or not admissible(m[1]) for m in brackets):
        return None
    neutral = PERCENT.sub(lambda m:m[0][:-1],value)
    neutral = AMPERSAND.sub(lambda m:m[0].replace('&',''),neutral)
    neutral = BRACKET.sub(lambda m:m[1],neutral)
    if not admissible(neutral):
        return None
    return markers(value),numbers,initials,len(brackets)


class DisplayMarkerDictionary(PunctuationDictionary):
    variant = NATIVE

    def project_value(self, original, escaped):
        result = super().project_value(original,escaped)
        if result is not None or escaped:
            return result
        return original if exceptions(original) is not None else None

    def validate_target(self, value, source):
        if admissible(source):
            super().validate_target(value,source)
        else:
            signature = exceptions(source)
            if signature is None or exceptions(value)!=signature:
                fail('unsafe_text','Preserve native numbers, acronym spelling and the bracketed display shape')


class LinkedDisplayMarkerDictionary(LinkedKunadoPunctuationDictionary):
    format_id = DICTIONARY
    variant = VARIANT
    dictionary_type = DisplayMarkerDictionary
    native_variant = NATIVE


class DisplayMarkerNativePackage(LinkedNativeKunadoPunctuation):
    dictionary_type = DisplayMarkerDictionary
    text_config = {'variant':NATIVE}


class LinkedDisplayMarkerPackage(LinkedKunadoPunctuationPackage):
    codec_id = PACKAGE
    native_class = DisplayMarkerNativePackage
    source_assignments = staticmethod(native_display_assignments)
