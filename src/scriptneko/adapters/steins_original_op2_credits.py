# SPDX-License-Identifier: GPL-3.0-only
"""Independent optional STEINS;GATE OP2 prepared slots."""
from functools import partial

from scriptneko.adapters import steins_original_prepared_credits as paired
from scriptneko.adapters.prepared_kb2j_core import Scope


PROFILE=("profile_steins_gate_steam_op2:steam-412830-op2-credits-prepared","1.0.0")
FOLDER="scriptneko-steins-gate-op2"
CLOCK=(30000,1001)
SLOTS={
    f"{FOLDER}/720p.bk2":paired.Slot((1280,720),Scope(
        "4815bc06f4ff1aaa84b1abe3dffb15a55106ebc797c21b8d2dfeb84ee7c3352e",97861044,
        3333,588,845,CLOCK,18,"9fc4959b8a1faa6c953d2dec0fecfd0cd31dfb074405c20cbbfd215ed8eb8bef",2763,
        "4db4493ddbe435314190b489ada6024c8ee64414cc58f17ae7d277a6f8a8e973","op2.bk2")),
    f"{FOLDER}/1080p.bk2":paired.Slot((1920,1080),Scope(
        "4db4493ddbe435314190b489ada6024c8ee64414cc58f17ae7d277a6f8a8e973",141559844,
        3332,586,823,CLOCK,18,"ef7844f7fc1dbc254041adb02341d055e663a9a13e6342bf8bd99c73c31ce64a",2762,
        "4815bc06f4ff1aaa84b1abe3dffb15a55106ebc797c21b8d2dfeb84ee7c3352e","op2.bk2")),
}

matches=partial(paired.matches,identity=PROFILE)
select=partial(paired.select,identity=PROFILE,slots=SLOTS,folder=FOLDER)
after=partial(paired.after,identity=PROFILE,slots=SLOTS,folder=FOLDER)
write=partial(paired.write,identity=PROFILE,slots=SLOTS)
