param(
    [switch]$SkipInstaller,
    [string]$SnapshotArchive
)

$ErrorActionPreference = 'Stop'
$BackendRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$WorkspaceRoot = (Resolve-Path (Join-Path $BackendRoot '..')).Path
$FrontendRoot = Join-Path $WorkspaceRoot 'jsm-fe'
$PythonEnv = Join-Path $BackendRoot '.venv-desktop-build'
$PythonExe = Join-Path $PythonEnv 'Scripts\python.exe'
$ReleaseDir = Join-Path $FrontendRoot 'build\windows\x64\runner\Release'
$BundledBackend = Join-Path $ReleaseDir 'backend'

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw 'Packaging requires Python 3.12 on the build machine. End users will not need Python.'
}
if (-not (Test-Path -LiteralPath $PythonExe)) {
    & py -3.12 -m venv $PythonEnv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the backend packaging environment.' }
}
& $PythonExe -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'Could not update pip in the packaging environment.' }
& $PythonExe -m pip install -r (Join-Path $BackendRoot 'requirements-desktop.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not install desktop backend build dependencies.' }

Push-Location $BackendRoot
try {
    & $PythonExe -m PyInstaller --clean --noconfirm (Join-Path $PSScriptRoot 'jsm_backend.spec')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed to build the local API sidecar.' }
} finally {
    Pop-Location
}

Push-Location $FrontendRoot
try {
    & flutter clean
    if ($LASTEXITCODE -ne 0) { throw 'Could not clean the Flutter build directory.' }
    & flutter pub get
    if ($LASTEXITCODE -ne 0) { throw 'Could not resolve Flutter release dependencies.' }
    & flutter build windows --release --no-pub `
        --dart-define=JSM_LOCAL_DESKTOP=true `
        --dart-define=SSO_ISSUER_URL=https://auth-api.hyperdatalab.org `
        --dart-define=SSO_CLIENT_ID=researchpulse-ecosystem
    if ($LASTEXITCODE -ne 0) { throw 'Flutter Windows release build failed.' }
} finally {
    Pop-Location
}

$BackendDist = Join-Path $BackendRoot 'dist\jsm_backend'
if (-not (Test-Path -LiteralPath (Join-Path $BackendDist 'jsm_backend.exe'))) {
    throw 'PyInstaller output jsm_backend.exe was not found.'
}
if (Test-Path -LiteralPath $BundledBackend) {
    $ResolvedTarget = (Resolve-Path -LiteralPath $BundledBackend).Path
    $ResolvedRelease = (Resolve-Path -LiteralPath $ReleaseDir).Path
    if (-not $ResolvedTarget.StartsWith($ResolvedRelease + [IO.Path]::DirectorySeparatorChar)) {
        throw 'Refusing to replace a backend path outside the Flutter release directory.'
    }
    Remove-Item -LiteralPath $ResolvedTarget -Recurse -Force
}
New-Item -ItemType Directory -Path $BundledBackend -Force | Out-Null
Copy-Item -Path (Join-Path $BackendDist '*') -Destination $BundledBackend -Recurse

if ($SnapshotArchive) {
    $SnapshotSource = (Resolve-Path -LiteralPath $SnapshotArchive).Path
    $SnapshotOutput = Join-Path $BundledBackend 'snapshot'
    & $PythonExe (Join-Path $PSScriptRoot 'create_snapshot.py') `
        --input $SnapshotSource --output $SnapshotOutput
    if ($LASTEXITCODE -ne 0) { throw 'The journal snapshot archive could not be validated or sanitized.' }
}

$BundledEnvFiles = Get-ChildItem -LiteralPath $ReleaseDir -Force -Recurse -File |
    Where-Object { $_.Name -eq '.env' -or $_.Name.StartsWith('.env.') }
if ($BundledEnvFiles) {
    throw 'A .env file was found in the release folder. Refusing to package environment files.'
}

# Flutter's runner needs the Microsoft C++ runtime on clean Windows installs.
$RuntimeSource = Join-Path $env:WINDIR 'System32'
foreach ($RuntimeName in @('msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')) {
    $RuntimePath = Join-Path $RuntimeSource $RuntimeName
    if (-not (Test-Path -LiteralPath $RuntimePath)) {
        throw "Missing $RuntimeName. Install the x64 Visual C++ 2015-2022 runtime on the build machine first."
    }
    Copy-Item -LiteralPath $RuntimePath -Destination $ReleaseDir -Force
}

if (-not $SkipInstaller) {
    $Iscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if (-not $Iscc) {
        throw 'Install Inno Setup on the build machine or rerun with -SkipInstaller to prepare the app folder only.'
    }
    & $Iscc.Source (Join-Path $PSScriptRoot 'installer.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed to create the Windows installer.' }
}

Write-Host "Desktop release files: $ReleaseDir"
