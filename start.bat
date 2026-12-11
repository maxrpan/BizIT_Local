@echo off
cd /d "%~dp0"
py -3.12 -V >nul 2>nul && goto python312
py -3.13 -V >nul 2>nul && goto python313
python -m scripts.dev %*
exit /b %errorlevel%

:python312
py -3.12 -m scripts.dev %*
exit /b %errorlevel%

:python313
py -3.13 -m scripts.dev %*
exit /b %errorlevel%
