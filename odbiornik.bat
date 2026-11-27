@echo off
REM Odbiornik automatycznych aktualizacji z przegladarki (Tampermonkey). Zostaw to okno otwarte.
cd /d "%~dp0"
REM Baza lezy na dysku talerzowym: po starcie komputera czytamy ja raz po kolei (kilka sekund), zeby trafila do
REM pamieci podrecznej Windows. Bez tego losowe odczyty panelu i odbiornika potrafia stac kilka minut.
copy /b data\olx.db nul >nul 2>&1
python -m src.odbiornik
pause
