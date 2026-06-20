import shutil
from pathlib import Path
from datetime import datetime


class FileOrganizer:
    def __init__(self):
        self.history = []

    def get_category(self, file, ext_map):
        ext = file.suffix.lower().strip()
        return ext_map.get(ext, "Others")

    def organize(self, folder, ext_map):
        folder = Path(folder)
        files = [f for f in folder.iterdir() if f.is_file()]

        if not files:
            return {}

        stats = {}
        batch = []

        for file in files:
            cat = self.get_category(file, ext_map)

            dest_dir = folder / cat
            dest_dir.mkdir(exist_ok=True)

            dest = dest_dir / file.name
            if dest.exists():
                stamp = datetime.now().strftime("%H%M%S")
                dest = dest_dir / f"{file.stem}_{stamp}{file.suffix}"

            shutil.move(str(file), str(dest))
            batch.append((dest, file))
            stats[cat] = stats.get(cat, 0) + 1

        self.history.append(batch)
        return stats

    def sort_folders(self, folder):
        folder = Path(folder)
        dest_root = folder / "Folders"
        dest_root.mkdir(exist_ok=True)

        subfolders = [
            f for f in folder.iterdir()
            if f.is_dir() and f.name != "Folders"
        ]

        if not subfolders:
            return 0

        batch = []
        subfolders.sort(key=lambda x: x.name.lower())

        for folder_item in subfolders:
            dest = dest_root / folder_item.name
            if dest.exists():
                stamp = datetime.now().strftime("%H%M%S")
                dest = dest_root / f"{folder_item.name}_{stamp}"

            shutil.move(str(folder_item), str(dest))
            batch.append((dest, folder_item))

        self.history.append(batch)
        return len(batch)

    def undo(self):
        if not self.history:
            return False

        batch = self.history.pop()
        touched_dirs = set()

        for new_path, old_path in reversed(batch):
            try:
                if new_path.exists():
                    old_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(new_path), str(old_path))
                    touched_dirs.add(new_path.parent)
            except Exception as e:
                print("Undo error:", e)

        # Clean up any category folders that are now empty
        for d in touched_dirs:
            try:
                if d.exists() and d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
            except Exception as e:
                print("Cleanup error:", e)

        return True

    def can_undo(self):
        return len(self.history) > 0
