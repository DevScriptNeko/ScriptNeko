# Stock 5.4.1f1 native textures

Bounded v15 native object directories and original sidecar descriptors were
verified against the installed Windows PC player. The layout includes the
extra reader flag used in Unity 5.4. Raw, BC1, and BC3 reuse the existing
ScriptNeko editing rules. Streamed outputs append changed native mip bytes and
update only their known offsets. The code carries no game files, DLLs, or art.

The [AssetStudio layout](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/Classes/Texture2D.cs#L78)
is an independently authored MIT-licensed reference for the additional
field. The local native census confirms the same ordering.
