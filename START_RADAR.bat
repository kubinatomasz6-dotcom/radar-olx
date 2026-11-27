@echo off
REM Radar OLX - jedno klikniecie: odbiornik + panel + karta olx.pl (tam skrypt Tampermonkey robi update).
cd /d "%~dp0"
echo Radar OLX: uruchamiam...
copy /b data\olx.db nul >nul 2>&1
start "Radar OLX - odbiornik (nie zamykaj)" cmd /k python -m src.odbiornik
timeout /t 6 /nobreak >nul
start "Radar OLX - panel (nie zamykaj)" cmd /k python -m streamlit run app.py --server.headless true
timeout /t 8 /nobreak >nul
start "" "http://localhost:8501/update"
start "" "https://www.olx.pl/"
echo Gotowe. Zostaw otwarte okna odbiornika i panelu oraz karte olx.pl.
timeout /t 5 >nul
