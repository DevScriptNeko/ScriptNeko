# SPDX-License-Identifier: GPL-3.0-only
"""Fatal Twelve original-role projections for the two exact Chinese branches."""
from .fatal_twelve_actor_package import FatalTwelveActorPackage, fail


class _ExactChineseFatalTwelve(FatalTwelveActorPackage):
    def validate_context(self, config, *, context):
        super().validate_context(config, context=context)
        if context.source_locale != self.locale:
            fail('context', 'Select the matching source locale for the Fatal Twelve translation archive')

    def projected_member(self, group, name):
        return group == 't' and name.startswith(self.scenario_prefix) and name.endswith('.rpyc')


class FatalTwelveSimplifiedActorPackage(_ExactChineseFatalTwelve):
    codec_id = 'vn_renpy_container:fatal-twelve-simpch-authored-speakers-rpa'
    selector = {'variant': 'fatal-twelve-simpch-authored-speakers-rpa-v1'}
    locale = 'zh-Hans'
    scenario_prefix = 'tl/simpch/scenario/'


class FatalTwelveTraditionalActorPackage(_ExactChineseFatalTwelve):
    codec_id = 'vn_renpy_container:fatal-twelve-chinese-authored-speakers-rpa'
    selector = {'variant': 'fatal-twelve-chinese-authored-speakers-rpa-v1'}
    locale = 'zh-Hant'
    scenario_prefix = 'tl/chinese/scenario/'
