# Natsume Yujincho

Local profile for the exact Japanese tables in the tested Steam installation. Enable vn_unity_container, vn_natsume and profile_natsume. No game code or online access is required. The relevant shared Addressables reader must support scoped catalogue limits.

The 22 localized objects have pinned structural hashes. The 992 story bundles link 13,724 keys to page text through shared IDs. A non-null native talker pointer resolves the character record through a CAB name and path ID, then its localized name by key. 13,220 pointers resolve, while 504 pages lack an explicit actor. Additional strings without a story link are editable without invented roles. Public metadata includes key pairs and short role identifiers, never original dialogue, graphics or executable game data. Duplicate labels retain their distinct IDs. Updating character display names does not reassign dialogue.

The 157 texture bundles and data.unity3d use fixed-size views. Keep native dimensions and block compression limits. Catalogue updates preserve all unrelated data, only refreshing changed sizes in local request options. All 158 targeted catalogue records had CRC zero in this edition. Enabled checks are never disabled. The original catalogue and source file hashes are checked during import. Export to a separate directory.

The development inventory used UnityPy 1.25.4 (MIT) independently. Production uses ScriptNeko codecs. No Unity assemblies were loaded. This scope excludes cube maps, 3D geometry, engine animations, fonts, game execution, and locales other than Japanese. Application imports from other installations with differing file hashes require separate validation.
