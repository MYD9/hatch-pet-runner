# Hatch Pet Runner

Small Windows desktop runner for Hatch Pet packages. It installs zipped
`pet.json` + `spritesheet.webp` packages and displays them as transparent,
draggable desktop pets.

## Pet Zip Format

The app installs a `.zip` containing either:

- `pet.json`
- `spritesheet.webp`

or a single folder containing those two files.

`pet.json` must include:

```json
{
  "id": "happy-ghast-pet",
  "displayName": "Cute Pet",
  "description": "A cute pet.",
  "spritesheetPath": "spritesheet.webp"
}
```

The spritesheet must be a `1536x1872` RGBA WebP atlas made of `192x208`
cells, 8 columns by 9 animation rows.

## Controls

- Start: automatically launches the first installed pet.
- Left-drag: move the pet. Drag left/right to play directional movement.
- Hover: slightly enlarges the pet and slows the hover animation.
- Right-click: choose animation state, resize, or quit.
- Double-click: play waving.

Installed pets are stored in:

```text
%LOCALAPPDATA%\HatchPetRunner\pets
```

## Build

Use the bundled Python runtime or any Python with Pillow and PyInstaller:

```powershell
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --onefile --windowed --name HatchPetRunner pet_runner.py
```

The executable will be written to `dist\HatchPetRunner.exe`.

`HatchPetRunnerDebug.exe` can be built with `--console` when troubleshooting.
Runtime logs are written to:

```text
%LOCALAPPDATA%\HatchPetRunner\runner.log
```
