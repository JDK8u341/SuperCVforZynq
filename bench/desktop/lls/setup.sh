#!/usr/bin/env bash
set -eu
stage=${1:-/var/tmp/supercv-desktop-lls-stage}
commit=8ba22e1f77ceda9ceb52d02c33c4bbe091265242
mkdir -p "$stage"
cd "$stage"
if [ ! -d upstream/.git ]; then
    git clone "${LLS_SOURCE:-https://github.com/OscarCunningham/logic-life-search.git}" upstream
    git -C upstream checkout --detach "$commit"
fi
test "$(git -C upstream rev-parse HEAD)" = "$commit"
git -C upstream diff --quiet HEAD -- lls src settings.py backgrounds
if [ ! -f picosat_965-2_amd64.deb ]; then
    apt download picosat=965-2
fi
test "$(dpkg-deb -f picosat_965-2_amd64.deb Version)" = 965-2
dpkg-deb -x picosat_965-2_amd64.deb package
install -m755 package/usr/bin/picosat upstream/solvers/picosat
test "$(upstream/solvers/picosat --version)" = 965
