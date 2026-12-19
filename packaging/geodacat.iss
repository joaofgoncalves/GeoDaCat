; Installs GeoDaCat for the current user, without administrator rights.
#ifndef Version
  #error Run packaging\build.ps1 instead of compiling this file directly.
#endif

[Setup]
AppId={{6E0B6B0C-6B1E-4C39-9C63-3B7A2B0C8D51}
AppName=GeoDaCat
AppVersion={#Version}
AppPublisher=GeoDaCat contributors
DefaultDirName={localappdata}\Programs\GeoDaCat
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=GeoDaCat-{#Version}-setup
SetupIconFile=..\native\winres\icon.ico
UninstallDisplayIcon={app}\GeoDaCat.exe
Compression={#CompressionMethod}
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
CloseApplications=no

[Tasks]
Name: autostart; Description: "Start GeoDaCat when I sign in (needed for scheduled scans)"
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; An update replaces these folders completely, so no old library stays behind.
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\server"
Type: filesandordirs; Name: "{app}\web"
Type: filesandordirs; Name: "{app}\licenses"

[Files]
; First, so that it can be taken out quickly to ask a running copy to quit.
Source: "..\{#AppFolder}\GeoDaCat.exe"; Flags: dontcopy
Source: "..\{#AppFolder}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\GeoDaCat"; Filename: "{app}\GeoDaCat.exe"
Name: "{userdesktop}\GeoDaCat"; Filename: "{app}\GeoDaCat.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "GeoDaCat"; ValueData: """{app}\GeoDaCat.exe"" --background"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\GeoDaCat.exe"; Description: "Open GeoDaCat"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\GeoDaCat.exe"; Parameters: "--quit"; Flags: runhidden; RunOnceId: "QuitGeoDaCat"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  { Any copy of this user, wherever it was started from. Otherwise the new version would
    hand over to the old one. }
  ExtractTemporaryFile('GeoDaCat.exe');
  if not Exec(ExpandConstant('{tmp}\GeoDaCat.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Result := 'GeoDaCat is still running. Quit it from its icon in the taskbar tray, then try again.';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Catalogue: String;
begin
  Catalogue := ExpandConstant('{localappdata}\GeoDaCat');
  if (Step = usPostUninstall) and DirExists(Catalogue) and not UninstallSilent then
    if MsgBox('Delete your GeoDaCat catalogue too?' + #13#10#13#10 + Catalogue + #13#10#13#10 +
        'Your spatial data is not affected. Choose No to keep the catalogue for a later installation.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(Catalogue, True, True, True);
end;
