# not1mm.spec
#
# Self-contained RPM for not1mm on Fedora, x86_64.
#
# Design:
#   * not1mm itself is built from source with the standard pyproject macros
#     (pyproject_wheel, then pyproject_install, then pyproject_save_files).
#   * every third-party Python dependency (PyQt6 + the Qt6 runtime, numpy,
#     rapidfuzz, sounddevice/soundfile portaudio bindings, notctyparser, ...)
#     is VENDORED under /opt/not1mm/vendor from a pre-fetched, hash-pinned set
#     of wheels.  dnf therefore has no python3-* packages to install; the only
#     distro requirements are a couple of shared libraries and portaudio.
#
# Sources (produced by ./build_rpm.sh - run it on a Fedora x86_64 host):
#   Source0  not1mm-<version>.tar.gz         (the source tree, from git archive)
#   Source1  not1mm-wheels-<version>.tar.xz  (frozen wheels, top-level "wheels/")
#   Source2  requirements-rpm.txt            (hash-pinned, generated from uv.lock)
#
# To publish via COPR, host Source0/Source1 somewhere reachable and add their
# URLs to the Source0/Source1 lines; do not rely on the build chroot having
# network access to PyPI.

Name:           not1mm
Version:        26.12.15
Release:        1%{?dist}
Summary:        Amateur radio contest logger
License:        GPL-3.0-or-later
URL:            https://github.com/mbridak/not1mm

Source0:        %{name}-%{version}.tar.gz
Source1:        %{name}-wheels-%{version}.tar.xz
Source2:        requirements-rpm.txt

# The vendored wheels bundle x86_64 ELF binaries (Qt6, numpy, ...), so the
# package is architecture-specific.  Build debuginfo is irrelevant for a
# pure vendored bundle, so disable that subpackage.
BuildArch:      x86_64
%global debug_package %{nil}

# -- build prerequisites for not1mm itself --------------------------------
BuildRequires:  python3-devel
BuildRequires:  pyproject-rpm-macros
BuildRequires:  python3-build
BuildRequires:  python3-installer
BuildRequires:  python3-setuptools
BuildRequires:  python3-wheel
# For installing the vendored wheels into /opt/not1mm/vendor.
BuildRequires:  python3-pip

# -- runtime system libraries --------------------------------------------
# sounddevice binds to libportaudio via cffi/dlopen, which rpmbuild cannot
# see as a link dependency, so declare it explicitly.
Requires:       portaudio
# xdg-icon-resource / xdg-desktop-menu are invoked at runtime (install_icons).
Requires:       xdg-utils
# Own the hicolor icon directory structure we install into.
Requires:       hicolor-icon-theme

# -- dependency hygiene for a self-contained bundle ----------------------
# rpm's Python dependency generator would otherwise turn not1mm's dist-info
# (and the vendored wheels') Requires-Dist into python3dist(...) Requires, and
# the vendored Qt6 .so files into Provides, both of which we must not expose.
# Drop every python3dist() provide/require, and keep the vendored tree from
# declaring Provides.  ELF *Requires* from the vendored Qt6 are kept so the
# package still declares the system GL/X11 libraries it needs.
%global __requires_exclude   %{?__requires_exclude:%{__requires_exclude}|}^python3dist
%global __provides_exclude   %{?__provides_exclude:%{__provides_exclude}|}^python3dist
%global __provides_exclude_from %{?__provides_exclude_from:%{__provides_exclude_from}|}^/opt/not1mm/

%description
NOT1MM attempts to be a usable amateur radio ("ham") contest logger. It is
written in Python with a Qt6 graphical interface and SQLite storage, and
supports CW, SSB, RTTY and other operating modes.

This package is self-contained: it ships the Qt6/PyQt6 runtime and all other
Python dependencies under /opt/not1mm/vendor rather than requiring the
distribution's python3-* packages.

%prep
%autosetup -n %{name}-%{version} -a 1

%build
%pyproject_wheel

%install
# 1) not1mm itself, built and installed the normal Fedora way.
%pyproject_install
%pyproject_save_files not1mm

# 2) Vendor the frozen dependency wheels into a private prefix. Install only
#    from the local wheel set (no index), and verify the pinned hashes.
%{python3} -m pip install \
    --no-index \
    --no-deps \
    --no-compile \
    --require-hashes \
    --find-links=%{_builddir}/%{name}-%{version}/wheels \
    --requirement=%{SOURCE2} \
    --target=%{buildroot}/opt/not1mm/vendor

# A .pth shim puts the vendored site-packages on sys.path for /usr/bin/python3
# so the console script (installed above) can find PyQt6, numpy, etc.
echo '/opt/not1mm/vendor' > %{buildroot}%{python3_sitelib}/not1mm-vendor.pth

# 3) Desktop integration: .desktop, AppStream metainfo and the hicolor icons.
install -Dm644 not1mm/data/k6gte-not1mm.desktop \
    %{buildroot}%{_datadir}/applications/k6gte-not1mm.desktop
install -Dm644 not1mm/data/io.github.mbridak.not1mm.metainfo.xml \
    %{buildroot}%{_datadir}/metainfo/io.github.mbridak.not1mm.metainfo.xml
install -Dm644 not1mm/data/k6gte.not1mm-32.png \
    %{buildroot}%{_datadir}/icons/hicolor/32x32/apps/k6gte-not1mm.png
install -Dm644 not1mm/data/k6gte.not1mm-64.png \
    %{buildroot}%{_datadir}/icons/hicolor/64x64/apps/k6gte-not1mm.png
install -Dm644 not1mm/data/k6gte.not1mm-128.png \
    %{buildroot}%{_datadir}/icons/hicolor/128x128/apps/k6gte-not1mm.png
install -Dm644 not1mm/data/k6gte.not1mm.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/k6gte-not1mm.svg

%check
# The test suite needs a display; a full run lives outside the buildroot.
# Just verify the vendored tree and the sys.path shim landed correctly.
test -d %{buildroot}/opt/not1mm/vendor/PyQt6
test -d %{buildroot}/opt/not1mm/vendor/numpy
test -d %{buildroot}/opt/not1mm/vendor/rapidfuzz
grep -q '^/opt/not1mm/vendor$' %{buildroot}%{python3_sitelib}/not1mm-vendor.pth

%files -f %{pyproject_files}
# %pyproject_save_files saves the modules and dist-info, but not the console
# script (entry point) -- list executables explicitly.
%{_bindir}/not1mm
%{python3_sitelib}/not1mm-vendor.pth
%{_datadir}/applications/k6gte-not1mm.desktop
%{_datadir}/metainfo/io.github.mbridak.not1mm.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/k6gte-not1mm.png
%{_datadir}/icons/hicolor/scalable/apps/k6gte-not1mm.svg
/opt/not1mm/vendor/

%changelog
* Mon Dec 15 2026 Michael Bridak <michael.bridak@gmail.com> - 26.12.15-1
- Initial self-contained RPM packaging for Fedora (x86_64)
