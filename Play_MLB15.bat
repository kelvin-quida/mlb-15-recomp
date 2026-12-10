@echo off
setlocal
cd /d "%~dp0"

if not defined PS3_ISO_PATH (
    set "PS3_ISO_PATH=E:\mlb\MLB 15 - The Show (USA).iso"
)
if not defined PS3_ISO_DKEY (
    set "PS3_ISO_DKEY=ED6635EDA0EC52FC45C2805C0004BE5E"
)

if not exist "%PS3_ISO_PATH%" (
    echo [MLB 15] ISO nao encontrada em "%PS3_ISO_PATH%".
    echo Defina PS3_ISO_PATH ou mantenha a ISO nesse caminho.
    pause
    exit /b 1
)
if not exist "%~dp0input\EBOOT.ELF" (
    echo [MLB 15] EBOOT.ELF nao encontrado em "%~dp0input\EBOOT.ELF".
    echo Coloque o EBOOT.ELF descriptografado (BCUS00236) na pasta input\ antes de abrir.
    pause
    exit /b 1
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
echo.

"%~dp0build\MLB15Recomp.exe" "%~dp0input\EBOOT.ELF" %*
if errorlevel 1 pause
endlocal
