"""Built-in palette choices shared by first-run setup and appearance settings."""
from copy import deepcopy
from .appearance_customization import default_customization, validate_customization
from .projects import ProjectError

# Seven existing presentation tokens; no executable CSS or external images.
_PRESETS = {
    'sakura': ('Sakura', ('#7750dd','#f4f2fa','#ffffff','#f8f6ff','#242037','#625c76','#ded9ec'), ('#a88af4','#111525','#1d2239','#181d30','#f2edff','#bdb5d4','#363c56')),
    'ocean': ('Ocean', ('#1669c9','#eff6fb','#ffffff','#f0f7fc','#152d43','#48647d','#ccdeeb'), ('#6cafff','#0d1926','#172b3b','#102232','#e6f3ff','#aac8e0','#2c465d')),
    'forest': ('Forest', ('#27724c','#f1f7f1','#ffffff','#f1f7ee','#1b3528','#506c5c','#d2e2d4'), ('#76cfa0','#101e19','#1b3027','#15271f','#e8f5ec','#abcab8','#345447')),
    'amber': ('Amber', ('#9b5b0a','#fcf7ed','#ffffff','#fcf5e9','#3a2b18','#77634a','#e9dcc4'), ('#edbd68','#211b13','#332b20','#292116','#fff2dc','#d1bfa3','#584a35')),
    'rose': ('Rose', ('#b64172','#fcf1f6','#ffffff','#fcf1f7','#3c2331','#7e5a6e','#ead3df'), ('#ed99ba','#22141d','#362331','#2b1b26','#ffedf5','#d6b5c7','#5b3c50')),
    'graphite': ('Graphite', ('#535e74','#f2f4f6','#ffffff','#f5f6f8','#252c38','#667082','#d6dbe3'), ('#b6c3df','#14171d','#242a35','#1b2029','#eff2f8','#b9c1ce','#424b5c')),
}
_TOKENS = ('primary','bg','surface','sidebar','text','text-soft','border')


def available_presets():
    return [dict(id=key, name=value[0], colors=dict(zip(('primary','bg','surface'),value[2][:3])), palettes=customization_for(key)['palettes'])
            for key,value in _PRESETS.items()]


def customization_for(preset, current=None):
    if not isinstance(preset,str) or preset not in _PRESETS:
        raise ProjectError('invalid','Choose an available color preset')
    result=deepcopy(current) if current is not None else default_customization()
    validate_customization(result)
    for index,mode in enumerate(('light','dark'),1):
        result['palettes'][mode]=dict(zip(_TOKENS,_PRESETS[preset][index]))
    return validate_customization(result)
