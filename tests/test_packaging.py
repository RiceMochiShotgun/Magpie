import subprocess
import sys
from pathlib import Path

CHECK = Path(__file__).parent.parent / "packaging/check_app.py"


def test_the_check_of_the_installers_still_works() -> None:
    """Otherwise it would only fail once a release is being built."""
    command = [sys.executable, str(CHECK), "--source"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
