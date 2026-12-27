import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def has_pygame_ce():
    try:
        import pygame
    except ImportError:
        return False
    return getattr(pygame, "IS_CE", False)


if __name__ == "__main__":
    if has_pygame_ce():
        from tenthousand.app import main
        main()
    else:
        # Started with another Python: hand over to the project's own one.
        own = Path(__file__).resolve().parent / ".venv" / "Scripts" / "python.exe"
        if own.exists() and Path(sys.prefix).resolve() != own.parent.parent:
            sys.exit(subprocess.call([str(own), str(Path(__file__).resolve()), *sys.argv[1:]]))
        sys.exit("This game needs pygame-ce, not the original pygame. In a virtual environment, run:\n"
                 "  python -m pip install pygame-ce")
