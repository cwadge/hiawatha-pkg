#!/usr/bin/env python3
"""Compare our packaging with upstream's own Debian packaging.

Usage: upstream-drift.py <upstream git repo> <new tag> [<previous tag>]

Prints a Markdown report, or nothing if there is nothing to look at:
  * gaps: build options, build dependencies and package dependencies that
    upstream's Debian package (extra/) has and ours lacks, as of <new tag>
  * changes: what upstream changed in its packaging files and build options
    between the two tags

Informational only. We deliberately don't copy upstream's settings blindly.
"""

import re
import subprocess
import sys

BUILD_SCRIPT = "extra/make_debian_package"
CONTROL = "extra/debian/control"
WATCHED = ["extra/debian", BUILD_SCRIPT, "extra/logrotate.in"]
# In upstream's lists, but covered by build-essential or debhelper-compat.
IMPLIED = {"make", "gcc", "libc6-dev", "dpkg-dev", "fakeroot", "debhelper"}
MAX_DIFF = 50000  # GitHub caps an issue body at 65536 characters


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True,
                          capture_output=True, text=True, errors="replace").stdout


def show(repo, tag, path):
    try:
        return git(repo, "show", f"{tag}:{path}")
    except subprocess.CalledProcessError:
        return ""


def options(cmake):
    """{name: enabled by default} for every option() in CMakeLists.txt."""
    found = re.findall(r'^\s*option\((\w+)\s+"[^"]*"\s+(\w+)\)', cmake, re.M)
    return {name: is_on(value) for name, value in found}


def flags(text):
    """{name: enabled} for every -DENABLE_x=/-DUSE_x= argument."""
    found = re.findall(r"-D((?:ENABLE|USE)_\w+)=(\w+)", text)
    return {name: is_on(value) for name, value in found}


def is_on(value):
    return value.upper() in ("ON", "YES", "TRUE", "1")


def onoff(value):
    return "on" if value else "off"


def packages(control, *fields):
    """Package names in the given control fields, without versions/substvars."""
    names = set()
    for field in fields:
        m = re.search(rf"^{field}:(.*(?:\n[ \t].*)*)", control, re.M)
        for item in re.split(r"[,|]", m.group(1) if m else ""):
            name = re.match(r"\s*([a-z0-9][a-z0-9.+-]+)", item)
            if name:
                names.add(name.group(1))
    return names


def gaps(repo, tag):
    script = show(repo, tag, BUILD_SCRIPT)
    control = show(repo, tag, CONTROL)
    theirs = flags(script)
    if not theirs or not packages(control, "Build-Depends"):
        return [f"Can't read upstream's settings from `{BUILD_SCRIPT}` and `{CONTROL}` "
                "any more. Did they move? Until upstream-drift.py is updated, "
                "it can't detect gaps."]
    with open("debian/rules", encoding="utf-8") as fh:
        ours = flags(fh.read())
    with open("debian/control", encoding="utf-8") as fh:
        our_control = fh.read()

    out = []
    defaults = options(show(repo, tag, "CMakeLists.txt"))
    for name in sorted(theirs.keys() | ours.keys()):
        if name not in defaults:
            out.append(f"Build option `{name}` no longer exists upstream")
            continue
        a, b = theirs.get(name, defaults[name]), ours.get(name, defaults[name])
        if a != b:
            out.append(f"Build option `{name}`: upstream's package has it "
                       f"**{onoff(a)}**, ours **{onoff(b)}**")

    m = re.search(r'^packages="([^"]*)"', script, re.M)
    build = packages(control, "Build-Depends") | set(m.group(1).split() if m else ())
    for name in sorted(build - IMPLIED - packages(our_control, "Build-Depends")):
        out.append(f"Build dependency `{name}` is missing from ours")
    for name in sorted(packages(control, "Depends")
                       - packages(our_control, "Depends", "Recommends")):
        out.append(f"Package dependency `{name}` is missing from ours")
    return out


def changes(repo, old, new):
    out = []
    before, after = (options(show(repo, t, "CMakeLists.txt")) for t in (old, new))
    for name in sorted(before.keys() | after.keys()):
        a, b = before.get(name), after.get(name)
        if a is None:
            out.append(f"New build option `{name}` (default {onoff(b)})")
        elif b is None:
            out.append(f"Build option `{name}` was removed")
        elif a != b:
            out.append(f"Build option `{name}` now defaults to {onoff(b)}")
    return out, git(repo, "diff", "--no-color", old, new, "--", *WATCHED).strip()


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(f"Usage: {sys.argv[0]} <upstream git repo> <new tag> [<previous tag>]")
    repo, new = sys.argv[1:3]
    old = sys.argv[3] if len(sys.argv) == 4 else ""
    git(repo, "rev-parse", "--verify", f"{new}^{{commit}}")  # fail loudly if absent

    found = gaps(repo, new)
    changed, diff = changes(repo, old, new) if old else ([], "")
    if not (found or changed or diff):
        return

    if found:
        print("### Gaps between upstream's Debian package and ours\n")
        print("\n".join(f"- {line}" for line in found) + "\n")
    if changed or diff:
        print(f"### What upstream changed in its packaging, {old} to {new}\n")
        if changed:
            print("\n".join(f"- {line}" for line in changed) + "\n")
        if diff:
            if len(diff) > MAX_DIFF:
                diff = diff[:MAX_DIFF] + "\n[diff truncated]"
            print(f"~~~~~~~~diff\n{diff}\n~~~~~~~~\n")
    print("The release itself was not held back. If something here should be in "
          "our package, change `debian/`, bump the revision in `debian/changelog` "
          "and push. Otherwise just close this issue.")


if __name__ == "__main__":
    main()
