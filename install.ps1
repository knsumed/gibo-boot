# Gibo-boot : prepare la cle USB sous Windows (Ventoy, puis copie du dossier gibo).
# Lance par install.bat. Texte sans accents expres : PowerShell 5 les lit mal.
$ErrorActionPreference = 'Stop'
$v = '1.1.19'
$sha = '08c5b2ffabcb81da89eb24fc3607842cb58ada3ee67579f16682208aef685b00'
$ici = Split-Path -Parent $MyInvocation.MyCommand.Path
$tmp = Join-Path $env:TEMP 'gibo-ventoy'
$zip = Join-Path $tmp "ventoy-$v-windows.zip"
New-Item -ItemType Directory -Force $tmp | Out-Null

$pret = $false
foreach ($u in "https://github.com/ventoy/Ventoy/releases/download/v$v/ventoy-$v-windows.zip",
               "https://downloads.sourceforge.net/project/ventoy/v$v/ventoy-$v-windows.zip") {
    Write-Host "Telechargement de Ventoy $v..."
    curl.exe -fL --progress-bar -o $zip $u
    if ($LASTEXITCODE -eq 0 -and (Get-FileHash $zip -Algorithm SHA256).Hash -eq $sha) { $pret = $true; break }
}
if (-not $pret) { throw 'Telechargement de Ventoy impossible ou fichier corrompu.' }
Expand-Archive $zip $tmp -Force

Write-Host ''
Write-Host 'La fenetre Ventoy va s''ouvrir :'
Write-Host '  1. choisir la cle USB dans la liste (ATTENTION : elle sera effacee)'
Write-Host '  2. verifier que Option > Secure Boot Support est coche'
Write-Host '  3. cliquer Install (ou Update si Ventoy y est deja : les ISO sont conservees)'
Write-Host '  4. fermer la fenetre quand c''est fini'
Start-Process (Join-Path $tmp "ventoy-$v\Ventoy2Disk.exe") -Wait

$vol = Get-Volume | Where-Object { $_.FileSystemLabel -eq 'Ventoy' -and $_.DriveLetter } | Select-Object -First 1
if (-not $vol) { throw 'Aucune cle Ventoy trouvee : l''installation a ete annulee, ou la cle n''a pas de lettre.' }
Copy-Item (Join-Path $ici 'gibo') "$($vol.DriveLetter):\" -Recurse -Force
Write-Host "Cle prete ($($vol.DriveLetter):). Il reste a copier vos ISO dessus (Windows 11, SystemRescue...)."
