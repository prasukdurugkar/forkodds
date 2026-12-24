"""Ends a test when the program that started it is gone, however it went.

The starter holds one end of a pipe. When it ends, the system closes that end, and the test sees it.
"""

import _thread
import os
import signal
import sys
import threading
import time
from collections.abc import MutableMapping

ENDS_WITH_US = "FORKODDS_ENDS_WITH_INPUT"
"""Set for a program whose input is such a pipe."""
PATIENCE = 10
"""In seconds, to stop the agents first."""


def hold_on(environment: MutableMapping[str, str] = os.environ) -> None:
    if not environment.pop(ENDS_WITH_US, ""):
        return
    pipe = os.dup(0)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)  # Agents that this test starts get no part of the pipe.
    os.close(nothing)

    def watch() -> None:
        while os.read(pipe, 1):
            pass
        _press_ctrl_c()
        time.sleep(PATIENCE)
        os._exit(130)

    threading.Thread(target=watch, daemon=True).start()


def _press_ctrl_c() -> None:
    if sys.platform == "win32":
        _thread.interrupt_main()
    else:  # Only a real signal wakes a program that is waiting for something.
        signal.pthread_kill(threading.main_thread().ident or 0, signal.SIGINT)
