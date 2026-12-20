# Curated Unity Crunch source for the optional ScriptNeko helper

Primary upstream: [Unity-Technologies/crunch](https://github.com/Unity-Technologies/crunch/tree/8708900eca8ec609d279270e72936258f81ddfb7), commit `8708900eca8ec609d279270e72936258f81ddfb7`.
The original git-archive ZIP had SHA-256 `9b6d3b6464aa3071316d165241b0abfd142f07ba9b6254250063431a66b0e586`.
`unity-crunch-source-8708900.zip` is a deterministic subset with SHA-256
`0701b1dd76d254698ad0cea4a19efee1deab9966487305afdd724d0f2f5ed32b`.
It contains 189 entries: `crnlib/` and `inc/` C++ source/header/project files,
upstream `README.md`, and unchanged upstream `license.txt` (ZLIB). The upstream
archive's `bin/crunch_x64.exe`, examples, unrelated projects, and media are
excluded. See `curate_source.py` to reproduce this exact subset from the pinned
original archive. The upstream README identifies public-domain portions by
Igor Pavlov, RYG, and Sean Barrett. Preserve its notices and the ZLIB license.

`tools/native_crunch_bridge.cpp` is ScriptNeko GPL-3.0-only code. The
`tools/scriptneko_crunch_blocks.inl` extension is GPL-3.0-only original work
and identifies adapted upstream ZLIB portions. Preserve both sets of notices.
`tools/build_native_crunch.py` checks the curated archive hash and builds the
exact-only Windows x64 helper with the v143 toolset. CI may build a temporary
helper for tests. This source repository and its online bootstrap do not ship
a DLL; binary release needs separate legal, runtime, and security review.
No game assets, game DLLs, keys, or DRM tools are included.
