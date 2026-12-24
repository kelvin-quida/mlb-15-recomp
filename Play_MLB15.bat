@echo off
setlocal
cd /d "%~dp0"

if not defined PS3_ISO_DKEY (
    set "PS3_ISO_DKEY=REDACTED_DISC_KEY"
)

echo ========================================================
echo  MLB 15: The Show (BCUS00236) - Windows x64 Port
echo ========================================================
echo  Controles (Controle Xbox/XInput ou Teclado):
echo    Setas       = D-Pad / Analogico Esquerdo
echo    Z / A(Xbox) = Cross (Confirmar)
echo    X / B(Xbox) = Circle (Voltar)
echo    A / X(Xbox) = Square   ^| S / Y(Xbox) = Triangle
echo    Q / W       = L1 / R1  ^| 1 / 2       = L2 / R2
echo    Enter       = Start    ^| Tab         = Select
echo ========================================================
echo  Na primeira execucao, escolha sua ISO (.iso) ou pasta
echo  de dump (PS3_GAME) e o EBOOT.ELF descriptografado.
echo ========================================================
echo.

set "GAME_EXE=%~dp0build\MLB15Recomp.exe"
if exist "%~dp0MLB15Recomp.exe" set "GAME_EXE=%~dp0MLB15Recomp.exe"
"%GAME_EXE%" %*
if errorlevel 1 pause
endlocal
