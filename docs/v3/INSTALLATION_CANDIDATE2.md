# Candidate 2 Windows installation acceptance

Historical English summary prepared on 26 October 2026. Original `docs/v3/INSTALLATION_CANDIDATE2.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `644de2338a2e6f9189b8dcc7c7529cf04f94081f4bb374ca600fbf6462f45f2a`. This records its dated implementation and evidence, not current release acceptance.

Candidate 2 installed desktop+Gemini in a new Windows 11 directory and verified 1,140 files/import provenance using its own interpreter. Five real smoke/operations/recovery/local-restart/team-restart flows passed; operations 12/recovery 21 cases. ZIP 3,848,424 bytes SHA-256 `e535a6060833966132bd1061a0a2096e9d29f5b26f66d86f6fc68e7c9ca75fc3`; manifest SHA `a055d10d08d3f5b9e93c0baa341fadcad102be8f6070b2982ccabe2ed20fd2d7`; version 0.1.0.dev0, V3 interface label.

The first earlier candidate failed Get-FileHash because an inherited PowerShell 7 Utility module shadowed Windows PowerShell 5 commands. Install.ps1 replaced it with a compatible System.Security.Cryptography SHA-256 implementation; candidate 2 was rebuilt, not patched in place or checksum checks bypassed. Its repeat succeeded under the same inherited environment.

A later parser-settings dialog fix meant candidate 2 did not qualify newer sources; [candidate 3](INSTALLATION_ACCEPTANCE.md) separately records its bytes. All original archives/failures/receipts remained immutable. This was one Windows installation, no paid API/public tunnel/private-server data/real game/mobile device acceptance.
