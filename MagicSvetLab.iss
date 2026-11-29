#define AppVersion "0.4.0"
[Setup]
AppId=MagicSvetLab-{#AppVersion}
AppName=Magic Svet Lab
AppVersion={#AppVersion}
AppPublisher=Magic Svet
DefaultDirName={localappdata}\Programs\MagicSvetLab\{#AppVersion}
DefaultGroupName=Magic Svet Lab {#AppVersion}
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist\installer
OutputBaseFilename=MagicSvetLab-{#AppVersion}-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\MagicSvetLab.exe

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Files]
Source: "dist\MagicSvetLab\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Magic Svet Lab {#AppVersion}"; Filename: "{app}\MagicSvetLab.exe"
Name: "{userdesktop}\Magic Svet Lab {#AppVersion}"; Filename: "{app}\MagicSvetLab.exe"

[Run]
Filename: "{app}\MagicSvetLab.exe"; Description: "{cm:LaunchProgram,Magic Svet Lab}"; Flags: nowait postinstall skipifsilent
