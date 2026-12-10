@echo off
setlocal
cd /d "%~dp0"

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
echo  Na primeira execucao, selecione a pasta do dump do jogo
echo  (pasta contendo PS3_GAME e EBOOT.ELF descriptografado).
echo ========================================================
echo.

"%~dp0build\MLB15Recomp.exe" %*
if errorlevel 1 pause
endlocal
