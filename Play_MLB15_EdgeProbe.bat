@echo off
setlocal
cd /d "%~dp0"

if not defined PS3_ISO_DKEY (
    set "PS3_ISO_DKEY=ED6635EDA0EC52FC45C2805C0004BE5E"
)

set "PERF=1"
set "EDGE_PROF=1"
set "EDGE_DUMP=%~dp0build\edge_dumps"
set "EDGE_DUMP_MAX=32"
set "EDGE_DUMP_MIN_VERTS=1"
set "EDGE_DUMP_SKIP=0"
set "EDGE_DUMP_UNIQUE=1"
set "EDGE_LOG=%~dp0build\edge_probe.log"

if not exist "%EDGE_DUMP%" mkdir "%EDGE_DUMP%"
del /q "%EDGE_DUMP%\job_*.edgebin" "%EDGE_DUMP%\job_*.txt" 2>nul

echo ========================================================
echo  MLB 15: The Show (BCUS00236) - Edge Geometry Probe
echo ========================================================
echo  Telemetria ativa ([PERF], [GPROF], [EDGE-PROF], [EDGE-OPHIST]):
echo    - Modulo SPU 204 (jobmod_8985f4aa5d54_eF5B8 @ 0x135B8)
echo    - Captura binaria (.edgebin + .txt): %EDGE_DUMP%
echo      (max=%EDGE_DUMP_MAX%, min_verts=%EDGE_DUMP_MIN_VERTS%, skip=%EDGE_DUMP_SKIP%, unique=%EDGE_DUMP_UNIQUE%)
echo  Log sendo salvo em:
echo    %EDGE_LOG%
echo.
echo  Entre em uma partida e jogue por ~15-30 segundos, depois
echo  feche o jogo normalmente para gerar os dumps e o resumo.
echo  Para inspecionar os dumps:
echo    python tools\inspect_edge_dump.py "%EDGE_DUMP%"
echo ========================================================
echo.

"%~dp0build\MLB15Recomp.exe" %* > "%EDGE_LOG%" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo Jogo encerrou com codigo %EXIT_CODE%.
) else (
    echo Jogo encerrado com sucesso.
)
echo Log salvo em: "%EDGE_LOG%"
echo Dumps Edge em: "%EDGE_DUMP%"
pause
endlocal
