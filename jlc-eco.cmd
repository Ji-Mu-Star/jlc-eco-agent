@echo off
setlocal
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
python -m jlc_eco %*
