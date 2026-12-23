#!/usr/bin/env python3
"""Print release notes for a version, from upstream's ChangeLog.

Usage: tag-message.py [--markdown] <upstream_tag> <version> <deb>...

Default output is plain text for the annotated tag. --markdown prints the body
of the GitHub Release instead: no title line, wrapped lines joined, and special
characters escaped so upstream's text can't turn into formatting, @mentions or
links to this repo's issues.

The ChangeLog is read from the published debs (dh_installchangelogs ships it as
usr/share/doc/hiawatha/changelog.gz), so this needs no network access. Pass
every deb of the release: Ubuntu's debhelper leaves upstream changelogs out, so
only the Debian builds have it. The first deb with a matching entry is used. If
none has one, this warns and prints a plain message instead: cosmetic release
notes must never stop a release from being tagged.
"""

import gzip
import io
import re
import subprocess
import sys
import tarfile

CHANGELOG = "./usr/share/doc/hiawatha/changelog.gz"


def read_changelog(deb):
    tar = subprocess.run(["dpkg-deb", "--fsys-tarfile", deb],
                         capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        return gzip.decompress(tf.extractfile(CHANGELOG).read()).decode(
            "utf-8", errors="replace")


def find_entry(changelog, tag):
    """Return (changes, upstream_date) for the entry matching tag."""
    m = re.search(
        rf"^hiawatha \({re.escape(tag)}\)[^\n]*\n(.*?)^ -- [^\n]*>  ([^\n]+)$",
        changelog, re.M | re.S)
    # A malformed trailer must not make us swallow the following release too.
    if not m or re.search(r"^hiawatha \(", m.group(1), re.M):
        raise ValueError(f"no usable ChangeLog entry for {tag}")
    changes = re.sub(r"^  ", "", m.group(1), flags=re.M).strip()
    if not changes:
        raise ValueError(f"empty ChangeLog entry for {tag}")
    return changes, m.group(2).strip()


def to_markdown(changes):
    items = []
    for line in changes.splitlines():
        text = line.strip()
        if text.startswith("* ") or not items:
            items.append(text.removeprefix("* "))
        elif text:
            items[-1] += " " + text
    out = []
    for item in items:
        item = re.sub(r"([\\`*_\[\]<>~|])", r"\\\1", item)
        out.append("- " + re.sub(r"([@#])(?=\w)", r"\1<!-- -->", item))
    return "\n".join(out)


def main():
    args = sys.argv[1:]
    markdown = args[:1] == ["--markdown"]
    if markdown:
        args = args[1:]
    if len(args) < 3:
        sys.exit(f"Usage: {sys.argv[0]} [--markdown] <upstream_tag> <version> <deb>...")
    tag, version, debs = args[0], args[1], args[2:]

    if not markdown:
        print(f"Hiawatha {tag}\n")
    problems = []
    for deb in debs:
        try:
            changes, date = find_entry(read_changelog(deb), tag)
        except (OSError, KeyError, ValueError, tarfile.TarError,
                subprocess.CalledProcessError) as exc:
            problems.append(f"{deb}: {exc}")
            continue
        if markdown:
            print(f"**Upstream changes**\n\n{to_markdown(changes)}\n")
            print(f"Released upstream: {date}\n")
        else:
            print(f"Upstream changes:\n\n{changes}\n")
            print(f"Released upstream: {date}")
        break
    else:
        print("::warning title=Tag message::no upstream changes found; "
              + "; ".join(problems), file=sys.stderr)
    print(f"Package version: {version}")


if __name__ == "__main__":
    main()
