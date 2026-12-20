# SPDX-License-Identifier: GPL-3.0-only
"""Export No Sleep 1.19 captured cubemaps as prepared DDS assets."""
from pathlib import Path
from hashlib import file_digest
from tempfile import TemporaryDirectory
import argparse
if __name__ == "__main__":
    import sys
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / "src")]
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.nosleep_cube_sources import STOCK
from scriptneko.game_patches.nosleep_cube import slots,Carrier,require

def export(game, output, requested=()):
    root=game.resolve(strict=True)
    target=output.parent.resolve(strict=True)/output.name
    require(not target.exists() and not target.is_relative_to(root),'Choose a new folder outside the game')
    require(set(requested)<=STOCK.keys(),'Unknown cubemap archive')
    count=0
    with TemporaryDirectory(dir=target.parent,prefix='sn-cubes-') as tmp:
        base=Path(tmp)/'scriptneko-hdr'
        for key in sorted(set(requested) or STOCK):
            row=STOCK[key]
            with open_readonly(root,row['name'],prevent_changes=True) as src:
                require(file_digest(src,'sha256').hexdigest()==row['sha256'],'Cubemap source mismatch')
                _,reader,faces=slots(src,Carrier(),lambda:None)
                require(set(row['slots'])=={(n,k,s.size) for (n,k),s in faces.items()},'Unexpected native layout')
                for (n,k),s in faces.items():
                    path=base/key/n/f'cube-{k}.dds'
                    path.parent.mkdir(parents=True,exist_ok=True)
                    with path.open('xb') as out:
                        out.write(s.export(reader,lambda:None))
                    count+=1
                src.seek(0)
                require(file_digest(src,'sha256').hexdigest()==row['sha256'],'Cubemap source changed')
        target.mkdir()
        base.rename(target/base.name)
    return count

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--bundle',action='append',default=[])
    args=parser.parse_args()
    print(export(args.game,args.output,args.bundle),'cubemap DDS files')

