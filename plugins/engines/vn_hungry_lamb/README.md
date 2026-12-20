# Steam 2593370 Utage provider

This optional GPL-3.0-only plugin uses the host SDK and the existing GPL-3.0-only vn_unity_container primitives. Install that provider alongside this one. The native Crunch bridge uses the separately Zlib-licensed [Unity Crunch source](https://github.com/Unity-Technologies/crunch/tree/8708900eca8ec609d279270e72936258f81ddfb7) and the existing local notices under vn_unity_container/native. No binary is copied here.

The provider reads the exact 2021.3.18f1c1 layout and preserves its trailing 24 zero bytes. Temporary editor projections for raw and BC images use the equivalent existing codec envelopes. Only native pixel data, required stream offsets and size fields are committed. The SDK writer appends changed Unity objects. Speaker labels are read from the immutable, digest-checked original chapter in the same archive so chapter translations cannot change source identities. Scenario and chapter text writes update UTF-16 counts by the edit delta and preserve native padding. Per-batch replacement capture is bounded at 256 MiB.

[UnityPy](https://github.com/K0lb3/UnityPy) 1.25.4, MIT, was used only for offline diagnostics and independent verification. Its default texture tree omits the final 24 bytes in this edition. The package checks those bytes explicitly. No Unity runtime, assemblies or game code are loaded.
