@echo off
setlocal
cd /d "%~dp0"

if not defined PS3_ISO_DKEY (
    set "PS3_ISO_DKEY=ED6635EDA0EC52FC45C2805C0004BE5E"
)

set "EDGE_HLE=0"
set "PERF=1"
set "HLE_LOG=%~dp0build\edge_hle_off.log"

if not exist "%~dp0build" mkdir "%~dp0build"

echo ========================================================
echo  MLB 15: The Show (BCUS00236) - Edge HLE Baseline (OFF)
echo ========================================================
echo  Configuracao ativa:
echo    - EDGE_HLE=0 (Edge HLE desativado - VM SPU recompilada)
echo    - PERF=1     (Perfil [GPROF] / [PERF])
echo  Log sendo salvo em:
echo    %HLE_LOG%
echo.
echo  Use na mesma cena do Play_MLB15_EdgeHLE.bat para comparar
echo  FPS e desempenho (teste A/B).
echo ========================================================
echo.

"%~dp0build\MLB15Recomp.exe" %* > "%HLE_LOG%" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo Jogo encerrou com codigo %EXIT_CODE%.
) else (
    echo Jogo encerrado com sucesso.
)
echo Log salvo em: "%HLE_LOG%"
pause
endlocal
