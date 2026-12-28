import os
import subprocess
import sys
from pathlib import Path

from scripts.tests.helpers import ROOT


def run_build(cwd: Path, *args: str) -> str:
    """Run the build and keep child process temporary files in the test workspace."""
    temp = cwd / "tmp"
    temp.mkdir(exist_ok=True)
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT),
        "PYTHONUTF8": "1",
        "TMPDIR": str(temp),
        "TEMP": str(temp),
        "TMP": str(temp),
    }
    result = subprocess.run(
        [sys.executable, str(ROOT / "build.py"), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    if result.returncode:
        raise AssertionError(output)
    return output
