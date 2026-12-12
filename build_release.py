"""Create a deterministic, code-only ZIP for the in-app updater."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile
ROOT=Path(__file__).parent

def build(output,notes):
    version=re.search(r"^VERSION='([^']+)'",(ROOT/'app.py').read_text(),re.M)[1]
    paths=sorted([*ROOT.glob('*.py'),*ROOT.glob('*.command'),ROOT/'requirements.lock',ROOT/'requirements.txt',ROOT/'README.md',ROOT/'UPDATES.md',ROOT/'SECURITY.md',ROOT/'CHANGELOG.md',ROOT/'CONTRIBUTING.md',*(ROOT/'docs').glob('*.md'),* (ROOT/'static').glob('*')])
    excluded={'build_release.py','migrate_install.py','Install Update Support.command'}
    files={p.relative_to(ROOT).as_posix():p.read_bytes() for p in paths if p.is_file() and p.name not in excluded}
    manifest={'app':'lesson-scribe','protocol':1,'schema':2,'migration':'additive','version':version,'notes':notes,
      'system_dependencies':['python3.12','ffmpeg','ffprobe','whisper-cli','deno'],
      'files':{name:hashlib.sha256(data).hexdigest() for name,data in files.items()}}
    files['release.json']=(json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data in sorted(files.items()):
            info=zipfile.ZipInfo(name,(2026,1,1,0,0,0)); info.external_attr=0o100644<<16; info.compress_type=zipfile.ZIP_DEFLATED; z.writestr(info,data)
    return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('output');parser.add_argument('--notes',required=True);args=parser.parse_args()
    build(args.output,args.notes)
