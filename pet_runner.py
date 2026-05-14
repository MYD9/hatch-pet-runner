from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import traceback
import zipfile
from dataclasses import dataclass
from pathlib import Path
from tkinter import Tk, Toplevel, Menu, filedialog, messagebox

from PIL import Image, ImageEnhance, ImageFilter, ImageTk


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


class PetWindow:
    def __init__(self, root: Tk, pet: Pet):
        self.root = root
        self.pet = pet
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
        self.tk_image: ImageTk.PhotoImage | None = None

        self.label = None
        self._build_label()
        self._build_menu()
        self._bind_events()
        self.animate()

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
        self.window.bind("<Double-Button-1>", lambda _event: self.set_state(3))

    def start_drag(self, event) -> None:
        self.drag_start = (event.x_root, event.y_root)
        self.is_dragging = True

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

    def set_state(self, index: int) -> None:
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


class Launcher:
    def __init__(self, auto_pet_id: str | None = None):
        self.auto_pet_id = auto_pet_id
        self.auto_started = False
        log("Starting launcher")
        self.root = Tk()
        self.root.title("Hatch Pet Runner")
        self.root.geometry("360x220")
        self.root.minsize(360, 220)
        self.root.resizable(False, False)
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(1200, lambda: self.root.attributes("-topmost", False))
        self._build_ui()

    def _build_ui(self) -> None:
        from tkinter import Button, Label, Listbox

        Label(self.root, text="Installed Hatch Pets").pack(pady=(12, 4))
        self.listbox = Listbox(self.root, height=6)
        self.listbox.pack(fill="x", padx=14)
        Button(self.root, text="Run Selected", command=self.run_selected).pack(pady=(8, 2))
        Button(self.root, text="Install Pet Zip", command=self.install_zip_dialog).pack()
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
            self.root.after(600, lambda pet=pet_to_run: PetWindow(self.root, pet))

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
        PetWindow(self.root, pet)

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
