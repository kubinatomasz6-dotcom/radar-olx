@echo off
REM Panel z ofertami: otworzy sie w przegladarce (http://localhost:8501)
cd /d "%~dp0"
REM Rozgrzanie bazy (jak w odbiornik.bat) – po starcie komputera losowe odczyty z dysku talerzowego sa bardzo wolne.
copy /b data\olx.db nul >nul 2>&1
python -m streamlit run app.py
