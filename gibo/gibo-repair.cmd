@echo off
rem Gibo-boot : reparation de Windows depuis l'invite de commandes de l'ISO Windows.
rem (ISO Windows > Reparer l'ordinateur > Depannage > Invite de commandes, ou Maj+F10)
rem Texte sans accents expres : l'invite WinPE les affiche mal.
setlocal
set LOG=%~dp0gibo-repair.log
echo === Gibo-repair %DATE% %TIME% === >> "%LOG%"

rem X: est WinPE lui-meme, on ne le teste pas.
set W=
for %%d in (C D E F G H I J K L M N O P Q R T U V W Y Z) do if not defined W if exist %%d:\Windows\System32\config\SYSTEM set W=%%d
if not defined W (
  echo Windows introuvable sur les disques.
  echo Si le disque est chiffre BitLocker, le deverrouiller puis relancer ce script :
  echo    manage-bde -unlock D: -RecoveryPassword VOTRE-CLE-48-CHIFFRES
  echo Si aucun disque n'apparait ci-dessous, c'est materiel ou un pilote de stockage manquant :
  echo list disk | diskpart
  goto fin
)

echo Windows trouve sur %W%:
echo Les reparations vont modifier %W%: et la partition de demarrage. Ctrl+C pour annuler.
pause

echo.
echo [1/5] Verification du disque (chkdsk)
set R=/f
set SURF=N
set /p SURF=Analyse de surface pour neutraliser les secteurs defectueux, plusieurs heures (O/N) ? 
if /i "%SURF%"=="O" set R=/r
chkdsk %W%: %R%
echo chkdsk=%ERRORLEVEL% >> "%LOG%"

echo.
echo [2/5] Annulation des mises a jour a moitie installees
dism /image:%W%:\ /cleanup-image /revertpendingactions
echo revertpendingactions=%ERRORLEVEL% >> "%LOG%"

echo.
echo [3/5] Fichiers systeme (sfc, peut durer 15 minutes)
sfc /scannow /offbootdir=%W%:\ /offwindir=%W%:\Windows
echo sfc=%ERRORLEVEL% >> "%LOG%"

echo.
echo [4/5] Reconstruction du demarrage (bcdboot)
mountvol S: /S
bcdboot %W%:\Windows /s S: /f UEFI /l fr-fr
if errorlevel 1 bcdboot %W%:\Windows
echo bcdboot=%ERRORLEVEL% >> "%LOG%"

echo.
echo [5/5] Remise a zero de la liste de memoire defectueuse
bcdedit /store S:\EFI\Microsoft\Boot\BCD /deletevalue {badmemory} badmemorylist >nul 2>&1
mountvol S: /D

echo.
echo Termine. Journal : %LOG%
echo Retirer la cle et redemarrer :  wpeutil reboot
echo Si Windows ne demarre toujours pas : Depannage ^> Restauration du systeme,
echo ou Desinstaller des mises a jour, dans le menu de l'ISO Windows.
:fin
endlocal
