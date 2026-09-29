#define MyAppName "JSM"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Hyperdatalab"
#define MyAppExeName "JSM.exe"

[Setup]
AppId={{B5A7A4C6-4A4E-4C31-9A0A-5C6B93E93D2B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\JSM
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64
OutputDir=..
OutputBaseFilename=JSM-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Dirs]
Name: "{localappdata}\JSM\data"
Name: "{localappdata}\JSM\storage"
Name: "{localappdata}\JSM\logs"

[Icons]
Name: "{autoprograms}\JSM"; Filename: "{app}\{#MyAppExeName}"
Name: "{userdesktop}\JSM"; Filename: "{app}\{#MyAppExeName}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch JSM"; Flags: nowait postinstall skipifsilent
