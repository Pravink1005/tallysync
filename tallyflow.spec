# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller Specification for TallyFlow Enterprise Universal Windows Desktop App."""

from pathlib import Path
import sys

block_cipher = None

root_dir = Path(SPECPATH)

datas = [
    (str(root_dir / 'frontend' / 'dist'), 'frontend/dist'),
    (str(root_dir / 'assets'), 'assets'),
]

hiddenimports = [
    # file uploads (bill images / payment proofs): FastAPI loads these only at runtime
    'python_multipart',
    'multipart',
    'PIL.Image',
    'PIL.ImageOps',
    'uvicorn',
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.http.httptools_impl',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.on',
    'uvicorn.lifespan.off',
    'fastapi',
    'starlette',
    'starlette.middleware',
    'starlette.middleware.cors',
    'pydantic',
    'pydantic_settings',
    'sqlalchemy',
    'sqlalchemy.dialects.sqlite',
    'sqlalchemy.orm',
    'email_validator',
    'jose',
    'reportlab',
    'reportlab.pdfgen.canvas',
    'openpyxl',
    'pandas',
    'webview',
    'webview.platforms.winforms',
    'clr',
    'pythonnet',
    'pystray',
]

a = Analysis(
    ['desktop_app.py'],
    pathex=[str(root_dir)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'scipy'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TallyFlow',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # Silent launch without black command prompt window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(root_dir / 'assets' / 'app_icon.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='TallyFlow',
)
