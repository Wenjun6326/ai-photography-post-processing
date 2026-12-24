# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

ROOT = Path(SPECPATH).resolve().parent
STATIC_DIR = ROOT / "ai_photography" / "studio" / "static"

rawpy_datas, rawpy_binaries, rawpy_hidden = collect_all("rawpy")
cv2_binaries = collect_dynamic_libs("cv2")

a = Analysis(
    [str(ROOT / "packaging" / "studio_entry.py")],
    pathex=[str(ROOT)],
    binaries=rawpy_binaries + cv2_binaries,
    datas=[(str(STATIC_DIR), "ai_photography/studio/static")] + rawpy_datas,
    hiddenimports=[
        "numpy",
        "cv2",
        "rawpy",
        "ai_photography",
        "ai_photography.studio",
        "ai_photography.studio.launcher",
        "ai_photography.studio.server",
        "ai_photography.studio.state",
        *rawpy_hidden,
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WriteCould-Studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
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
    upx=False,
    upx_exclude=[],
    name="WriteCould-Studio",
)
