# SPDX-License-Identifier: GPL-3.0-only
"""Export editable No Sleep HDR DDS files without changing an installation."""
import argparse
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.nosleep_hdr_sources import SOURCES
from scriptneko.game_library.paths import open_readonly
from plugins.vn_unity_container.nosleep_hdr import NoSleepHdrCapture


def export(installation, output, requested):
    root = installation.resolve(strict=True)
    parent = output.parent.resolve(strict=True)
    output = parent/output.name
    if output == root or output.is_relative_to(root) or output.exists():
        raise ValueError('Choose a new output directory outside the installed game')
    unknown = set(requested)-SOURCES.keys()
    if unknown:
        raise ValueError('Unknown exact No Sleep bundle: '+', '.join(sorted(unknown)))
    chosen = sorted(requested or SOURCES)
    codec = NoSleepHdrCapture()
    written = 0
    with TemporaryDirectory(dir=parent,prefix='.scriptneko-hdr-export-') as scratch:
        temporary = Path(scratch)/output.name
        temporary.mkdir()
        for basename in chosen:
            table = SOURCES[basename]
            with open_readonly(root,table['name'],prevent_changes=True) as original:
                if file_digest(original,'sha256').hexdigest() != table['sha256']:
                    raise ValueError(f'Different game source for {basename}')
                rows = table['textures']
                for row in rows:
                    key = row['node'],row['key']
                    result = codec.export_dds(original,rows,key,lambda: None)
                    destination = temporary/'scriptneko-hdr'/basename/key[0]/f'{key[1]}.dds'
                    destination.parent.mkdir(parents=True,exist_ok=True)
                    with destination.open('xb') as stream:
                        stream.write(result)
                    written += 1
                original.seek(0)
                if file_digest(original,'sha256').hexdigest() != table['sha256']:
                    raise ValueError(f'Game source changed during export: {basename}')
        output.mkdir()
        try:
            (temporary/'scriptneko-hdr').rename(output/'scriptneko-hdr')
        except OSError:
            output.rmdir()
            raise
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('installation',type=Path,help='Original Windows Steam installation of No Sleep')
    parser.add_argument('output',type=Path,help='New export folder outside the installation')
    parser.add_argument('--bundle',action='append',default=[],help='Export this exact bundle, repeatable. Default is all 92.')
    args = parser.parse_args(argv)
    try:
        print(f'{export(args.installation,args.output,args.bundle)} HDR DDS files exported to {args.output}')
    except (OSError,ValueError) as error:
        parser.exit(1,f'{error}\n')


if __name__ == '__main__':
    main()
