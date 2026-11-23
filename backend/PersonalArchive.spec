from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules


backend_dir = Path(SPECPATH)
project_dir = backend_dir.parent
hiddenimports = (
    collect_submodules("sqlalchemy.dialects.sqlite")
    + [
        "rapidocr._version",
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
    ]
)
ocr_datas = collect_data_files("rapidocr") + collect_data_files("pymupdf")
ocr_binaries = collect_dynamic_libs("onnxruntime") + collect_dynamic_libs("pymupdf")

a = Analysis(
    [str(backend_dir / "windows_launcher.py")],
    pathex=[str(backend_dir)],
    binaries=ocr_binaries,
    datas=[
        (str(project_dir / "web" / "dist"), "web/dist"),
        (str(backend_dir / "migrations"), "backend/migrations"),
        (str(backend_dir / "alembic.ini"), "backend"),
        (str(project_dir / "Windows版使用说明.txt"), "."),
    ] + ocr_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "IPython",
        "jedi",
        "matplotlib",
        "pandas",
        "scipy",
        "seaborn",
        "sympy",
        "openpyxl",
        "pytest",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PersonalArchive",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="PersonalArchive-Windows-MVP",
)
