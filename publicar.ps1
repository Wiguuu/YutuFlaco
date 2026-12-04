# Arma YutuFlaco.exe + instalador y publica la versión en GitHub (la app de cada PC se actualiza sola).
# Uso: .\publicar.ps1            (toma VERSION de app.py; súbela antes de publicar)
Set-Location $PSScriptRoot
$env:YF_VERSION = (Select-String 'VERSION = "(.+)"' app.py).Matches[0].Groups[1].Value

python -m PyInstaller --noconfirm --onefile --windowed --name YutuFlaco --icon "$PWD\assets\icono.ico" `
  --add-data "$PWD\ui.html;." --add-data "$PWD\assets\logo.png;assets" `
  --distpath dist --workpath "$env:TEMP\yf-build" --specpath "$env:TEMP\yf-build" --log-level WARN app.py
if ($LASTEXITCODE) { throw "Falló PyInstaller" }
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /Q instalador.iss
if ($LASTEXITCODE) { throw "Falló el instalador" }

gh release create "v$env:YF_VERSION" dist\YutuFlaco.exe dist\YutuFlaco-Instalador.exe `
  --title "YutuFlaco $env:YF_VERSION" --notes "Descarga **YutuFlaco-Instalador.exe** y ábrelo. Si ya lo tienes instalado, se actualiza solo."
