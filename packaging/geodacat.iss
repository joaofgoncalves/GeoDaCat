; Installs GeoDaCat for the current user, without administrator rights.
#ifndef Version
  #error Run packaging\build.ps1 instead of compiling this file directly.
#endif

; The test installs a twin with an identity of its own, so it never touches a real installation.
#ifdef TestCopy
  #define Name "GeoDaCat test copy"
  #define Id "{{A1C7B1E2-52C7-4E0B-8B0E-0B7E6D0F4C11}"
  #define Output "..\build\installer-test"
#else
  #define Name "GeoDaCat"
  #define Id "{{6E0B6B0C-6B1E-4C39-9C63-3B7A2B0C8D51}"
  #define Output "..\dist"
#endif

[Setup]
AppId={#Id}
AppName={#Name}
AppVersion={#Version}
AppPublisher=GeoDaCat contributors
DefaultDirName={localappdata}\Programs\{#Name}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\{#AppFolder}\LICENCE-INSTALLER.txt
OutputDir={#Output}
OutputBaseFilename=GeoDaCat-{#Version}-setup
SetupIconFile=..\native\winres\icon.ico
UninstallDisplayIcon={app}\GeoDaCat.exe
Compression={#CompressionMethod}
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
WizardImageFile=..\build\pictures\side-100.bmp,..\build\pictures\side-150.bmp,..\build\pictures\side-200.bmp
WizardSmallImageFile=..\build\pictures\corner-100.bmp,..\build\pictures\corner-150.bmp,..\build\pictures\corner-200.bmp
CloseApplications=no

[Tasks]
Name: autostart; Description: "Start GeoDaCat when I sign in (needed for scheduled scans)"
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; An update replaces these folders completely, so no old library stays behind. In a folder without
; a GeoDaCat, folders of these names belong to somebody else.
Type: filesandordirs; Name: "{app}\runtime"; Check: IsUpdate
Type: filesandordirs; Name: "{app}\server"; Check: IsUpdate
Type: filesandordirs; Name: "{app}\web"; Check: IsUpdate
Type: filesandordirs; Name: "{app}\licenses"; Check: IsUpdate
Type: filesandordirs; Name: "{app}\client"; Check: IsUpdate

; What was unticked this time.
Type: files; Name: "{userdesktop}\{#Name}.lnk"; Tasks: not desktopicon

[Files]
; First, so that it can be taken out quickly to ask a running copy to quit.
Source: "..\{#AppFolder}\GeoDaCat.exe"; Flags: dontcopy
Source: "..\{#AppFolder}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\{#Name}"; Filename: "{app}\GeoDaCat.exe"
Name: "{userdesktop}\{#Name}"; Filename: "{app}\GeoDaCat.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#Name}"; ValueData: """{app}\GeoDaCat.exe"" --background"; Flags: uninsdeletevalue; Tasks: autostart
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#Name}"; Flags: deletevalue; Tasks: not autostart

[Run]
Filename: "{app}\GeoDaCat.exe"; Description: "Open GeoDaCat"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\GeoDaCat.exe"; Parameters: "--quit"; Flags: runhidden; RunOnceId: "QuitGeoDaCat"

[Code]
var
  WasThere, ForgetAll: Boolean;

function IsUpdate(): Boolean;
begin
  Result := WasThere;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  { Asked now, before the first new file is there. }
  WasThere := FileExists(ExpandConstant('{app}\GeoDaCat.exe'));
  { Any copy of this user, wherever it was started from. Otherwise the new version would
    hand over to the old one. }
  ExtractTemporaryFile('GeoDaCat.exe');
  if not Exec(ExpandConstant('{tmp}\GeoDaCat.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Result := 'GeoDaCat is still running. Quit it from its icon in the taskbar tray, then try again.';
end;

{ A catalogue that somebody has moved (place.py) is never deleted from here, only named. }
function Question(Folder: String): String;
var
  Lines: TArrayOfString;
begin
  if LoadStringsFromFile(Folder + '\catalogue folder.txt', Lines) and (GetArrayLength(Lines) > 0) then
    Result := 'Delete the settings and logs of GeoDaCat too?' + #13#10#13#10 + Folder + #13#10#13#10 +
        'Your catalogue lies in another folder, which stays in any case:' + #13#10#13#10 + Lines[0] + #13#10#13#10 +
        'If you no longer need it, delete that folder yourself. Your spatial data is not affected.'
  else
    Result := 'Delete your GeoDaCat catalogue too?' + #13#10#13#10 + Folder + #13#10#13#10 +
        'Your spatial data is not affected. Choose No to keep the catalogue for a later installation.';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Catalogue: String;
  Code: Integer;
begin
  Catalogue := ExpandConstant('{localappdata}\GeoDaCat');
#ifndef TestCopy
  { Asked before the program is gone, because only it knows which passwords Windows keeps for it. }
  if (Step = usUninstall) and DirExists(Catalogue) and not UninstallSilent then
    ForgetAll := MsgBox(Question(Catalogue), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
#endif
  if (Step = usUninstall) and ForgetAll then
    Exec(ExpandConstant('{app}\GeoDaCat.exe'), '--forget-passwords', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if (Step = usPostUninstall) and ForgetAll then
    DelTree(Catalogue, True, True, True);
end;
