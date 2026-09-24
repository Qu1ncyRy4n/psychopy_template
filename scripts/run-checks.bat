@echo off
REM Launch run-checks.ps1 without fighting PowerShell's execution policy.
REM
REM Windows blocks unsigned .ps1 files by default, which is the first thing
REM that stops someone double-clicking the other script. -ExecutionPolicy
REM Bypass applies to this invocation only and changes nothing system-wide.
REM
REM Usage:
REM   scripts\run-checks.bat
REM   scripts\run-checks.bat -SkipTypes
REM   scripts\run-checks.bat -Rig C:\cclab\cclab-matlab-tools\cfg\rig-right.txt

setlocal

REM Prefer PowerShell 7 if it is installed, fall back to Windows PowerShell.
where pwsh >nul 2>nul
if %ERRORLEVEL%==0 (
    set "PS=pwsh"
) else (
    set "PS=powershell"
)

%PS% -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-checks.ps1" %*
set STATUS=%ERRORLEVEL%

REM Keep the window open when double-clicked, but not when run from a shell
REM that already has one.
if "%CMDCMDLINE:~0,7%"=="cmd.exe" if not defined PROMPT_IS_INTERACTIVE pause

exit /b %STATUS%
