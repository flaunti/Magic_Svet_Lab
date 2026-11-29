#define AppVersion "0.4.1"
#define FFmpegArchive "ffmpeg-9.0.2-essentials_build.7z"
#ifdef TestBuild
#define ProductId "MagicSvetLab-Test-"
#define ProductName "Magic Svet Lab Test"
#define ProductFolder "MagicSvetLab-Test"
#define OutputFolder "dist\installer-test"
#define SetupName "MagicSvetLab-" + AppVersion + "-Test-Setup"
#else
#define ProductId "MagicSvetLab-"
#define ProductName "Magic Svet Lab"
#define ProductFolder "MagicSvetLab"
#define OutputFolder "dist\installer"
#define SetupName "MagicSvetLab-" + AppVersion + "-Setup"
#endif
[Setup]
AppId={#ProductId}{#AppVersion}
AppName={#ProductName}
AppVersion={#AppVersion}
AppPublisher=Magic Svet
DefaultDirName={localappdata}\Programs\{#ProductFolder}\{#AppVersion}
DefaultGroupName=Magic Svet Lab {#AppVersion}
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputFolder}
OutputBaseFilename={#SetupName}
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\MagicSvetLab.exe
ArchiveExtraction=enhanced/nopassword
WizardStyle=modern dynamic
#ifdef TestBuild
CreateUninstallRegKey=no
#endif

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Files]
Source: "dist\MagicSvetLab\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
#ifdef OnlineFFmpeg
Source: "https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/{#FFmpegArchive}"; DestName: "{#FFmpegArchive}"; DestDir: "{app}\_internal\ffmpeg"; ExternalSize: 329221735; Hash: "4705843ccaaf54257c16ad90f3e952ece33c17df964ecf7bfdbb0f49c7171077"; Flags: external download extractarchive recursesubdirs ignoreversion
#endif

#ifndef TestBuild
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Icons]
Name: "{group}\Magic Svet Lab {#AppVersion}"; Filename: "{app}\MagicSvetLab.exe"
Name: "{userdesktop}\Magic Svet Lab {#AppVersion}"; Filename: "{app}\MagicSvetLab.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MagicSvetLab.exe"; Description: "{cm:LaunchProgram,Magic Svet Lab}"; Flags: nowait postinstall skipifsilent
#endif
