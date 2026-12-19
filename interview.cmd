@echo off
setlocal
if "%~1"=="" (
  echo Usage: interview.cmd ^<session_id^> [agy^|claude^|codex^|--watch^|--replay] 1>&2
  exit /b 2
)
set "SESSION_ID=%~1"
shift
set "API_URL=%INTERVIEW_API_URL%"
if "%API_URL%"=="" set "API_URL=http://127.0.0.1:8080"
set "REST="
:loop
if "%~1"=="" goto done
set "REST=%REST% %1"
shift
goto loop
:done
python "%~dp0interview_bridge.py" "%SESSION_ID%" --server "%API_URL%"%REST%
