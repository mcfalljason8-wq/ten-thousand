# Builds dist\TenThousandServer.exe, the program for the computer that hosts internet games.
param($python = "$PSScriptRoot\.venv\Scripts\python.exe")
$work = Join-Path $env:TEMP "tenthousand-server-build"
& $python -m PyInstaller --noconfirm --onefile --console --name TenThousandServer `
    --icon "$PSScriptRoot\tenthousand\assets\icon.ico" `
    --exclude-module numpy --exclude-module PIL --exclude-module tkinter --exclude-module pytest --exclude-module pygame --exclude-module certifi `
    --workpath $work --specpath $work --distpath "$PSScriptRoot\dist" "$PSScriptRoot\server_main.py"
exit $LASTEXITCODE
