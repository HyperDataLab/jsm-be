#define ProductName "HyperDataLab JSM"
#define ProductVersion "1.0.8"
#define ProductExe "jsm_fe.exe"

[Setup]
AppId={{CA9FD004-8381-43AB-9D12-6D0E2C7BAF65}
AppName={#ProductName}
AppVersion={#ProductVersion}
UninstallDisplayName={#ProductName}
DefaultDirName={localappdata}\Programs\HyperDataLab\JSM
DefaultGroupName={#ProductName}
OutputDir=output
OutputBaseFilename=JSM-Setup
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#ProductExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[Files]
Source: "..\..\..\jsm-fe\build\windows\x64\runner\Release\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#ProductName}"; Filename: "{app}\{#ProductExe}"
Name: "{autodesktop}\{#ProductName}"; Filename: "{app}\{#ProductExe}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Run]
Filename: "{app}\{#ProductExe}"; Description: "Launch {#ProductName}"; Flags: nowait postinstall skipifsilent
