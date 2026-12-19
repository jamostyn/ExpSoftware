# -*- mode: python ; coding: utf-8 -*-
# The one build definition for both apps (build_mac.sh and build_exe.ps1 run it): a Mac app folder on a Mac,
# one .exe on Windows. It also puts THIRD_PARTY_NOTICES.md and the licence texts of everything that is really
# bundled (tools/licence_texts.py) inside the app; a bundled part with no text stops the build.
import importlib.util
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

MAC = sys.platform == 'darwin'

a = Analysis(
    ['run.py'],
    pathex=[],
    binaries=[],
    datas=[('assets', 'assets'), ('THIRD_PARTY_NOTICES.md', '.')] + ([('LICENSE', '.')] if Path('LICENSE').is_file() else []),
    hiddenimports=collect_submodules('workspace_shared'),   # the app loads shared parts by name (use_part)
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

_spec = importlib.util.spec_from_file_location('licence_texts', 'tools/licence_texts.py')
licence_texts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(licence_texts)
a.datas += [(f'{folder}/{Path(src).name}', src, 'DATA')
            for src, folder in licence_texts.check(list(a.pure) + list(a.binaries) + list(a.datas))]

pyz = PYZ(a.pure)

if MAC:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name='ExpSoftware',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch='arm64',
        codesign_identity=None,
        entitlements_file=None,
        icon=['assets/app.icns'],
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=True,
        upx_exclude=[],
        name='ExpSoftware',
    )
    # The bundle id keeps its old text on purpose: macOS ties an app's saved permissions to it.
    app = BUNDLE(
        coll,
        name='ExpSoftware.app',
        icon='assets/app.icns',
        bundle_identifier='local.studentorganizer.app',
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name='ExpSoftware',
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
        icon=['assets\\app.ico'],
    )
