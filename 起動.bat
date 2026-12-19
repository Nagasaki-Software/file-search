@echo off
cd /d "%~dp0"

if "%~1"=="openbrowser" goto :openbrowser

if not exist ".venv\Scripts\python.exe" (
    echo [エラー] .venv が見つかりません。
    echo 先に「初回セットアップ.bat」をダブルクリックしてください。
    pause
    exit /b 1
)
echo ファイル検索を起動します。この黒い窓は閉じないでください。
echo 終了するときは、この窓で Ctrl + C を押してください。
echo.
start /min "" "%~f0" openbrowser
".venv\Scripts\python.exe" app.py
pause
exit /b 0

:openbrowser
rem サーバーが応答するまで最大60秒待つ。開く先のポートは server_port.txt から読む（無ければ8090）
set /a TRIES=0
:waitloop
set "PORT=8090"
if exist "server_port.txt" set /p PORT=<"server_port.txt"
echo %PORT%|findstr /r "^[0-9][0-9]*$" >nul
if errorlevel 1 set "PORT=8090"
curl.exe -s --max-time 2 http://localhost:%PORT%/api/health | findstr /c:"file-search" >nul
if not errorlevel 1 goto :ready
set /a TRIES+=1
if %TRIES% geq 60 goto :ready
timeout /t 1 /nobreak >nul
goto :waitloop

:ready
start "" http://localhost:%PORT%
exit /b 0
