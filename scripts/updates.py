"""Report candidate upgrades without granting a scheduled job write access."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from packaging.version import Version


def report():
    workflows = "\n".join(path.read_text() for path in Path(".github/workflows").glob("*.yml"))
    requirements = "\n".join(path.read_text() for path in Path(".").glob("requirements*.txt"))
    pins = set(re.findall(r"([\w.-]+)==([\w.]+)", workflows + "\n" + requirements))
    for package, current in sorted(pins):
        data = subprocess.check_output(
            [sys.executable, "-m", "pip", "index", "versions", package, "--json"], text=True
        )
        latest = json.loads(data)["latest"]
        if Version(latest) > Version(current):
            yield f"{package} {current} → {latest}"
    actions = set(re.findall(r"uses: (actions/[\w-]+)@[a-f0-9]{40} # (v[\d.]+)", workflows))
    for action, current in sorted(actions):
        latest = subprocess.check_output(
            ["gh", "api", f"repos/{action}/releases/latest", "--jq", ".tag_name"], text=True
        ).strip()
        if Version(latest) > Version(current):
            yield f"{action} {current} → {latest}"


if __name__ == "__main__":
    changes = list(report())
    summary = "## Dependency review\n\n" + "\n".join(f"- {line}" for line in changes or ["Pins current"])
    print(summary)
    if changes:
        print("::warning::Dependency updates available. See the job summary.")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            print(summary, file=out)
