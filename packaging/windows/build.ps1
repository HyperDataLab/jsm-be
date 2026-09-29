param(
    [string]$FlutterDir = "E:/jsm/jsm-fe",
    [string]$OutputDir = "$PSScriptRoot/out",
    [string]$SignTool = "",
    [string]$Certificate = "",
    [string]$InnoSetupCompiler = "ISCC.exe",
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$repo = (Resolve-Path "$PSScriptRoot/../..").Path
$stage = Join-Path $OutputDir "stage"
New-Item -ItemType Directory -Force -Path $OutputDir,$stage | Out-Null

Push-Location $repo
try {
    pyinstaller --clean --noconfirm --distpath "$OutputDir/dist" --workpath "$OutputDir/build" "$PSScriptRoot/jsm-api.spec"
    pyinstaller --clean --noconfirm --distpath "$OutputDir/dist" --workpath "$OutputDir/build" "$PSScriptRoot/jsm-worker.spec"
}
finally { Pop-Location }

Push-Location $FlutterDir
try { flutter build windows --release }
finally { Pop-Location }

$flutterRelease = Join-Path $FlutterDir "build/windows/x64/runner/Release"
Copy-Item -Recurse -Force "$flutterRelease/*" $stage
New-Item -ItemType Directory -Force -Path (Join-Path $stage "runtime") | Out-Null
Copy-Item -Recurse -Force "$OutputDir/dist/jsm-api" (Join-Path $stage "runtime/jsm-api")
Copy-Item -Recurse -Force "$OutputDir/dist/jsm-worker" (Join-Path $stage "runtime/jsm-worker")
Copy-Item -Force "$PSScriptRoot/JSM.iss" $stage

if ($SignTool -and $Certificate) {
    Get-ChildItem -LiteralPath $stage -Recurse -Filter "*.exe" | ForEach-Object {
        & $SignTool sign /fd SHA256 /a /f $Certificate $_.FullName
    }
}

Write-Host "Staged desktop runtime at $stage"

if (-not $SkipInstaller) {
    $iscc = Get-Command $InnoSetupCompiler -ErrorAction SilentlyContinue
    if (-not $iscc) {
        throw "Inno Setup compiler '$InnoSetupCompiler' was not found. Install Inno Setup or pass -SkipInstaller for staging only."
    }
    & $iscc.Source (Join-Path $stage "JSM.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup failed with exit code $LASTEXITCODE."
    }
    $installer = Join-Path $OutputDir "JSM-Setup.exe"
    if ($SignTool -and $Certificate -and (Test-Path -LiteralPath $installer)) {
        & $SignTool sign /fd SHA256 /a /f $Certificate $installer
    }
    Write-Host "Built installer at $installer"
}
