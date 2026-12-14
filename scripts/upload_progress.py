import json
import subprocess
from pathlib import Path
from typing import Callable


def wait_with_progress(
    process: subprocess.Popen,
    progress_file: Path,
    publish_progress: Callable[[dict], None],
) -> int:
    while True:
        try:
            exit_code = process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            exit_code = None
        if progress_file.exists():
            progress = progress_file.read_text(encoding="utf-8")
            publish_progress(json.loads(progress))
        if exit_code is not None:
            return exit_code
