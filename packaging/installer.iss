; Inno Setup script for the TicketWatch installer. Run through packaging\build.ps1.
; Installs for the current user only (no admin prompt) into %LOCALAPPDATA%\Programs\TicketWatch.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "TicketWatch"
#define AppExe "TicketWatch.exe"
#define AUMID "TicketWatch.App"

[Setup]
AppId={{6E0C3B1A-58F2-4C1D-9B7E-2A4F7D8C9E31}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\TicketWatch\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AUMID}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AUMID}"; Tasks: desktopicon

[Registry]
; The app writes these itself; remove them when it is uninstalled.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#AppName}"; Flags: uninsdeletevalue dontcreatekey
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\{#AUMID}"; ValueType: none; Flags: uninsdeletekey dontcreatekey

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Stop the app (and the Edge window it drives) so its files can be removed.
Filename: "{sys}\taskkill.exe"; Parameters: "/im {#AppExe} /f /t"; Flags: runhidden; RunOnceId: "StopApp"

[Code]
// Close a running copy before files are replaced. It lives in the tray, so closing the window isn't enough.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/im {#AppExe} /f /t', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
