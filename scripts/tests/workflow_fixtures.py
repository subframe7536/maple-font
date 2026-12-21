import os
import shutil
import unittest
from pathlib import Path


def require_bash() -> str:
    # The Windows system bash.exe launches WSL, which cannot use Windows paths.
    if os.name == "nt" and (git := shutil.which("git")):
        git_bin = Path(git).resolve().parent.parent / "bin"
        if bash := shutil.which("bash", path=str(git_bin)):
            return bash
    if bash := shutil.which("bash"):
        path = Path(bash).absolute()
        if os.name == "nt" and path.parent.name.lower() in {"system32", "windowsapps"}:
            raise unittest.SkipTest("requires native Bash on Windows")
        return str(path)
    raise unittest.SkipTest("requires bash")
