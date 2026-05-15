from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from tkinter import (
    BooleanVar,
    END,
    IntVar,
    LabelFrame,
    Menu,
    StringVar,
    Text,
    Tk,
    Toplevel,
    filedialog,
    messagebox,
)
from tkinter import ttk

from PIL import Image, ImageEnhance, ImageFilter, ImageTk

try:
    import keyring
except Exception:  # pragma: no cover - optional dependency path
    keyring = None


APP_NAME = "HatchPetRunner"
CELL_WIDTH = 192
CELL_HEIGHT = 208
ROWS = [
    ("idle", 6, 120),
    ("running-right", 8, 90),
    ("running-left", 8, 90),
    ("waving", 4, 130),
    ("jumping", 5, 110),
    ("failed", 8, 130),
    ("waiting", 6, 130),
    ("running", 6, 100),
    ("review", 6, 120),
]

DEFAULT_SETTINGS = {
    "wander_enabled": True,
    "emoji_mode_enabled": False,
    "emoji_warning_accepted": False,
    "provider_mode": "command",
    "api_base_url": "https://api.openai.com/v1/chat/completions",
    "api_model": "gpt-4o-mini",
    "api_system_prompt": "You are a friendly desktop pet assistant.",
    "command_template": 'powershell -NoProfile -Command "Write-Output {prompt}"',
    "command_workdir": "",
    "command_timeout": 60,
}
SECRET_SERVICE = "HatchPetRunner"
SECRET_USERNAME = "openai-compatible-api-key"


@dataclass(frozen=True)
class Pet:
    pet_id: str
    display_name: str
    description: str
    folder: Path
    spritesheet: Path


def app_data_dir() -> Path:
    root = os.environ.get("LOCALAPPDATA")
    if root:
        return Path(root) / APP_NAME
    return Path.home() / f".{APP_NAME}"


def installed_pets_dir() -> Path:
    path = app_data_dir() / "pets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_path() -> Path:
    path = app_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path / "runner.log"


def log(message: str) -> None:
    with log_path().open("a", encoding="utf-8") as handle:
        handle.write(message.rstrip() + "\n")


def settings_path() -> Path:
    path = app_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path / "settings.json"


def load_settings() -> dict:
    path = settings_path()
    if not path.is_file():
        return dict(DEFAULT_SETTINGS)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        log("Failed to read settings; using defaults")
        return dict(DEFAULT_SETTINGS)
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(data, dict):
        settings.update(data)
    return settings


def save_settings(settings: dict) -> None:
    settings_path().write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def get_api_key() -> str:
    if keyring is None:
        return ""
    try:
        return keyring.get_password(SECRET_SERVICE, SECRET_USERNAME) or ""
    except Exception as exc:
        log(f"Failed to read API key from keyring: {exc}")
        return ""


def set_api_key(value: str) -> None:
    if keyring is None:
        raise RuntimeError("keyring is not available; install requirements.txt first")
    try:
        if value:
            keyring.set_password(SECRET_SERVICE, SECRET_USERNAME, value)
        else:
            try:
                keyring.delete_password(SECRET_SERVICE, SECRET_USERNAME)
            except Exception:
                pass
    except Exception as exc:
        raise RuntimeError(f"Failed to save API key: {exc}") from exc


