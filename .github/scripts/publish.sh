#!/bin/bash
# Add freshly built debs to the APT repo in a gh-pages checkout, and sign it.
# Usage: publish.sh <gh-pages checkout> <armored public key> <deb>...
# Env:   GPG_PRIVATE_KEY (armored, no passphrase), GITHUB_REPOSITORY
#
# Only touches the checkout. The caller verifies the result before pushing, so
# a failed or half-finished publish never goes live, and since nothing records
# it as done, the next run simply tries again.
set -euo pipefail

PAGES=$1 PUBKEY=$2; shift 2
REPO="$PAGES/repo"
TARGETS=.github/targets.json

GNUPGHOME=$(mktemp -d); export GNUPGHOME
trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT
gpg --batch --quiet --import <<< "$GPG_PRIVATE_KEY"
unset GPG_PRIVATE_KEY
# Sign with the key users were told to trust, not just whatever was imported.
FPR=$(gpg --batch --show-keys --with-colons "$PUBKEY" | awk -F: '$1=="fpr"{print $10; exit}')
if ! gpg --batch --list-secret-keys "$FPR" >/dev/null 2>&1; then
  echo "::error::GPG_PRIVATE_KEY does not match $PUBKEY ($FPR)"; exit 1
fi

# Don't add Origin/Label/Suite here: apt treats a change in those as suspicious
# and makes every existing user confirm it before "apt update" works again.
mkdir -p "$REPO/conf"
jq -r --arg desc "$GITHUB_REPOSITORY" --arg fpr "$FPR" '
  (.arches | join(" ")) as $arches | .targets[] |
  "Description: \($desc)\nCodename: \(.codename)\nArchitectures: \($arches)\nComponents: main\nSignWith: \($fpr)\n"
' "$TARGETS" > "$REPO/conf/distributions"

# Retired distros: reprepro refuses to run while its database still knows a
# codename that is gone from the config, so drop those first, files included.
reprepro -b "$REPO" --delete clearvanished
for dist in "$REPO"/dists/*/; do
  name=$(basename "$dist")
  if [ -d "$dist" ] && ! jq -e --arg c "$name" 'any(.targets[]; .codename == $c)' "$TARGETS" >/dev/null; then
    echo "Retiring $name"
    rm -r "${dist:?}"
  fi
done

for deb in "$@"; do
  version=$(dpkg-deb -f "$deb" Version)
  codename=$(jq -r --arg v "$version" '.targets[] | . as $t | select($v | endswith($t.suffix)) | .codename' "$TARGETS")
  if [ -z "$codename" ]; then
    echo "::error::$deb: no target in $TARGETS has the suffix of version $version"; exit 1
  fi
  echo "Adding $(basename "$deb") to $codename"
  reprepro -b "$REPO" --export=silent-never includedeb "$codename" "$deb"
done
reprepro -b "$REPO" export
