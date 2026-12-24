@echo off
setlocal
cd /d "%~dp0.."
set "ROOT=%CD%"

set "PERF=1"
set "PROFILE_LOG=%ROOT%\build\perf_profile.log"

echo ========================================================
echo  MLB 15: The Show (BCUS00236) - Profiling Mode (PERF=1)
echo ========================================================
echo  Telemetria ativa ([GPROF] / [PERF]):
echo    - cellSpurs, spu_coherency, cellGcmSys e D3D12
echo  Log sendo salvo em:
echo    %PROFILE_LOG%
echo.
echo  Entre em uma partida, jogue por ~15-30 segundos e
echo  feche o jogo normalmente para gerar os dados.
echo ========================================================
echo.

"%ROOT%\build\MLB15Recomp.exe" %* > "%PROFILE_LOG%" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"

echo.
if not "%EXIT_CODE%"=="0" (
    echo Jogo encerrou com codigo %EXIT_CODE%.
) else (
    echo Jogo encerrado com sucesso.
)
echo Log de profiling salvo em: "%PROFILE_LOG%"
pause
endlocal
