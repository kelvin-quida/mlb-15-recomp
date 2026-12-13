@echo off
setlocal
cd /d "%~dp0"

if not defined PS3_ISO_DKEY (
    set "PS3_ISO_DKEY=ED6635EDA0EC52FC45C2805C0004BE5E"
)

set "EDGE_HLE=1"
set "EDGE_HLE_STATS=1"
set "PERF=1"
set "HLE_LOG=%~dp0build\edge_hle_on.log"

if not exist "%~dp0build" mkdir "%~dp0build"

echo ========================================================
echo  MLB 15: The Show (BCUS00236) - Edge HLE Mode (ON)
echo ========================================================
echo  Configuracao ativa:
echo    - EDGE_HLE=1       (Motor AVX2/SSE Fase 2 ativo)
echo    - EDGE_HLE_STATS=1 (Telemetria a cada ~2s)
echo    - PERF=1           (Perfil [GPROF] / [PERF])
echo  Log sendo salvo em:
echo    %HLE_LOG%
echo.
echo  Entre em uma partida e jogue por ~15-30 segundos,
echo  depois feche o jogo normalmente para ver o resumo.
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
echo.
echo --- Resumo [edge-hle] ---
findstr /c:"[edge-hle]" "%HLE_LOG%" 2>nul
if errorlevel 1 (
    echo (Nenhuma linha [edge-hle] encontrada no log)
)
echo -------------------------
echo Log completo salvo em: "%HLE_LOG%"
pause
endlocal
