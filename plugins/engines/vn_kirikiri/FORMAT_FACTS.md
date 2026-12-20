# XP3 inventory name framing

The original engine reader at
[`krkrz/krkrz` commit `fd5c4baa6a2ef5978db1bd043634351f48667daf`](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp)
reads a 16-bit name length from `info` byte 20, followed by exactly that many
UTF-16 code units from byte 22. It does not interpret remaining `info` bytes.
The [header at that commit](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.h)
defines protected-member bit `1 << 31` separately from raw/zlib encodings.

The engine [license](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/LICENSE)
has BSD-style engine terms and separate bundled-library notices. These sources
supply facts only. No upstream implementation is copied or translated here;
this existing independent component retains its own MIT license.

`metadata_summary()` recognizes a declared UTF-16 name followed by exactly one
literal zero code unit. This narrow inventory rule allows the diagnostic to
count protection flags when such a terminator is present. It never reads member
payloads or returns an editable index, and reports neither names nor content.
Foreign, truncated, nonterminal or repeated trailing code units are refused.

Editable inspection, member reading and rebuilding retain the original strict
name framing. This diagnostic change adds no supported archive variant, game
profile, extraction filter, name recovery, encryption handling or permission to
read protected content. The wire codec remains `vn_kirikiri:xp3` version `1.0.0`.
