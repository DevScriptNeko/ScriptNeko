# SPDX-License-Identifier: GPL-3.0-only
"""Use exact local stock relative to the verified Birth ME Code FORM layout."""

from scriptneko.game_patches.delta_fixed_ranges import encode as encode_fixed_ranges
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-border-labels-v5', '1.4.0')
NAVIGATION_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-navigation-prompts-v6', '1.5.0')
CHOICE_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-choice-and-flowchart-v7', '1.6.0')
KEYBOARD_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-keyboard-titles-v8', '1.7.0')
SHARED_DIALOGUE_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-shared-dialogue-roles', '1.8.0')
PER_CALL_ROLE_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-per-call-roles', '1.8.1')
PRESENTATION_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-punctuation-and-native-ui', '1.9.0')
COMPARED_KEYBOARD_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-keyboard-identity-and-native-ui', '1.9.1')
COMPARED_FLOWCHART_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-flowchart-identity-and-native-ui', '1.9.2')
EXTENDED_UI_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-extended-static-ui', '1.9.3')
CONFIRMATION_DESCRIPTIONS_PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-confirmation-descriptions', '1.9.4')
SOURCE_NAME = 'data.win'
STOCK_SIZE = 772416870
STOCK_SHA256 = '75c93fb237e0c857925b76c830848ce4239079b81095e9d6c1d7b0aac7f74af2'

# The first extent is STRG. The following 70 are the exact PNG prefixes in TXTR.
# This stock-specific table contains positions and lengths only, without asset data.
FIXED_RANGES = (
    (122695832, 1310440), (124007424, 1080113), (125087616, 1190036),
    (126277760, 9642855), (135920640, 18267590), (154188288, 14028635),
    (168216960, 2903760), (171120768, 444800), (171565568, 1176857),
    (172742528, 5376534), (178119168, 8973134), (187092352, 3998395),
    (191090816, 560018), (191650944, 7459314), (199110272, 1247534),
    (200357888, 1322246), (201680256, 1453981), (203134336, 1507178),
    (204641536, 1067433), (205709056, 1299439), (207008512, 1601227),
    (208609792, 10373115), (218982912, 9122643), (228105600, 12041891),
    (240147584, 11238548), (251386240, 11473298), (262859648, 8790279),
    (271650048, 20721603), (292371712, 610762), (292982528, 978440),
    (293961088, 8783250), (302744448, 964386), (303708928, 15288308),
    (318997248, 13921019), (332918272, 12883484), (345801856, 14541143),
    (360343040, 12438080), (372781184, 13361738), (386142976, 15442081),
    (401585152, 1239456), (402824704, 807649), (403632384, 375056),
    (404007552, 199020), (404206592, 4335221), (408541824, 11614134),
    (420156032, 13893699), (434049792, 6899944), (440949760, 21430216),
    (462380032, 6411501), (468791552, 1180345), (469971968, 1576266),
    (471548288, 5634276), (477182592, 1002459), (478185088, 5619617),
    (483804800, 1988194), (485793024, 1120532), (486913664, 5274795),
    (492188544, 166347), (492354944, 616888), (492971904, 7711669),
    (500683648, 1041830), (501725568, 7376285), (509101952, 2335806),
    (511437824, 118537), (511556480, 585037), (512141568, 2722406),
    (514864000, 751009), (515615104, 2414151), (518029312, 10578262),
    (528607616, 7938658), (536546304, 151529),
)


def matches(profile, name, path):
    return (profile.get('profile_id'), profile.get('version')) in (PROFILE, NAVIGATION_PROFILE, CHOICE_PROFILE, KEYBOARD_PROFILE, SHARED_DIALOGUE_PROFILE, PER_CALL_ROLE_PROFILE, PRESENTATION_PROFILE, COMPARED_KEYBOARD_PROFILE, COMPARED_FLOWCHART_PROFILE, EXTENDED_UI_PROFILE, CONFIRMATION_DESCRIPTIONS_PROFILE) and name == path == SOURCE_NAME


def write(original, target, output, original_info, target_info, checkpoint=None, progress=None):
    if original_info != {'size':STOCK_SIZE, 'sha256':STOCK_SHA256} or target_info['size'] != STOCK_SIZE:
        raise PatchError('invalid_outputs')
    facts = encode_fixed_ranges(original,target,output,STOCK_SIZE,FIXED_RANGES,checkpoint or (lambda: None))
    if facts['original_sha256'] != STOCK_SHA256:
        raise PatchError('source_changed')
    if facts['output_sha256'] != target_info['sha256']:
        raise PatchError('output_changed')
    if progress:
        progress(STOCK_SIZE)
    return facts
