@echo off
echo ============================================
echo  Healthcare Lead Finder - Setup and Run
echo ============================================
echo.

:: Move to the folder where this bat file lives
cd /d "%~dp0"

:: Install dependencies using whichever python is active
echo [1/2] Installing dependencies...
python -m pip install requests beautifulsoup4 pandas phonenumbers tldextract fake-useragent googlesearch-python lxml

echo.
echo [2/2] Running the tool (10 URL test)...
echo.
python main.py --max-results 10

echo.
echo Done! Check the output folder for healthcare_leads.csv
pause
