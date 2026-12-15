# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_all,
    collect_submodules,
    copy_metadata,
)


project_root = Path(SPECPATH).resolve()

streamlit_datas, streamlit_binaries, streamlit_hiddenimports = collect_all(
    "streamlit"
)
plotly_datas, plotly_binaries, plotly_hiddenimports = collect_all("plotly")

datas = [
    (str(project_root / "app.py"), "."),
    (str(project_root / "packaging" / "datapilot.ico"), "packaging"),
    *streamlit_datas,
    *plotly_datas,
    *copy_metadata("streamlit"),
    *copy_metadata("pandas"),
    *copy_metadata("plotly"),
    *copy_metadata("altair"),
]
binaries = [*streamlit_binaries, *plotly_binaries]
hiddenimports = [
    *streamlit_hiddenimports,
    *plotly_hiddenimports,
    *collect_submodules("backend"),
    *collect_submodules("utils"),
]

a = Analysis(
    [str(project_root / "launcher.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "_pytest", "IPython", "jupyter"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="DataPilot Lite",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_root / "packaging" / "datapilot.ico"),
)
