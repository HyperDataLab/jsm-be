# Windows desktop package

Run `build-installer.ps1` from PowerShell on a Windows x64 build machine. The
build machine needs Flutter for Windows, Python, and Inno Setup. The script
creates a version-specific Python environment, freezes the local FastAPI
sidecar with PyInstaller, builds Flutter in local-desktop mode, checks that no
`.env` file reached the release folder, and creates
`output/JSM-Setup.exe`. The app's version remains in `ProductVersion` in
`installer.iss`.
Pass explicit executable paths when the tools are installed but are not on `PATH`:

```powershell
.\packaging\windows\build-installer.ps1 `
  -PythonExecutable 'C:\Path\To\Python\python.exe' `
  -FlutterExecutable 'C:\Path\To\Flutter\bin\flutter.bat' `
  -ISCCPath 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
```

End users need no Docker, Python, Java, or Redis. The installer is per Windows
user and the app starts its API sidecar on `127.0.0.1:8000`. SQLite, uploaded
documents, the local signing key, and the seven-day offline session are stored
under `%LOCALAPPDATA%\HyperDataLab\JSM`. A process monitor stops the sidecar
when the app exits.

The profile page includes **Local data and backup**. Export creates a versioned
ZIP under `%LOCALAPPDATA%\HyperDataLab\JSM\exports`. Import verifies the archive, keeps a copy
of the current data, and then restores the selected ZIP.

To bundle a journal/profile seed, pass a versioned local-data export when
building: `./build-installer.ps1 -SnapshotArchive 'E:\path\jsm-local-data.zip'`.
The build validates checksums and schema, strips user accounts and manuscript
evaluations, and keeps journal profiles and article files. The first launch
copies this seed into each Windows user's local data folder. The repository
does not include a seed archive, so an installer built without that argument
starts with an empty local journal database. Do not use a `.env` file as seed
data; the installer intentionally excludes environment files.
