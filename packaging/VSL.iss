; VSL Windows x64 installer (Inno Setup 6.7+).
;
; Per-user install by default: no administrator rights, no Python, no model
; download. The whole PyInstaller onedir payload (application, Qt, Nemotron
; runtime and model, Bible, QML, assets) is installed in one pass. User data
; stays in %APPDATA%\VSL and is never touched by install, upgrade or uninstall.

#define AppName "VSL"
#define AppVersion "1.0.0"
#define AppPublisher "VSL"
#define AppExeName "VSL.exe"

[Setup]
AppId={{9C6B2F4E-6D1A-4A55-9E6F-2C7B5A1D3E80}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\VSL
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=VSL-Setup-{#AppVersion}-x64
SetupIconFile=..\assets\icon\vsl.ico
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName} {#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
VersionInfoVersion=1.0.0.0
VersionInfoProductName={#AppName}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription={#AppName} Setup
LicenseFile=..\LICENSE_STATUS.md

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
; The complete application payload. Model (700 MB) and NeMo runtime are
; inside exactly as built; nothing is generated on the operator's machine.
Source: "..\dist\VSL\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Only files the installer created inside {app}; user data in %APPDATA%\VSL is
; deliberately not listed and therefore survives uninstall.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\qml"
Type: filesandordirs; Name: "{app}\assets"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\resources"
Type: filesandordirs; Name: "{app}\semantic"