def resource_path(*parts: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root.joinpath(*parts)


def load_pet(folder: Path) -> Pet:
    manifest_path = folder / "pet.json"
    if not manifest_path.is_file():
        raise ValueError(f"Missing pet.json in {folder}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    pet_id = str(manifest.get("id") or folder.name).strip()
    display_name = str(manifest.get("displayName") or pet_id).strip()
    description = str(manifest.get("description") or "").strip()
    spritesheet_name = str(manifest.get("spritesheetPath") or "spritesheet.webp").strip()
    spritesheet = folder / spritesheet_name
    if not spritesheet.is_file():
        raise ValueError(f"Missing spritesheet file: {spritesheet}")

    with Image.open(spritesheet) as image:
        if image.size != (CELL_WIDTH * 8, CELL_HEIGHT * 9):
            raise ValueError(
                f"Spritesheet must be 1536x1872, got {image.width}x{image.height}"
            )

    return Pet(pet_id, display_name, description, folder, spritesheet)


def list_installed_pets() -> list[Pet]:
    pets: list[Pet] = []
    for folder in sorted(installed_pets_dir().iterdir()):
        if not folder.is_dir():
            continue
        try:
            pets.append(load_pet(folder))
        except Exception:
            continue
    return pets


def find_pet_folder(root: Path) -> Path:
    direct = root / "pet.json"
    if direct.is_file():
        return root
    matches = [path.parent for path in root.rglob("pet.json")]
    if not matches:
        raise ValueError("Zip does not contain pet.json")
    matches.sort(key=lambda path: len(path.parts))
    return matches[0]


def copy_folder_contents(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        target = destination / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)


def install_pet_zip(zip_path: Path) -> Pet:
    if not zip_path.is_file():
        raise ValueError(f"Zip not found: {zip_path}")
    with tempfile.TemporaryDirectory(prefix="hatch-pet-install-") as temp_name:
        temp_dir = Path(temp_name)
        with zipfile.ZipFile(zip_path) as archive:
            for info in archive.infolist():
                target = (temp_dir / info.filename).resolve()
                if temp_dir.resolve() not in target.parents and target != temp_dir.resolve():
                    raise ValueError(f"Unsafe zip entry: {info.filename}")
            archive.extractall(temp_dir)
        pet_source = find_pet_folder(temp_dir)
        pet = load_pet(pet_source)
        destination = installed_pets_dir() / pet.pet_id
        copy_folder_contents(pet_source, destination)
        return load_pet(destination)


def frame_image(sheet: Image.Image, row: int, column: int) -> Image.Image:
    left = column * CELL_WIDTH
    top = row * CELL_HEIGHT
    return sheet.crop((left, top, left + CELL_WIDTH, top + CELL_HEIGHT))


def polish_scaled_image(image: Image.Image) -> Image.Image:
    image = ImageEnhance.Sharpness(image).enhance(1.8)
    image = ImageEnhance.Contrast(image).enhance(1.06)
    image = image.filter(ImageFilter.UnsharpMask(radius=0.6, percent=120, threshold=3))
    pixels = image.load()
    for y in range(image.height):
        for x in range(image.width):
            red, green, blue, alpha = pixels[x, y]
            if alpha == 0:
                continue

            # Tk's transparent-color window blends semi-transparent sprite edges
            # against the magenta key color, which creates a purple fringe.
            # Force a crisp binary edge before handing the image to Tk.
            if alpha < 170:
                pixels[x, y] = (0, 0, 0, 0)
                continue

            # Remove any existing magenta/purple spill from antialiased edges.
            if red > 120 and blue > 120 and green < 120:
                neutral = max(red, green, blue)
                pixels[x, y] = (neutral, neutral, neutral, 255)
            else:
                pixels[x, y] = (red, green, blue, 255)
    return image


class EmojiStickerManager:
    def __init__(self, root: Tk, settings: dict):
        self.root = root
        self.settings = settings
        self.stickers: list[Toplevel] = []
        self.images: list[ImageTk.PhotoImage] = []
        self.running = False

    def start(self) -> None:
        self.running = bool(self.settings.get("emoji_mode_enabled"))
        if self.running:
            self.schedule_next()

    def schedule_next(self) -> None:
        if not self.running:
            return
        delay = random.randint(20_000, 45_000)
        self.root.after(delay, self.drop_random_sticker)

    def load_emoji_images(self) -> list[Image.Image]:
        emoji_dir = resource_path("assets", "emoji")
        images = []
        for path in sorted(emoji_dir.glob("*.png")):
            try:
                images.append(Image.open(path).convert("RGBA"))
            except Exception as exc:
                log(f"Failed to load emoji asset {path}: {exc}")
        return images

    def drop_random_sticker(self) -> None:
        if not self.running:
            return
        if len(self.stickers) >= 12:
            self.schedule_next()
            return
        images = self.load_emoji_images()
        if not images:
            self.schedule_next()
            return
        image = random.choice(images).resize((48, 48), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(image)
        self.images.append(photo)

        sticker = Toplevel(self.root)
        sticker.overrideredirect(True)
        sticker.attributes("-topmost", True)
        sticker.configure(bg="magenta")
        sticker.wm_attributes("-transparentcolor", "magenta")
        max_x = max(1, sticker.winfo_screenwidth() - 64)
        max_y = max(1, sticker.winfo_screenheight() - 96)
        sticker.geometry(f"+{random.randint(0, max_x)}+{random.randint(0, max_y)}")

        from tkinter import Label

        label = Label(sticker, image=photo, bg="magenta", bd=0)
        label.pack()
        label.bind("<Button-3>", lambda _event, win=sticker: self.remove_sticker(win))
        self.stickers.append(sticker)
        self.schedule_next()

    def remove_sticker(self, sticker: Toplevel) -> None:
        if sticker in self.stickers:
            self.stickers.remove(sticker)
        sticker.destroy()

    def clear(self) -> None:
        for sticker in list(self.stickers):
            sticker.destroy()
        self.stickers.clear()
        self.images.clear()

    def set_enabled(self, value: bool) -> None:
        self.running = value
        if value:
            self.drop_random_sticker()
        else:
            self.clear()


class SettingsWindow:
    def __init__(self, root: Tk, settings: dict, on_save):
        self.root = root
        self.settings = settings
        self.on_save = on_save
        self.window = Toplevel(root)
        self.window.title("Hatch Pet Runner Settings")
        self.window.geometry("520x520")
        self.window.minsize(520, 520)

        self.wander_enabled = BooleanVar(value=bool(settings.get("wander_enabled")))
        self.emoji_enabled = BooleanVar(value=bool(settings.get("emoji_mode_enabled")))
        self.provider_mode = StringVar(value=str(settings.get("provider_mode", "command")))
        self.api_base_url = StringVar(value=str(settings.get("api_base_url", "")))
        self.api_model = StringVar(value=str(settings.get("api_model", "")))
        self.api_system_prompt = StringVar(value=str(settings.get("api_system_prompt", "")))
        self.api_key = StringVar(value=get_api_key())
        self.command_template = StringVar(value=str(settings.get("command_template", "")))
        self.command_workdir = StringVar(value=str(settings.get("command_workdir", "")))
        self.command_timeout = IntVar(value=int(settings.get("command_timeout", 60)))

        self._build()

    def _build(self) -> None:
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Checkbutton(frame, text="Enable desktop wandering", variable=self.wander_enabled).pack(
            anchor="w"
        )
        ttk.Checkbutton(
            frame,
            text="Enable simulated emoji stickers (use carefully)",
            variable=self.emoji_enabled,
        ).pack(anchor="w", pady=(0, 8))

        provider = LabelFrame(frame, text="Chat Provider", padx=8, pady=8)
        provider.pack(fill="x", pady=8)
        ttk.Radiobutton(
            provider,
            text="Local command bridge",
            variable=self.provider_mode,
            value="command",
        ).pack(anchor="w")
        ttk.Radiobutton(
            provider,
            text="OpenAI-compatible API",
            variable=self.provider_mode,
            value="api",
        ).pack(anchor="w")

        command = LabelFrame(frame, text="Local Command Bridge", padx=8, pady=8)
        command.pack(fill="x", pady=8)
        ttk.Label(command, text="Command template ({prompt} is replaced):").pack(anchor="w")
        ttk.Entry(command, textvariable=self.command_template).pack(fill="x")
        ttk.Label(command, text="Working directory (optional):").pack(anchor="w", pady=(6, 0))
        ttk.Entry(command, textvariable=self.command_workdir).pack(fill="x")
        ttk.Label(command, text="Timeout seconds:").pack(anchor="w", pady=(6, 0))
        ttk.Spinbox(command, from_=5, to=600, textvariable=self.command_timeout, width=8).pack(
            anchor="w"
        )
        quick = ttk.Frame(command)
        quick.pack(fill="x", pady=(6, 0))
        ttk.Button(
            quick,
            text="Claude Code",
            command=lambda: self.command_template.set('claude -p "{prompt}" --output-format text'),
        ).pack(side="left")
        ttk.Button(
            quick,
            text="Codex",
            command=lambda: self.command_template.set('codex exec "{prompt}"'),
        ).pack(side="left", padx=6)
        ttk.Button(
            quick,
            text="Test Echo",
            command=lambda: self.command_template.set(
                'powershell -NoProfile -Command "Write-Output {prompt}"'
            ),
        ).pack(side="left")

        api = LabelFrame(frame, text="OpenAI-Compatible API", padx=8, pady=8)
        api.pack(fill="x", pady=8)
        ttk.Label(api, text="Chat completions URL:").pack(anchor="w")
        ttk.Entry(api, textvariable=self.api_base_url).pack(fill="x")
        ttk.Label(api, text="Model:").pack(anchor="w", pady=(6, 0))
        ttk.Entry(api, textvariable=self.api_model).pack(fill="x")
        ttk.Label(api, text="System prompt:").pack(anchor="w", pady=(6, 0))
        ttk.Entry(api, textvariable=self.api_system_prompt).pack(fill="x")
        ttk.Label(api, text="API key (stored with keyring):").pack(anchor="w", pady=(6, 0))
        ttk.Entry(api, textvariable=self.api_key, show="*").pack(fill="x")

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Save", command=self.save).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.window.destroy).pack(side="right", padx=8)

    def save(self) -> None:
        new_settings = dict(self.settings)
        emoji_was_off = not bool(new_settings.get("emoji_mode_enabled"))
        emoji_now_on = self.emoji_enabled.get()
        if emoji_was_off and emoji_now_on and not bool(
            new_settings.get("emoji_warning_accepted")
        ):
            if not messagebox.askyesno(
                "Use carefully",
                "Emoji sticker mode places simulated desktop stickers. It does not create files, "
                "but it can still clutter the screen. Enable it?",
                parent=self.window,
            ):
                return
            new_settings["emoji_warning_accepted"] = True

        new_settings.update(
            {
                "wander_enabled": self.wander_enabled.get(),
                "emoji_mode_enabled": emoji_now_on,
                "provider_mode": self.provider_mode.get(),
                "api_base_url": self.api_base_url.get().strip(),
                "api_model": self.api_model.get().strip(),
                "api_system_prompt": self.api_system_prompt.get().strip(),
                "command_template": self.command_template.get().strip(),
                "command_workdir": self.command_workdir.get().strip(),
                "command_timeout": int(self.command_timeout.get()),
            }
        )
        try:
            set_api_key(self.api_key.get().strip())
        except Exception as exc:
            messagebox.showerror("Settings", str(exc), parent=self.window)
            return
        self.on_save(new_settings)
        self.window.destroy()


class ChatWindow:
    def __init__(self, root: Tk, settings_provider):
        self.root = root
        self.settings_provider = settings_provider
        self.window = Toplevel(root)
        self.window.title("Pet Chat")
        self.window.geometry("560x440")
        self.window.minsize(420, 320)
        self._build()

    def _build(self) -> None:
        frame = ttk.Frame(self.window, padding=8)
        frame.pack(fill="both", expand=True)
        self.history = Text(frame, wrap="word", height=16, state="disabled")
        self.history.pack(fill="both", expand=True)
        bottom = ttk.Frame(frame)
        bottom.pack(fill="x", pady=(8, 0))
        self.input = Text(bottom, height=3, wrap="word")
        self.input.pack(side="left", fill="x", expand=True)
        ttk.Button(bottom, text="Send", command=self.send).pack(side="left", padx=(8, 0))
        self.status = StringVar(value="Ready")
        ttk.Label(frame, textvariable=self.status).pack(anchor="w", pady=(4, 0))
        self.input.bind("<Control-Return>", lambda _event: self.send())

    def append(self, speaker: str, text: str) -> None:
        self.history.configure(state="normal")
        self.history.insert(END, f"{speaker}: {text.strip()}\n\n")
        self.history.see(END)
        self.history.configure(state="disabled")

    def send(self):
        prompt = self.input.get("1.0", END).strip()
        if not prompt:
            return "break"
        self.input.delete("1.0", END)
        self.append("You", prompt)
        self.status.set("Thinking...")
        threading.Thread(target=self._send_worker, args=(prompt,), daemon=True).start()
        return "break"

    def _send_worker(self, prompt: str) -> None:
        try:
            settings = self.settings_provider()
            if settings.get("provider_mode") == "api":
                reply = call_openai_compatible(prompt, settings)
            else:
                reply = call_command_bridge(prompt, settings)
        except Exception as exc:
            reply = f"Error: {exc}"
        self.root.after(0, lambda: self._finish(reply))

    def _finish(self, reply: str) -> None:
        self.append("Pet", reply)
        self.status.set("Ready")


def call_command_bridge(prompt: str, settings: dict) -> str:
    template = str(settings.get("command_template") or "").strip()
    if "{prompt}" not in template:
        raise ValueError("Command template must contain {prompt}")
    command = template.replace("{prompt}", prompt.replace('"', '\\"'))
    timeout = int(settings.get("command_timeout", 60))
    workdir = str(settings.get("command_workdir") or "").strip() or None
    completed = subprocess.run(
        command,
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        shell=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    output = (completed.stdout or "").strip()
    error = (completed.stderr or "").strip()
    if completed.returncode != 0:
        raise RuntimeError(error or f"Command exited with {completed.returncode}")
    return output or "(no output)"


def call_openai_compatible(prompt: str, settings: dict) -> str:
    api_key = get_api_key()
    if not api_key:
        raise ValueError("API key is not configured")
    url = str(settings.get("api_base_url") or "").strip()
    model = str(settings.get("api_model") or "").strip()
    if not url or not model:
        raise ValueError("API URL and model are required")
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": str(settings.get("api_system_prompt", ""))},
            {"role": "user", "content": prompt},
        ],
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(exc.read().decode("utf-8", errors="replace")) from exc
    choices = data.get("choices") or []
    if not choices:
        return json.dumps(data, ensure_ascii=False)
    message = choices[0].get("message") or {}
    return str(message.get("content") or "").strip() or json.dumps(data, ensure_ascii=False)


class PetWindow:
    def __init__(self, root: Tk, pet: Pet, settings: dict, save_settings_callback, sticker_manager):
        self.root = root
        self.pet = pet
        self.settings = settings
        self.save_settings_callback = save_settings_callback
        self.sticker_manager = sticker_manager
        self.window = Toplevel(root)
        self.window.title(pet.display_name)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg="magenta")
        self.window.wm_attributes("-transparentcolor", "magenta")
        self.window.geometry("+120+120")

        self.sheet = Image.open(pet.spritesheet).convert("RGBA")
        self.state_index = 0
        self.frame_index = 0
        self.base_scale = 0.5
        self.hover_scale = 0.58
        self.hover_delay_multiplier = 2.0
        self.scale = self.base_scale
        self.drag_start: tuple[int, int] | None = None
        self.is_hovering = False
        self.is_dragging = False
        self.is_wandering = False
        self.wander_target: tuple[int, int] | None = None
        self.wander_paused_until = 0.0
        self.tk_image: ImageTk.PhotoImage | None = None

        self.label = None
        self._build_label()
        self._build_menu()
        self._bind_events()
        self.animate()
        self.schedule_wander()

    def _build_label(self) -> None:
        from tkinter import Label

        self.label = Label(self.window, bd=0, bg="magenta")
        self.label.pack()

    def _build_menu(self) -> None:
        self.menu = Menu(self.window, tearoff=0)
        for index, (state, _, _) in enumerate(ROWS):
            self.menu.add_command(
                label=state,
                command=lambda value=index: self.set_state(value),
            )
        self.menu.add_separator()
        self.menu.add_command(label="Chat", command=self.open_chat)
        self.menu.add_command(label="Settings", command=self.open_settings)
        self.menu.add_separator()
        self.menu.add_command(label="Toggle Wandering", command=self.toggle_wandering)
        self.menu.add_command(label="Toggle Emoji Stickers", command=self.toggle_emoji_mode)
        self.menu.add_command(label="Drop Emoji Now", command=self.sticker_manager.drop_random_sticker)
        self.menu.add_command(label="Clear Emoji Stickers", command=self.sticker_manager.clear)
        self.menu.add_separator()
        self.menu.add_command(label="Smaller", command=lambda: self.change_scale(-0.1))
        self.menu.add_command(label="Larger", command=lambda: self.change_scale(0.1))
        self.menu.add_separator()
        self.menu.add_command(label="Quit", command=self.window.destroy)

    def _bind_events(self) -> None:
        self.window.bind("<ButtonPress-1>", self.start_drag)
        self.window.bind("<B1-Motion>", self.drag)
        self.window.bind("<ButtonRelease-1>", self.stop_drag)
        self.window.bind("<Enter>", self.hover_start)
        self.window.bind("<Leave>", self.hover_end)
        self.window.bind("<Button-3>", self.show_menu)
        self.window.bind("<Double-Button-1>", lambda _event: self.open_chat())

    def start_drag(self, event) -> None:
        self.drag_start = (event.x_root, event.y_root)
        self.is_dragging = True
        self.is_wandering = False
        self.wander_target = None
        self.pause_wandering(4_000)

    def drag(self, event) -> None:
        if self.drag_start is None:
            return
        old_x, old_y = self.drag_start
        dx = event.x_root - old_x
        dy = event.y_root - old_y
        if dx > 1:
            self.set_state(1)
        elif dx < -1:
            self.set_state(2)
        x = self.window.winfo_x() + dx
        y = self.window.winfo_y() + dy
        self.window.geometry(f"+{x}+{y}")
        self.drag_start = (event.x_root, event.y_root)

    def stop_drag(self, _event) -> None:
        self.drag_start = None
        self.is_dragging = False
        self.pause_wandering(2_000)
        self.set_state(8 if self.is_hovering else 0)

    def hover_start(self, _event) -> None:
        self.is_hovering = True
        self.scale = self.hover_scale
        if not self.is_dragging:
            self.set_state(8)

    def hover_end(self, _event) -> None:
        self.is_hovering = False
        self.scale = self.base_scale
        if not self.is_dragging:
            self.set_state(0)

    def show_menu(self, event) -> None:
        self.menu.tk_popup(event.x_root, event.y_root)

    def open_chat(self) -> None:
        ChatWindow(self.root, lambda: self.settings)

    def open_settings(self) -> None:
        SettingsWindow(self.root, self.settings, self.apply_settings)

    def apply_settings(self, settings: dict) -> None:
        self.settings.clear()
        self.settings.update(settings)
        self.save_settings_callback(settings)
        self.sticker_manager.settings = self.settings
        self.sticker_manager.set_enabled(bool(self.settings.get("emoji_mode_enabled")))

    def toggle_wandering(self) -> None:
        self.settings["wander_enabled"] = not bool(self.settings.get("wander_enabled"))
        self.save_settings_callback(self.settings)
        if not self.settings["wander_enabled"]:
            self.is_wandering = False
            self.wander_target = None
            self.set_state(0)

    def toggle_emoji_mode(self) -> None:
        if not bool(self.settings.get("emoji_mode_enabled")) and not bool(
            self.settings.get("emoji_warning_accepted")
        ):
            if not messagebox.askyesno(
                "Use carefully",
                "Emoji sticker mode places simulated desktop stickers. It does not create files, "
                "but it can still clutter the screen. Enable it?",
                parent=self.window,
            ):
                return
            self.settings["emoji_warning_accepted"] = True
        self.settings["emoji_mode_enabled"] = not bool(self.settings.get("emoji_mode_enabled"))
        self.save_settings_callback(self.settings)
        self.sticker_manager.set_enabled(bool(self.settings.get("emoji_mode_enabled")))

    def set_state(self, index: int) -> None:
        if self.state_index == index:
            return
        self.state_index = index
        self.frame_index = 0

    def change_scale(self, delta: float) -> None:
        self.base_scale = min(3.0, max(0.25, self.base_scale + delta))
        self.hover_scale = self.base_scale * 1.16
        self.scale = self.hover_scale if self.is_hovering else self.base_scale

    def animate(self) -> None:
        state, frame_count, delay = ROWS[self.state_index]
        image = frame_image(self.sheet, self.state_index, self.frame_index)
        if self.scale != 1.0:
            size = (
                max(1, round(CELL_WIDTH * self.scale)),
                max(1, round(CELL_HEIGHT * self.scale)),
            )
            resampling = Image.Resampling.BOX if self.scale < 1 else Image.Resampling.NEAREST
            image = image.resize(size, resampling)
            image = polish_scaled_image(image)
        self.tk_image = ImageTk.PhotoImage(image)
        self.label.configure(image=self.tk_image)
        self.frame_index = (self.frame_index + 1) % frame_count
        if self.is_hovering and not self.is_dragging:
            delay = round(delay * self.hover_delay_multiplier)
        self.window.after(delay, self.animate)

    def pause_wandering(self, milliseconds: int) -> None:
        import time

        self.wander_paused_until = time.monotonic() + milliseconds / 1000

    def schedule_wander(self) -> None:
        self.window.after(random.randint(900, 1800), self.wander_step)

    def choose_wander_target(self) -> None:
        width = max(1, round(CELL_WIDTH * self.scale))
        height = max(1, round(CELL_HEIGHT * self.scale))
        max_x = max(0, self.window.winfo_screenwidth() - width)
        max_y = max(0, self.window.winfo_screenheight() - height - 40)
        self.wander_target = (random.randint(0, max_x), random.randint(0, max_y))
        self.is_wandering = True

    def wander_step(self) -> None:
        import time

        try:
            if (
                not bool(self.settings.get("wander_enabled"))
                or self.is_dragging
                or self.is_hovering
                or time.monotonic() < self.wander_paused_until
            ):
                self.is_wandering = False
                self.schedule_wander()
                return

            if self.wander_target is None or random.random() < 0.015:
                self.choose_wander_target()

            target_x, target_y = self.wander_target
            current_x = self.window.winfo_x()
            current_y = self.window.winfo_y()
            dx = target_x - current_x
            dy = target_y - current_y
            if abs(dx) < 4 and abs(dy) < 4:
                self.is_wandering = False
                self.wander_target = None
                self.set_state(0)
                self.schedule_wander()
                return

            step_x = max(-4, min(4, dx))
            step_y = max(-3, min(3, dy))
            self.window.geometry(f"+{current_x + step_x}+{current_y + step_y}")
            if step_x > 0:
                self.set_state(1)
            elif step_x < 0:
                self.set_state(2)
            else:
                self.set_state(7)
            self.window.after(80, self.wander_step)
        except Exception:
            log(traceback.format_exc())
            self.schedule_wander()


class Launcher:
    def __init__(self, auto_pet_id: str | None = None):
        self.auto_pet_id = auto_pet_id
        self.auto_started = False
        self.settings = load_settings()
        log("Starting launcher")
        self.root = Tk()
        self.root.title("Hatch Pet Runner")
        self.root.geometry("360x220")
        self.root.minsize(360, 220)
        self.root.resizable(False, False)
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(1200, lambda: self.root.attributes("-topmost", False))
        self.sticker_manager = EmojiStickerManager(self.root, self.settings)
        self._build_ui()
        self.sticker_manager.start()

    def _build_ui(self) -> None:
        from tkinter import Button, Label, Listbox

        Label(self.root, text="Installed Hatch Pets").pack(pady=(12, 4))
        self.listbox = Listbox(self.root, height=6)
        self.listbox.pack(fill="x", padx=14)
        Button(self.root, text="Run Selected", command=self.run_selected).pack(pady=(8, 2))
        Button(self.root, text="Install Pet Zip", command=self.install_zip_dialog).pack()
        Button(self.root, text="Settings", command=self.open_settings).pack(pady=(2, 0))
        self.refresh()

    def refresh(self) -> None:
        self.pets = list_installed_pets()
        log(f"Installed pets: {len(self.pets)}")
        self.listbox.delete(0, "end")
        for pet in self.pets:
            self.listbox.insert("end", f"{pet.display_name} ({pet.pet_id})")
        if self.pets and not self.listbox.curselection():
            self.listbox.selection_set(0)
        if self.pets and not self.auto_started:
            pet_to_run = self.pets[0]
            if self.auto_pet_id:
                pet_to_run = next(
                    (pet for pet in self.pets if pet.pet_id == self.auto_pet_id),
                    self.pets[0],
                )
            self.auto_started = True
            self.root.after(600, lambda pet=pet_to_run: self.open_pet(pet))

    def selected_pet(self) -> Pet | None:
        selection = self.listbox.curselection()
        if not selection:
            return None
        return self.pets[selection[0]]

    def run_selected(self) -> None:
        pet = self.selected_pet()
        if pet is None:
            messagebox.showinfo("Hatch Pet Runner", "Select a pet first.")
            return
        self.open_pet(pet)

    def open_pet(self, pet: Pet) -> None:
        PetWindow(
            self.root,
            pet,
            self.settings,
            self.apply_settings,
            self.sticker_manager,
        )

    def open_settings(self) -> None:
        SettingsWindow(self.root, self.settings, self.apply_settings)

    def apply_settings(self, settings: dict) -> None:
        self.settings.clear()
        self.settings.update(settings)
        save_settings(self.settings)
        self.sticker_manager.settings = self.settings
        self.sticker_manager.set_enabled(bool(self.settings.get("emoji_mode_enabled")))

    def install_zip_dialog(self) -> None:
        raw_path = filedialog.askopenfilename(
            title="Install Hatch Pet Zip",
            filetypes=[("Zip files", "*.zip"), ("All files", "*.*")],
        )
        if not raw_path:
            return
        try:
            pet = install_pet_zip(Path(raw_path))
        except Exception as exc:
            messagebox.showerror("Install failed", str(exc))
            return
        self.refresh()
        messagebox.showinfo("Installed", f"Installed {pet.display_name}.")

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    try:
        log("Process started")
        auto_pet_id = None
        if len(sys.argv) > 1:
            for raw_arg in sys.argv[1:]:
                path = Path(raw_arg)
                if path.suffix.lower() == ".zip":
                    pet = install_pet_zip(path)
                    auto_pet_id = pet.pet_id
                    log(f"Installed from argv: {pet.pet_id}")
        Launcher(auto_pet_id=auto_pet_id).run()
    except Exception:
        error = traceback.format_exc()
        log(error)
        try:
            root = Tk()
            root.withdraw()
            messagebox.showerror("Hatch Pet Runner failed", error)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
