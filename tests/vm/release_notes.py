"""Print the release notes of the version in package/manifest, from CHANGELOG.md.

  release_notes.py [<previous release tag>]

A section of CHANGELOG.md, newest first:

  ## 1.2.3-1
  App 1.2.3 ([upstream release notes](https://...)).
  ### Features / ### Fixes / ### Core / ### CI/CD   (only those with entries)
  - One change, in one sentence. ([abc1234](https://github.com/<repo>/commit/abc1234))

Stops with an error when the section is missing, empty or not in this form.
"""
import os
import pathlib
import re
import subprocess
import sys

KINDS = ["Features", "Fixes", "Core", "CI/CD"]
manifest = pathlib.Path("package/manifest").read_text(encoding="utf-8")
get = lambda key: (re.search(rf"(?m)^{key}=(.*)$", manifest) or ["", ""])[1].strip()
version, repo = get("version"), os.environ["GITHUB_REPOSITORY"]
url = f"https://github.com/{repo}"
file = pathlib.Path("CHANGELOG.md")
section = file.exists() and re.search(rf"(?ms)^## {re.escape(version)}\n(.*?)(?=^## |\Z)", file.read_text(encoding="utf-8"))
if not section:
    sys.exit(f"CHANGELOG.md has no section '## {version}'.")
body = section[1].strip()

errors = []
kinds = re.findall(r"(?m)^### (.*)$", body)
if not kinds or kinds != [k for k in KINDS if k in kinds]:
    errors.append(f"sections must be some of {', '.join(KINDS)}, in this order: {kinds}")
for block in re.split(r"(?m)^### ", body)[1:]:
    name, _, entries = block.partition("\n")
    if not re.search(r"(?m)^- ", entries):
        errors.append(f"'{name}' is empty: remove it")
for line in re.split(r"(?m)^### .*$", body, maxsplit=1)[-1].splitlines():
    if not line.strip() or line.startswith("### "):
        continue
    commits = re.findall(r"\[([0-9a-f]{7,40})\]\(" + re.escape(url) + r"/commit/\1\)", line)
    if not line.startswith("- ") or not commits or not line.endswith(")"):
        errors.append(f"not '- change ([commit](link))': {line}")
    for c in commits:
        if subprocess.run(["git", "merge-base", "--is-ancestor", c, "HEAD"], capture_output=True).returncode:
            errors.append(f"commit {c} is not in this version")
if errors:
    sys.exit(f"CHANGELOG.md, {version}:\n  " + "\n  ".join(errors))

previous = sys.argv[1] if len(sys.argv) > 1 else ""
print(body)
print(f"\nRequires FygoOS {get('os_min_version')} or later.")
if previous:
    print(f"\n**Full changelog**: [{previous}...v{version}]({url}/compare/{previous}...v{version})")
