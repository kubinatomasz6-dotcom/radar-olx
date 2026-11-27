@echo off
REM Import nowych plikow z data\raw\ + klasyfikacja + oplacalnosc
cd /d "%~dp0"
python -m src.importer
pause
