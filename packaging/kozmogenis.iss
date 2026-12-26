; KOZMOGENİS Windows kurulumu (Inno Setup 6).  iscc /DSurum=5.6.0 packaging\kozmogenis.iss
#ifndef Surum
  #define Surum "0.0.0"
#endif
[Setup]
AppId={{8C0B7C1E-3B5F-4E0B-9C55-6A2B0D7F41E6}
AppName=Kozmogenis
AppVersion={#Surum}
AppPublisher=Kozmogenis
AppPublisherURL=https://github.com/ceablood/Kozmogenis
DefaultDirName={autopf}\Kozmogenis
DefaultGroupName=Kozmogenis
DisableProgramGroupPage=yes
; Yönetici izni istemez: okul bilgisayarlarında da kurulur
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SourceDir=..
OutputDir=cikti
OutputBaseFilename=Kozmogenis-Windows-Kurulum
SetupIconFile=packaging\kozmogenis.ico
UninstallDisplayIcon={app}\Kozmogenis.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
[Files]
Source: "dist\Kozmogenis\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Kozmogenis"; Filename: "{app}\Kozmogenis.exe"
Name: "{autodesktop}\Kozmogenis"; Filename: "{app}\Kozmogenis.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\Kozmogenis.exe"; Description: "{cm:LaunchProgram,Kozmogenis}"; Flags: nowait postinstall skipifsilent
