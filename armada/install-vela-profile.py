#!/usr/bin/env python3
from pathlib import Path
import shutil,sys,os,tempfile
here=Path(__file__).resolve().parent; root=Path(sys.argv[1]).resolve(); p=root/'bloodborne.sh'
if not p.is_file() or not (root/'thd.py').is_file(): raise SystemExit('Expected built THD runtime')
s=p.read_text(); marker='# BB_VELA_PROFILE integration v2'
if marker not in s:
    def replace(old,new):
        global s
        if s.count(old)!=1: raise SystemExit('Unexpected launcher: '+old)
        s=s.replace(old,new,1)
    replace('if [ -n "$LSFGVK_PROFILE" ] &&','if [ "${BB_VELA_PROFILE:-0}" != 1 ] && [ -n "$LSFGVK_PROFILE" ] &&')
    old='export LD_LIBRARY_PATH=$B/lib:$B/app/bin/gpu:$B/app/bin/cpu'
    replace(old,old+'\nif [ "${BB_VELA_PROFILE:-0}" = 1 ]; then\n    export LD_LIBRARY_PATH="$LD_LIBRARY_PATH${BB_VELA_INHERITED_LIBS:+:$BB_VELA_INHERITED_LIBS}"\nfi')
    old='[ -f "$B/tune.env" ] && . "$B/tune.env"'
    replace(old,old+'\n'+marker+'\nif [ "${BB_VELA_PROFILE:-0}" = 1 ]; then\n    . "$B/vela-profile.sh"\nfi')
    backup=root/'bloodborne.sh.pre-vela'
    if not backup.exists(): shutil.copy2(p,backup)
    fd,temp=tempfile.mkstemp(dir=root,prefix='.launcher-')
    try:
        with os.fdopen(fd,'w') as f: f.write(s)
        os.chmod(temp,p.stat().st_mode & 0o777); os.replace(temp,p)
    finally:
        if os.path.exists(temp): os.unlink(temp)
for name in ('play-vela.sh','vela-profile.sh'):
    shutil.copy2(here/name,root/name); (root/name).chmod(0o755)
