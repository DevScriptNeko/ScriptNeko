# SPDX-License-Identifier: GPL-3.0-only
"""Nine RGB icon frames from the exact unsigned Windows launcher in app 615530."""

from collections.abc import Mapping

from plugins.vn_silver_case_title_icons.layout import ExactTitleArchive, Title
from scriptneko.sdk import GameAssetError


PROVIDER = 'vn_love_money_launcher_icons'
OWNER = 'profile_love_money_launcher_icons'
ARCHIVE = f'{PROVIDER}:exact-windows-icon-layout'
PROFILE = f'{OWNER}:windows-steam-615530-launcher-icons','1.0.0'
TITLE = Title(615530,'Love, Money, Rock’n’Roll',"Love, Money, Rock'n'Roll.exe",672256,
              '985615e7d6a5ac0e3cc3e90ff52b8c4afc6c76d245284e2f8a1bd61ca91e7f88',
              'c47dbc4d31c21a530e603bb46141a45e1dc80a0c4087c72c162c86ed0d9d10bd',360,56832,
              (105136,106264,108704,112968,122608,139544,177600,245224,397328))


class LoveMoneyLauncherIcons(ExactTitleArchive):
    codec_id = ARCHIVE

    @staticmethod
    def title(config):
        if not isinstance(config,Mapping) or set(config)!={'app_id'} or type(config['app_id']) is not int or config['app_id']!=TITLE.app_id:
            raise GameAssetError('config','Select the exact Steam Windows Love, Money, Rock’n’Roll launcher')
        return TITLE

    def parse(self,data):
        return self.fixed_layout(data,TITLE)


def setup(context):
    context.register_archive_codec(LoveMoneyLauncherIcons())
