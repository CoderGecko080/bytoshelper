; Inno Setup script for Bytos Helper.
; Compile on Windows after scripts\build_windows.ps1:
;   ISCC packaging\bytoshelper.iss

#define AppName "Bytos Helper"
#define AppVersion "0.1.0"
#define AppPublisher "Bytosis Consulting"
#define AppURL "https://bytosbots.com"

[Setup]
AppId={{A7B1E5C2-4D44-4A1E-9B0A-6C2F0E8B7D11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
DefaultDirName={autopf}\Bytos Helper
DefaultGroupName=Bytos Helper
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=BytosHelper-Setup-0.1.0
Compression=lzma
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "..\dist\BytosHelper\*"; DestDir: "{app}\BytosHelper"; Flags: recursesubdirs ignoreversion
Source: "..\dist\BytosHelperService\*"; DestDir: "{app}\BytosHelperService"; Flags: recursesubdirs ignoreversion
Source: "..\.env.example"; DestDir: "{app}\BytosHelperService"; DestName: ".env.example"; Flags: ignoreversion

[Icons]
Name: "{group}\Bytos Helper"; Filename: "{app}\BytosHelper\BytosHelper.exe"
Name: "{autodesktop}\Bytos Helper"; Filename: "{app}\BytosHelper\BytosHelper.exe"
Name: "{group}\Bytos Helper Service"; Filename: "{app}\BytosHelperService\BytosHelperService.exe"

[Run]
Filename: "{app}\BytosHelper\BytosHelper.exe"; Description: "Launch Bytos Helper"; Flags: nowait postinstall skipifsilent
