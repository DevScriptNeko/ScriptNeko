# The Red Strings Club — EN source / EN game slot (limited)

This disabled exact-source profile requires `vn_gamemaker_red_strings` and
`vn_gamemaker_txtr`. It enforces English as the project source language.
The selected tables contain 8,451 rows; 8,295 are exposed for editing and
156 with unqualified marker syntax remain unchanged and are omitted. Another
954 keys seen in scene files exist only in Japanese and are outside this
profile; their runtime role is unverified.

Export replaces the two files labelled English. It does not add a target-language
option; game locale selection, font support and runtime behavior are unverified.
If both EN and JA profiles match, detection is ambiguous and a person must
select one. Eleven texture atlases are included. Image edits must fit the
original PNG prefix; sources containing private `snPD` padding cannot be edited.
Neither complete dialogue nor image coverage is claimed. The profile contains
no game resources. The existing ID remains stable; version 1.1.0 introduces
language validation and the paired English slot.
