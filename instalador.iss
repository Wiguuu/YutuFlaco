; Instalador de YutuFlaco — © Wigu
#define Version GetEnv("YF_VERSION")

[Setup]
AppName=YutuFlaco
AppVersion={#Version}
AppPublisher=Wigu
AppCopyright=© Wigu. Todos los derechos reservados.
; En la carpeta del usuario: así la app puede actualizarse sola sin pedir permisos
DefaultDirName={localappdata}\Programs\YutuFlaco
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
OutputDir=dist
OutputBaseFilename=YutuFlaco-Instalador
SetupIconFile=assets\icono.ico
UninstallDisplayIcon={app}\YutuFlaco.exe
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "dist\YutuFlaco.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "bin\*"; DestDir: "{app}\bin"; Flags: ignoreversion recursesubdirs
Source: "assets\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: FaltaWebView2

[Icons]
Name: "{userdesktop}\YutuFlaco"; Filename: "{app}\YutuFlaco.exe"
Name: "{userprograms}\YutuFlaco"; Filename: "{app}\YutuFlaco.exe"

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Preparando componentes de Windows…"; Check: FaltaWebView2
Filename: "{app}\YutuFlaco.exe"; Description: "Abrir YutuFlaco ahora"; Flags: nowait postinstall

[Code]
function FaltaWebView2: Boolean;
var v: String;
begin
  Result := not (RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', v)
              or RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', v));
end;
