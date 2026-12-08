# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT_DIR = Path(SPECPATH).resolve().parent
APP_DIR = ROOT_DIR / 'app'
sys.path.insert(0, str(APP_DIR))

hiddenimports = []
hiddenimports += collect_submodules('core')
hiddenimports += collect_submodules('selenium')
hiddenimports += collect_submodules('bs4')
hiddenimports += collect_submodules('googleapiclient')
hiddenimports += collect_submodules('google.oauth2')
hiddenimports += collect_submodules('webview')
hiddenimports += collect_submodules('launcher_core')

datas = [
    (str(APP_DIR / 'launcher_ui.html'), '.'),
    (str(APP_DIR / 'tool_registry.py'), '.'),
    (str(APP_DIR / 'version.py'), '.'),
]
datas += [(str(path), 'launcher_web') for path in sorted((APP_DIR / 'launcher_web').glob('*'))]
datas += [(str(path), 'core') for path in sorted((APP_DIR / 'core').glob('*.py'))]
datas += [(str(path), 'tools') for path in sorted((APP_DIR / 'tools').glob('*.py'))]

a = Analysis(
    [str(APP_DIR / 'launcher.py')],
    pathex=[str(APP_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='抽選ツール',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='抽選ツール',
)
if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='抽選ツール.app',
        icon=None,
        bundle_identifier=None,
    )
