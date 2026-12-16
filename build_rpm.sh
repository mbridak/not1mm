#!/usr/bin/env bash
#
# Build the self-contained not1mm RPM from the current source tree.
#
# Run on a Fedora x86_64 host with the packaging tools installed:
#
#   sudo dnf install rpm-build python3-pip python3-build
#
#   ./build_rpm.sh
#
# Produces (under ~/rpmbuild, or the topdir given as $1):
#   RPMS/x86_64/not1mm-<version>-<release>.x86_64.rpm
#   SRPMS/not1mm-<version>-<release>.src.rpm
#
# What it does:
#   1. tars the source tree        -> not1mm-<version>.tar.gz        (Source0)
#   2. fetches the frozen wheels   -> not1mm-wheels-<version>.tar.xz (Source1)
#      using the hash-pinned requirements-rpm.txt (copied as Source2)
#   3. puts the .spec in place and runs rpmbuild

set -euo pipefail
cd "$(dirname "$0")"

command -v rpmbuild >/dev/null || { echo "error: rpmbuild not found (dnf install rpm-build)"; exit 1; }

TOP="${1:-$HOME/rpmbuild}"
SOURCES="$TOP/SOURCES"
SPECS="$TOP/SPECS"
mkdir -p "$SOURCES" "$SPECS"

# The version is the single source of truth in pyproject.toml.
VERSION="$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')"
echo "not1mm version: $VERSION"

# --- Source0: the source tree -------------------------------------------
# git archive only includes committed files; commit your code first. The
# side files (this script, the .spec, requirements-rpm.txt) are copied below
# and do not need to be part of the tarball.
echo "==> packaging source $VERSION"
git archive --prefix="not1mm-$VERSION/" --format=tar.gz \
    -o "$SOURCES/not1mm-$VERSION.tar.gz" HEAD

# --- Source1: the frozen dependency wheels ------------------------------
# Hash-pinned in requirements-rpm.txt (regenerate with:
#   uv export --format requirements-txt --no-emit-project --no-editable \
#       > requirements-rpm.txt ).
echo "==> fetching pinned dependency wheels"
rm -rf ._rpmwheels
mkdir -p ._rpmwheels/wheels
python3 -m pip download \
    --dest ._rpmwheels/wheels \
    --require-hashes \
    --only-binary=:all: \
    -r requirements-rpm.txt
tar -cJf "$SOURCES/not1mm-wheels-$VERSION.tar.xz" -C ._rpmwheels wheels
rm -rf ._rpmwheels

# --- Source2 + spec -----------------------------------------------------
cp requirements-rpm.txt "$SOURCES/requirements-rpm.txt"
cp not1mm.spec "$SPECS/not1mm.spec"
# Keep the spec's Version: in step with pyproject.toml, so the Source0/Source1
# filenames (which use %{version}) always match the tarballs produced above.
sed -i "s/^Version:.*/Version:        $VERSION/" "$SPECS/not1mm.spec"

# --- Build --------------------------------------------------------------
echo "==> building RPM"
rpmbuild -ba "$SPECS/not1mm.spec"

echo
echo "Built:"
ls "$TOP/RPMS/x86_64/not1mm-"*.rpm "$TOP/SRPMS/not1mm-"*.src.rpm 2>/dev/null || true
