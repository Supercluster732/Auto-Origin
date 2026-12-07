from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_data_files, copy_metadata

root = Path(SPECPATH).parent
datas = collect_data_files('periodictable') + collect_data_files('originpro')
datas += [(str(root / 'auto_origin' / 'data'), 'auto_origin/data'),
          (str(root / 'auto_origin' / 'origin_group_style_v5.c'), 'auto_origin'),
          (str(root / 'auto_origin' / 'origin_preview_pid.c'), 'auto_origin')]
datas += [(str(Path(sys.base_prefix) / 'LICENSE.txt'), 'licenses/Python')]
for package in ('originpro', 'OriginExt', 'periodictable', 'numpy', 'pyparsing'):
    datas += copy_metadata(package)
a = Analysis([str(root / 'scripts' / 'frozen_entry.py')], pathex=[str(root)],
             binaries=[], datas=datas, hiddenimports=['OriginExt'],
             hookspath=[], runtime_hooks=[], excludes=['pytest', 'tkinter.test'],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='AutoOrigin',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='AutoOrigin')
