# PyInstaller spec for TicketWatch.exe. Run through packaging\build.ps1, which makes build\icon.ico first.
# A one-folder build: it starts faster than a one-file exe and the installer packs it anyway.

import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
ICON = ROOT / "build" / "icon.ico"
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "ticketwatch" / "__init__.py").read_text()).group(1)
nums = tuple(int(n) for n in (VERSION.split(".") + ["0"] * 4)[:4])

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=nums, prodvers=nums),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("ProductName", "TicketWatch"),
            StringStruct("FileDescription", "TicketWatch"),
            StringStruct("FileVersion", VERSION),
            StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", "TicketWatch.exe"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT)],
    datas=collect_data_files("ticketwatch", includes=["ui/*"]),
    hiddenimports=["pystray._win32", "webview.platforms.winforms", "webview.platforms.edgechromium"],
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="TicketWatch",
    icon=str(ICON),
    version=version_info,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="TicketWatch", upx=False)
