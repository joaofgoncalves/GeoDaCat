; Installs GeoDaCat Client for the current user, without administrator rights.
#ifndef Version
  #error Run packaging\build.ps1 instead of compiling this file directly.
#endif

; The test installs a twin with an identity and a kind of link of its own.
#ifdef TestCopy
  #define Name "GeoDaCat Client test copy"
  #define Id "{{B7D0C3F4-6E0B-4E6A-9C1D-2F5A8E3B7C62}"
  #define Scheme "geodacat-test-copy"
#else
  #define Name "GeoDaCat Client"
  #define Id "{{3C9B2F1E-8A57-4D0C-B6E4-71D2A5F08E39}"
  #define Scheme "geodacat"
#endif

[Setup]
AppId={#Id}
AppName={#Name}
AppVersion={#Version}
AppPublisher=GeoDaCat contributors
DefaultDirName={localappdata}\Programs\{#Name}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
OutputDir={#Output}
OutputBaseFilename=GeoDaCat-Client-setup
SetupIconFile=..\native\winres\icon.ico
UninstallDisplayIcon={app}\GeoDaCat Client.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=..\build\pictures\side-100.bmp,..\build\pictures\side-150.bmp,..\build\pictures\side-200.bmp
WizardSmallImageFile=..\build\pictures\corner-100.bmp,..\build\pictures\corner-150.bmp,..\build\pictures\corner-200.bmp
CloseApplications=no

[Files]
Source: "..\build\client\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\{#Name}"; Filename: "{app}\GeoDaCat Client.exe"

[Registry]
Root: HKCU; Subkey: "Software\Classes\{#Scheme}"; ValueType: string; ValueData: "URL:GeoDaCat"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\{#Scheme}"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\{#Scheme}\DefaultIcon"; ValueType: string; ValueData: """{app}\GeoDaCat Client.exe"",0"
Root: HKCU; Subkey: "Software\Classes\{#Scheme}\shell\open\command"; ValueType: string; ValueData: """{app}\GeoDaCat Client.exe"" ""%1"""

[Run]
Filename: "{app}\GeoDaCat Client.exe"; Description: "Show what to do next"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{userappdata}\GeoDaCat Client\trusted.json"
Type: dirifempty; Name: "{userappdata}\GeoDaCat Client"
