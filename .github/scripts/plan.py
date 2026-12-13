"""Select CI components from the PR or push diff."""

import os
import subprocess
import sys

COMPONENTS = ("web", "server", "agent")

# Public API, wire schemas and their counterparts in the clients.
CONTRACT = {
    "docs/docs/architecture/api-compat.md",
    "docs/docs/reference/api.md",
    "server/src/rp_server/schemas.py",
    "server/src/rp_server/compat.py",
    "server/src/rp_server/middleware/compat.py",
    "server/src/rp_server/signing.py",
    "agent/src/rp/client.py",
    "agent/src/rp/compat.py",
    "agent/src/rp/dash/api_client.py",
    "agent/src/rp/signature.py",
    "web/src/lib/api.ts",
    "web/src/lib/commands/types.ts",
}
ALL_PREFIXES = ("server/src/rp_server/routers/", ".github/workflows/", ".github/scripts/")


def changed_files():
    event = os.environ.get("GITHUB_EVENT_NAME")
    base, head = os.environ.get("BASE_SHA"), os.environ.get("HEAD_SHA")
    if event not in ("pull_request", "push") or not (base and base.strip("0") and head):
        return []
    dots = "..." if event == "pull_request" else ".."
    try:
        diff = subprocess.check_output(
            ["git", "diff", "--no-renames", "--name-only", "-z", f"{base}{dots}{head}", "--"]
        )
    except subprocess.CalledProcessError:
        print("Could not read the diff; running all components", file=sys.stderr)
        return []
    return [os.fsdecode(path) for path in diff.split(b"\0") if path]


def select(paths):
    if not paths:
        return set(COMPONENTS)
    selected = set()
    for path in paths:
        if path in CONTRACT or path.startswith(ALL_PREFIXES):
            return set(COMPONENTS)
        root = path.split("/", 1)[0]
        if root in COMPONENTS:
            selected.add(root)
        elif path == "scripts/build_dashboard.sh":
            selected.add("web")
        elif root != "docs":
            # Unmapped root scripts, packaging, config, etc. may affect any component.
            return set(COMPONENTS)
    return selected


def main():
    paths = changed_files()
    selected = select(paths)
    print("Component CI: " + (", ".join(c for c in COMPONENTS if c in selected) or "none"))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        for component in COMPONENTS:
            print(f"{component}={str(component in selected).lower()}", file=out)


if __name__ == "__main__":
    main()
