"""Build a reproducible Python zipapp; Python, Tk and SQLite are runtime dependencies."""
import argparse
import os
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('output',type=Path); args=parser.parse_args()
    files={'app.py':(ROOT/'app.py').read_bytes(),'core.py':(ROOT/'core.py').read_bytes(),'encrypted_backup.py':(ROOT/'encrypted_backup.py').read_bytes(),'encrypted_vault.py':(ROOT/'encrypted_vault.py').read_bytes(),'local_assistant.py':(ROOT/'local_assistant.py').read_bytes(),'semantic.py':(ROOT/'semantic.py').read_bytes(),'pdf_import.py':(ROOT/'pdf_import.py').read_bytes(),'graph_tools.py':(ROOT/'graph_tools.py').read_bytes(),'tensions.py':(ROOT/'tensions.py').read_bytes(),'context_builder.py':(ROOT/'context_builder.py').read_bytes(),
           'LICENSE':(ROOT/'LICENSE').read_bytes(),'assets/mnemosyne.png':(ROOT/'assets/mnemosyne.png').read_bytes(),'__main__.py':b'from app import main\nmain()\n'}
    # Open exclusively so a build cannot overwrite a previous artifact by accident.
    fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o755)
    try:
        with os.fdopen(fd,'wb') as output:
            output.write(b'#!/usr/bin/env python3\n')
            with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
                for name,content in sorted(files.items()):
                    info=zipfile.ZipInfo(name,(2020,1,1,0,0,0)); info.compress_type=zipfile.ZIP_DEFLATED; info.external_attr=0o644 << 16
                    archive.writestr(info,content)
    except BaseException:
        try: args.output.unlink()
        except OSError: pass
        raise
if __name__=='__main__': main()
