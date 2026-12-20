# SPDX-License-Identifier: GPL-3.0-only
"""Reproduce the reviewed source-only Crunch archive from a pinned git-archive.

Reads a locally supplied archive. No download, game code, or binary execution.
"""

import argparse
from hashlib import sha256
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ORIGINAL_SHA = "9b6d3b6464aa3071316d165241b0abfd142f07ba9b6254250063431a66b0e586"
CURATED_SHA = "0701b1dd76d254698ad0cea4a19efee1deab9966487305afdd724d0f2f5ed32b"
ALLOWED_SUFFIXES = {".cpp", ".h", ".hpp", ".vcxproj"}


def include(name):
    path = PurePosixPath(name)
    return name in {"README.md", "license.txt"} or (
        path.parts[0] in {"crnlib", "inc"}
        and path.suffix.lower() in ALLOWED_SUFFIXES
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("curated", type=Path)
    args = parser.parse_args()
    if sha256(args.original.read_bytes()).hexdigest() != ORIGINAL_SHA:
        parser.error("Original archive SHA-256 differs from reviewed commit")
    with ZipFile(args.original) as source, ZipFile(args.curated, "x") as output:
        for entry in source.infolist():
            name = entry.filename
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                parser.error("Unsafe archive path")
            if include(name):
                output.writestr(entry, source.read(entry))
    if sha256(args.curated.read_bytes()).hexdigest() != CURATED_SHA:
        parser.error("Curated archive SHA-256 differs from reviewed subset")
    print(CURATED_SHA)


if __name__ == "__main__":
    main()
