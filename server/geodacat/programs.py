"""How GeoDaCat starts the programs that work for it."""

import os
import subprocess
import sys
import threading
import time

if sys.platform == "win32":
    QUIET = subprocess.CREATE_NO_WINDOW
    # Scanning must not slow down what the user is doing.
    BEHIND = QUIET | subprocess.BELOW_NORMAL_PRIORITY_CLASS
else:
    QUIET = BEHIND = 0


def step_back(is_behind: bool = True) -> None:
    """To be called by a helper itself. On Windows whoever starts it has said so already."""
    if sys.platform != "win32":
        if is_behind:
            os.nice(5)
        end_with_parent()


def end_with_parent() -> None:
    """Linux lets helpers live on when the server was ended by force. A helper that waits for work
    notices by itself; this one is for those in the middle of a long file."""
    parent = os.getppid()

    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(2)
        os._exit(1)

    threading.Thread(target=watch, name="watch-server", daemon=True).start()
