# Builds dist\TenThousand.exe. Work files go to the local temp folder because this project is on a network drive.
$root = $PSScriptRoot
$work = Join-Path $env:TEMP "tenthousand-build"
& "$root\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --windowed --name TenThousand `
    --icon "$root\tenthousand\assets\icon.ico" --add-data "$root\tenthousand\assets;tenthousand\assets" `
    --exclude-module numpy --exclude-module PIL --exclude-module tkinter --exclude-module pytest `
    --workpath $work --specpath $work --distpath "$root\dist" "$root\main.py"
exit $LASTEXITCODE
