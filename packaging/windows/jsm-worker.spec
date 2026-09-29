from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules


root = Path(SPECPATH).parents[1]
hiddenimports = collect_submodules("app") + collect_submodules("pymupdf4llm")
datas = collect_data_files("pymupdf4llm", include_py_files=False)
datas += [(str(root / "migrations"), "migrations")]
datas += [(str(root / "alembic.ini"), ".")]

a = Analysis(
    [str(root / "scripts" / "run_desktop_worker.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Desktop must not ship server-only adapters or their native clients.
    excludes=[
        "tkinter",
        "redis",
        "rq",
        "minio",
        "psycopg",
        "psycopg2",
        "psycopg_binary",
        "psycopg_c",
        "asyncpg",
        "app.pipeline.grobid_client",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], [], [], name="jsm-worker", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="jsm-worker")
