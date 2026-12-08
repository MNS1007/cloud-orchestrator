"""Let Python start gcloud on Windows.

The Cloud SDK ships gcloud as gcloud.cmd. subprocess.run(["gcloud", ...])
raises WinError 2. A command string run with shell=True resolves the .cmd file.
"""

import os
import shutil
import subprocess

_original_run = subprocess.run
_installed = False


def _windows_command(args):
    if os.name != "nt" or not isinstance(args, (list, tuple)) or not args:
        return None
    program = str(args[0])
    if os.path.splitext(program)[1].lower() in (".exe", ".cmd", ".bat"):
        return None
    found = shutil.which(program)
    if not found or not found.lower().endswith((".cmd", ".bat")):
        return None
    return subprocess.list2cmdline([found, *list(args)[1:]])


def _run(*popenargs, **kwargs):
    args = popenargs[0] if popenargs else kwargs.get("args")
    command = _windows_command(args)
    if command is None:
        return _original_run(*popenargs, **kwargs)
    if popenargs:
        popenargs = (command, *popenargs[1:])
    else:
        kwargs["args"] = command
    kwargs["shell"] = True
    return _original_run(*popenargs, **kwargs)


def install():
    global _installed
    if _installed:
        return
    subprocess.run = _run
    _installed = True


install()
