from __future__ import annotations

import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).with_name("frontend_assignment_feedback.test.js")


def test_assignment_feedback_and_open_detail_refresh_in_javascript() -> None:
    result = subprocess.run(
        ["node", str(SCRIPT)],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "assignment modal feedback behavior ok" in result.stdout
