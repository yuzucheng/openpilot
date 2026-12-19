"""Build the portable offline installer using only the standard library."""
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED
from installer import FILES

here = Path(__file__).resolve().parent
with ZipFile(sys.argv[1], 'w', ZIP_DEFLATED) as out:
  out.write(here/'installer.py','__main__.py')
  for name in FILES:
    src = here/'launcher.sh' if name == 'autostart.sh' else here.parent/'device'/name
    out.write(src,name)
