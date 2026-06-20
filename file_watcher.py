import threading
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler


class _Handler(FileSystemEventHandler):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def on_created(self, event):
        if not event.is_directory:
            self.callback(event.src_path)


class FolderWatcher:
    def __init__(self):
        self._observer = None
        self._watching  = False

    def start(self, folder: str, on_new_file):
        """Start watching folder. on_new_file(path) called for every new file."""
        if self._watching:
            self.stop()

        self._observer = Observer()
        self._observer.schedule(_Handler(on_new_file), folder, recursive=False)
        self._observer.start()
        self._watching = True

    def stop(self):
        if self._observer:
            try:
                self._observer.stop()
                self._observer.join(timeout=2)
            except Exception:
                pass
        self._watching = False
        self._observer = None

    @property
    def is_watching(self):
        return self._watching
