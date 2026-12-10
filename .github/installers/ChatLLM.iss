#define AppName "Chat LLM"
#define AppVersion "1.0.0"
#define AppPublisher "Chat LLM"
#define AppExeName "ChatLLM.exe"

[Setup]
AppId={{1DA39A1B-3382-4AC7-A681-0A3E872C9C42}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\Chat LLM
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\..\installer-output
OutputBaseFilename=ChatLLM-Setup
SetupIconFile=..\..\drawable\Drawable.ico
UninstallDisplayIcon={app}\{#AppExeName}
PrivilegesRequired=admin
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\..\dist\ChatLLM.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch Chat LLM"; Flags: postinstall nowait skipifsilent
