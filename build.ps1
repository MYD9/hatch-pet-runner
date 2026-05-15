$ErrorActionPreference = "Stop"

$Python = "C:\Users\MYD\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    $Python = "python"
}

& $Python -m pip install -r requirements.txt
& $Python -m PyInstaller --noconfirm --onefile --windowed --name HatchPetRunner --add-data "assets;assets" pet_runner.py
& $Python -m PyInstaller --noconfirm --onefile --console --name HatchPetRunnerDebug --add-data "assets;assets" pet_runner.py
