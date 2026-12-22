; Installs for one user, so Windows doesn't ask for an administrator.
[Setup]
AppId=Magpie
AppName=Magpie
AppVersion={#Version}
AppPublisher=Magpie
PrivilegesRequired=lowest
DefaultDirName={autopf}\Magpie
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\dist\app\magpie.ico
UninstallDisplayIcon={app}\magpie.ico
OutputDir=..\dist
OutputBaseFilename=Magpie-Windows
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[InstallDelete]
; Files of an older version could get in the way of the new one.
Type: filesandordirs; Name: "{app}\Lib"

[Files]
Source: "..\dist\app\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Tasks]
Name: desktop; Description: "Put Magpie on the desktop"

[Icons]
Name: "{autoprograms}\Magpie"; Filename: "{app}\pythonw.exe"; Parameters: "-I -m magpie.main"; IconFilename: "{app}\magpie.ico"; AppUserModelID: "Magpie"
Name: "{autodesktop}\Magpie"; Filename: "{app}\pythonw.exe"; Parameters: "-I -m magpie.main"; IconFilename: "{app}\magpie.ico"; AppUserModelID: "Magpie"; Tasks: desktop

[Run]
Filename: "{app}\pythonw.exe"; Parameters: "-I -m magpie.main"; Description: "Start Magpie"; Flags: postinstall nowait skipifsilent
