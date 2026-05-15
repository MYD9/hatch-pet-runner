# 中文说明

Hatch Pet Runner 是一个Windows 桌面小工具，用于运行 Hatch Pet 格式的桌面宠物包。它可以安装包含 pet.json 和 spritesheet.webp 的压缩包，把宠物显示在桌面上，支持透明背景、可拖动。
## 宠物压缩包格式
程序可识别的 .zip 压缩包内容必须包含：
```powershell
pet.json
spritesheet.webp
```
也可以是一个文件夹，里面放这两个文件。
pet.json 格式示例
json
{
  "id": "happy-ghast-pet",
  "displayName": "可爱小宠物",
  "description": "一只超可爱的桌面宠物。",
  "spritesheetPath": "spritesheet.webp"
}
精灵图集（spritesheet）规格
尺寸：1536 × 1872 像素
格式：RGBA WebP（带透明通道）
网格：8 列 × 9 行
单格大小：192 × 208 像素
## 操作说明
启动：运行程序会自动加载已安装的第一个宠物
左键拖动：移动宠物；左右拖动会播放对应方向行走动画
鼠标悬停：宠物轻微放大，动画变慢
右键菜单：切换动画、调整大小、退出程序
双击：播放挥手动画
## 宠物存放路径
所有已安装宠物保存在：
```powershell
plaintext
%LOCALAPPDATA%\HatchPetRunner\pets
```
## 编译打包
需要 Python 环境，并安装依赖：
bash
## 运行
```powershell
pip install -r requirements.txt
pyinstaller --noconfirm --onefile --windowed --name HatchPetRunner pet_runner.py
```
生成的主程序：dist/HatchPetRunner.exe
## 调试版本（带控制台）：
bash
## 运行
```powershell
pyinstaller --noconfirm --onefile --console --name HatchPetRunnerDebug pet_runner.py
```
## 运行日志位置：
```powershell
plaintext
%LOCALAPPDATA%\HatchPetRunner\runner.log
```

# Hatch Pet Runner

Small Windows desktop runner for Hatch Pet packages. It installs zipped
`pet.json` + `spritesheet.webp` packages and displays them as transparent,
draggable desktop pets.

## Features

- Installs Hatch Pet `.zip` packages.
- Shows transparent always-on-top desktop pets.
- Wandering is enabled by default; pets roam around the visible desktop.
- Simulated emoji sticker mode is available but disabled by default. It shows
  sticker windows only and does not create Desktop files.
- Double-click a pet to open chat.
- Chat supports:
  - OpenAI-compatible chat completion APIs.
  - Local command bridges such as `claude -p "{prompt}" --output-format text`
    or `codex exec "{prompt}"`.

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
- Double-click: open chat.
- Right-click: choose animation state, resize, or quit.
- Right-click settings: toggle wandering, toggle emoji stickers, configure chat.

Installed pets are stored in:

```text
%LOCALAPPDATA%\HatchPetRunner\pets
```

## Build

Use the bundled Python runtime or any Python with Pillow and PyInstaller:

```powershell
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --onefile --windowed --name HatchPetRunner --add-data "assets;assets" pet_runner.py
```

The executable will be written to `dist\HatchPetRunner.exe`.

`HatchPetRunnerDebug.exe` can be built with `--console` when troubleshooting.
Runtime logs are written to:

```text
%LOCALAPPDATA%\HatchPetRunner\runner.log
```

## Agent Bridge Notes

The local command bridge is experimental and stateless: each chat message runs
one command and returns stdout. Users must install and authenticate the tool
themselves. Suggested templates:

```text
claude -p "{prompt}" --output-format text
codex exec "{prompt}"
```

Commands run with stdin closed to reduce the chance of a CLI hanging while
waiting for interactive input.
