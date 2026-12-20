# Fatal Twelve Chinese branch candidates

The installed `game/tl.rpa` includes English, Simplified Chinese (`simpch`) and Traditional Chinese (`chinese`). The installed `screens.rpyc` contains explicit language actions for both Chinese branches. The publisher also lists both variants on the Steam page.

Each Chinese branch has the exact 18,135 base scenario identifiers used by the matching Ren'Py 7.3.5 lookup path. The branch supplies 18,179 editable fields in 29 compiled scenario documents and 723 populated string values in four auxiliary documents. The auxiliaries contain 61 original localized character display values. Every one of the 7,359 attributed scenario units joins an authored character declaration and a localized lookup value. The projected editor speaker labels come from the original base character declarations. The branch-specific display values remain separate editable game fields. No literal game names or dialogue are distributed with the candidate metadata.

The staged actor archive transports have distinct codec IDs for the exact two branch prefixes. They reuse the existing Fatal Twelve speaker projection and preserve both published Japanese and English paths. The profiles inherit the previously qualified 3,134 static graphics with their exact source pins. The verifier bounds the fresh SDK workspace to the 267 static pictures in the two tested archives, since the separately pinned images archive is 3.9 GB. It changes every auxiliary value, one scenario field per document, and one shared image in the same export. Every remaining archive member and original input must preserve its bytes.

The English-only opening in `game/tl.rpa` is a separate native movie member. It sits outside the five films in `game/movies.rpa` and outside these staged profiles. This verification also leaves runtime rendering, dynamically generated text, font coverage and publication review open.

Run `python -m staging.fatal_twelve_chinese.verify` with the repository, `src` and `staging/fatal_twelve_scope` on `PYTHONPATH`. The staged provider and exports are temporary on `Z:`. The verifier saves the candidate profiles and metadata receipt only after both tests pass.

For the optional packages, add `tests` to `PYTHONPATH` and run `python -m staging.fatal_twelve_chinese.prepare_integration`. It creates two independent data packages that are disabled by default and records exact before/after hashes in `publication/delta.json`. Existing English and Japanese profile files remain exactly as installed. The ordinary picker confirms each opted-in package independently. Enabling all four language packages exposes all four matching current profiles for an explicit choice. Review and recheck all `before_sha256` pins immediately before integration.

- [Fatal Twelve language listing](https://store.steampowered.com/app/620210/Fatal_Twelve/)
- [Pinned Ren'Py translation lookup](https://github.com/renpy/renpy/blob/40cefb1db6b8fb762fb8aea50bcbba99c8f565bf/renpy/translation/__init__.py)
