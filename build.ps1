$ErrorActionPreference = "Stop"

$Python = "C:\Users\MYD\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    $Python = "python"
}

& $Python -m pip install pillow pyinstaller
& $Python -m PyInstaller --noconfirm --onefile --windowed --name HatchPetRunner pet_runner.py
