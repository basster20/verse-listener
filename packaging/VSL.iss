; LVX Windows x64 installer (Inno Setup 6.7+).
;
; Per-user install by default: no administrator rights, no Python, no model
; download. The whole PyInstaller onedir payload (application, Qt, Nemotron
; runtime and model, Bible, QML, assets) is installed in one pass. User data
; stays in %LOCALAPPDATA%\LVX\LVX (copied once from the pre-rename
; %LOCALAPPDATA%\VSL\VSL by the application) and is never touched by install,
; upgrade or uninstall.
;
; LVX was previously named VSL. The AppId is unchanged, so installing
; LVX upgrades a VSL install in place; [InstallDelete] removes VSL.exe and
; the old VSL shortcuts.

#define AppName "LVX"
#define AppVersion "2.0.0"
#define AppPublisher "LVX"
#define AppExeName "LVX.exe"
#define LegacyName "VSL"

[Setup]
AppId={{9C6B2F4E-6D1A-4A55-9E6F-2C7B5A1D3E80}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\LVX
DefaultGroupName={#AppName}
; An upgrade from VSL must not keep the old "VSL" Start menu folder.
UsePreviousGroup=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=LVX-Setup-{#AppVersion}-x64
SetupIconFile=..\assets\icon\lvx.ico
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
VersionInfoVersion=2.0.0.0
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
Source: "..\dist\LVX\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Upgrading a VSL install: its executable and shortcuts carry the old name.
Type: files; Name: "{app}\{#LegacyName}.exe"
Type: files; Name: "{autoprograms}\{#LegacyName}\{#LegacyName}.lnk"
Type: files; Name: "{autoprograms}\{#LegacyName}\Uninstall {#LegacyName}.lnk"
Type: dirifempty; Name: "{autoprograms}\{#LegacyName}"
Type: files; Name: "{autodesktop}\{#LegacyName}.lnk"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Only files the installer created inside {app}; user data in %LOCALAPPDATA% is
; deliberately not listed and therefore survives uninstall.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\qml"
Type: filesandordirs; Name: "{app}\assets"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\resources"
Type: filesandordirs; Name: "{app}\semantic"

[Code]
// A running LVX holds LVX.exe, the Qt/ONNX/NDI DLLs and its bundled ASR
// runtime open, so deleting the payload fails with sharing violations. Inno's
// RestartManager pass does not close a window-less instance and does not
// schedule a reboot delete, which used to strand ~200 files. Close the
// processes that belong to *this* installation before deletion starts.
//
// Ownership is decided by executable path, never by image name: a portable copy
// or a second installation running elsewhere is left alone.

const
  PROCESS_QUERY_LIMITED_INFORMATION = $1000;
  TH32CS_SNAPPROCESS = $00000002;
  MAX_PATH_CHARS = 1024;
  MAX_OWNED = 16;
  GRACEFUL_POLLS = 32;   // 32 x 250 ms = 8 s to shut down cleanly
  FORCED_POLLS = 16;     // 16 x 250 ms = 4 s after a forced kill
  POLL_MS = 250;

type
  TProcessEntry32 = record
    dwSize: DWORD;
    cntUsage: DWORD;
    th32ProcessID: DWORD;
    th32DefaultHeapID: DWORD;
    th32ModuleID: DWORD;
    cntThreads: DWORD;
    th32ParentProcessID: DWORD;
    pcPriClassBase: LongInt;
    dwFlags: DWORD;
    szExeFile: array[0..259] of Char;
  end;

var
  AllOwnedTerminated: Boolean;

function CreateToolhelp32Snapshot(dwFlags, th32ProcessID: DWORD): THandle;
  external 'CreateToolhelp32Snapshot@kernel32.dll stdcall';
function Process32FirstW(hSnapshot: THandle; var lppe: TProcessEntry32): BOOL;
  external 'Process32FirstW@kernel32.dll stdcall';
function Process32NextW(hSnapshot: THandle; var lppe: TProcessEntry32): BOOL;
  external 'Process32NextW@kernel32.dll stdcall';
function OpenProcess(dwDesiredAccess: DWORD; bInheritHandle: BOOL;
  dwProcessId: DWORD): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function QueryFullProcessImageNameW(hProcess: THandle; dwFlags: DWORD;
  lpExeName: String; var lpdwSize: DWORD): BOOL;
  external 'QueryFullProcessImageNameW@kernel32.dll stdcall';
function CloseHandle(hObject: THandle): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';
function GetCurrentProcessId: DWORD;
  external 'GetCurrentProcessId@kernel32.dll stdcall';

// Full image path of a process, or '' when it cannot be queried (protected or
// already exited). Never raises: an inaccessible process is simply skipped.
function ProcessImagePath(PID: DWORD): String;
var
  Handle: THandle;
  Buffer: String;
  Size: DWORD;
  Zero: Integer;
begin
  Result := '';
  Handle := OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, PID);
  if Handle = 0 then
    exit;
  try
    SetLength(Buffer, MAX_PATH_CHARS);
    Size := MAX_PATH_CHARS;
    if QueryFullProcessImageNameW(Handle, 0, Buffer, Size) then
    begin
      Zero := Pos(#0, Buffer);
      if Zero > 0 then
        Result := Copy(Buffer, 1, Zero - 1)
      else
        Result := Buffer;
    end;
  finally
    CloseHandle(Handle);
  end;
end;

function IsProcessAlive(PID: DWORD): Boolean;
begin
  Result := ProcessImagePath(PID) <> '';
end;

// The bundled NeMo runtime, at its installed path (version-independent).
function IsBundledRuntime(const Path, Root: String): Boolean;
var
  Prefix: String;
begin
  Prefix := Root + '\_internal\runtime\nemo-speech\';
  Result := (Copy(Path, 1, Length(Prefix)) = Prefix)
    and (ExtractFileName(Path) = 'nemo-speech.exe');
end;

function IsOwnedProcess(const Path, Root: String): Boolean;
begin
  // vsl.exe: an install upgraded from VSL may still run the old executable.
  Result := (Path = Root + '\lvx.exe') or (Path = Root + '\vsl.exe')
    or IsBundledRuntime(Path, Root);
end;

function AnyOwnedAlive(Pids: array of DWORD; Count: Integer): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 0 to Count - 1 do
    if IsProcessAlive(Pids[I]) then
      Result := True;
end;

procedure CloseOwnedProcesses();
var
  Root: String;
  Snapshot: THandle;
  Entry: TProcessEntry32;
  Pids: array[0..MAX_OWNED - 1] of DWORD;
  Paths: array[0..MAX_OWNED - 1] of String;
  Count, I, Poll, Code: Integer;
  Current: DWORD;
begin
  AllOwnedTerminated := True;
  Root := Lowercase(ExpandConstant('{app}'));
  Current := GetCurrentProcessId();
  Count := 0;

  Snapshot := CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
  if Snapshot <> THandle(-1) then
  begin
    Entry.dwSize := SizeOf(Entry);
    if Process32FirstW(Snapshot, Entry) then
      repeat
        if (Entry.th32ProcessID <> Current) and (Count < MAX_OWNED) then
        begin
          Paths[Count] := Lowercase(ProcessImagePath(Entry.th32ProcessID));
          if (Paths[Count] <> '') and IsOwnedProcess(Paths[Count], Root) then
          begin
            Pids[Count] := Entry.th32ProcessID;
            Count := Count + 1;
          end;
        end;
      until not Process32NextW(Snapshot, Entry);
    CloseHandle(Snapshot);
  end;

  if Count = 0 then
  begin
    Log('LVX uninstall: no running process belongs to ' + Root);
    exit;
  end;

  // Graceful first: taskkill without /F posts WM_CLOSE, so the app can stop its
  // ASR runtime and flush its own state instead of being killed outright.
  for I := 0 to Count - 1 do
  begin
    Log(Format('LVX uninstall: asking %s (pid %d) to close', [Paths[I], Pids[I]]));
    Exec(ExpandConstant('{sys}\taskkill.exe'), Format('/PID %d', [Pids[I]]), '',
         SW_HIDE, ewWaitUntilTerminated, Code);
  end;

  for Poll := 1 to GRACEFUL_POLLS do
  begin
    if not AnyOwnedAlive(Pids, Count) then
      break;
    Sleep(POLL_MS);
  end;

  // Anything still holding the payload belongs to this install and is force
  // terminated, including a runtime orphaned by a killed parent.
  for I := 0 to Count - 1 do
    if IsProcessAlive(Pids[I]) then
    begin
      Log(Format('LVX uninstall: force terminating %s (pid %d)', [Paths[I], Pids[I]]));
      Exec(ExpandConstant('{sys}\taskkill.exe'), Format('/F /PID %d', [Pids[I]]),
           '', SW_HIDE, ewWaitUntilTerminated, Code);
    end;

  for Poll := 1 to FORCED_POLLS do
  begin
    if not AnyOwnedAlive(Pids, Count) then
      break;
    Sleep(POLL_MS);
  end;

  for I := 0 to Count - 1 do
    if IsProcessAlive(Pids[I]) then
    begin
      AllOwnedTerminated := False;
      Log(Format('LVX uninstall: %s (pid %d) still running; files stay locked', [Paths[I], Pids[I]]));
    end;
end;

function InitializeUninstall(): Boolean;
begin
  CloseOwnedProcesses();
  // Refuse to delete into a locked directory: a failed uninstall reports a
  // non-zero exit code and leaves a working installation, instead of silently
  // stranding files.
  Result := AllOwnedTerminated;
end;
