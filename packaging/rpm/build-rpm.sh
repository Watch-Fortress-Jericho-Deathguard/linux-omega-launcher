#!/bin/sh
# Build the omega-linux RPM from this checkout. Output: packaging/rpm/out/noarch/omega-linux-<version>-1.<dist>.noarch.rpm
set -eu
cd "$(dirname "$0")/../.."
v=$(sed -n 's/^Version: *//p' packaging/rpm/omega-linux.spec)
top="$PWD/packaging/rpm/_build"
rm -rf "$top"; mkdir -p "$top/SOURCES"
git ls-files -co --exclude-standard | grep -vE '^flatpak/' |
  tar -czf "$top/SOURCES/omega-linux-$v.tar.gz" --transform "s,^,omega-linux-$v/," -T -
rpmbuild -bb --define "_topdir $top" --define "_rpmdir $PWD/packaging/rpm/out" packaging/rpm/omega-linux.spec
