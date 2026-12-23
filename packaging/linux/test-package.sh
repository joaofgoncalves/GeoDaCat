#!/bin/sh
# Installs a package on a fresh system, uses it, updates it while it runs, and removes it.
# Only for a container or a computer that is thrown away: it installs, adds two users and removes.
#
# test-package.sh PACKAGE DATA    PACKAGE: a .deb, .rpm or .AppImage. DATA: made by demo_data.py
set -eu
package=$(readlink -f "$1") data=$(readlink -f "$2") here=$(dirname "$(readlink -f "$0")")
[ "$(id -u)" = 0 ] && [ -n "${THROWN_AWAY:-}" ] || { echo "Only for a container (THROWN_AWAY=1)."; exit 2; }

say() { printf '== %s\n' "$*"; }
fail() { printf 'FAILED: %s\n' "$*"; exit 1; }
as() { user=$1; shift; runuser -u "$user" -- env -u XDG_RUNTIME_DIR -u DBUS_SESSION_BUS_ADDRESS HOME="/home/$user" "$@"; }
# Download servers of distributions stumble now and then. That gets another try, any other failure does not.
trouble='time[d -]*out|curl error|could not resolve|connection (failed|refused|reset)|(failed|unable) to (retrieve|fetch|download)|failed retrieving|cannot download|50[0-9] (bad|service|gateway|internal)|hash sum mismatch'
quietly() {
    for try in 1 2 3; do
        result=0; timeout 200 "$@" >/tmp/out 2>&1 || result=$?
        [ $result != 0 ] || return 0
        [ $result = 124 ] || grep -qiE "$trouble" /tmp/out || break
        echo "Try $try: a download server did not answer properly"; sleep "${PAUSE:-15}"
    done
    tail -40 /tmp/out; fail "$* ($result)"
}
running() { pgrep -u ana -f "$1" >/dev/null 2>&1; }
gone() { for _ in $(seq 100); do running "$1" || return 0; sleep 0.2; done; ps -ef; fail "$1 is still running"; }

. /etc/os-release
say "$PRETTY_NAME, $(uname -m)"
for tool in pgrep runuser useradd find; do # what this test needs, and some containers lack
    command -v $tool >/dev/null && continue
    if command -v apt-get >/dev/null; then quietly apt-get -o APT::Update::Error-Mode=any update; quietly apt-get install -y procps util-linux passwd findutils
    elif command -v zypper >/dev/null; then quietly zypper --non-interactive install procps util-linux shadow findutils
    elif command -v dnf >/dev/null; then quietly dnf install -y procps-ng util-linux shadow-utils findutils
    else quietly pacman -Sy --noconfirm procps-ng util-linux shadow findutils; fi
    break
done
for user in ana rui; do id $user >/dev/null 2>&1 || useradd -m $user; done

case "$package" in
*.deb) export DEBIAN_FRONTEND=noninteractive
    quietly apt-get -o APT::Update::Error-Mode=any update
    install() { quietly apt-get install -y --no-install-recommends "$@" "$package"; }
    again() { install --reinstall; }
    remove() { quietly apt-get remove -y geodacat; } ;;
*.rpm)
    if command -v zypper >/dev/null; then
        install() { quietly zypper --non-interactive --no-gpg-checks install --allow-unsigned-rpm "$@" "$package"; }
        again() { install --force; }
        remove() { quietly zypper --non-interactive remove geodacat; }
    else
        install() { quietly dnf install -y --nogpgcheck "$package"; }
        again() { quietly dnf reinstall -y --nogpgcheck "$package"; }
        remove() { quietly dnf remove -y geodacat; }
    fi ;;
*.AppImage)
    # A container has no FUSE, which mounts it otherwise. The tests on the computer itself use that.
    export APPIMAGE_EXTRACT_AND_RUN=1
    install() { cp "$package" /usr/local/bin/GeoDaCat.AppImage; chmod 755 /usr/local/bin/GeoDaCat.AppImage; } ;;
esac

say "Install $(basename "$package")"
install
if [ "${package%.AppImage}" != "$package" ]; then
    program=/usr/local/bin/GeoDaCat.AppImage
    (cd /tmp && "$program" --appimage-extract runtime >/dev/null) # its Python, for the test
    python=/tmp/squashfs-root/runtime/bin/python3
else
    program=/usr/bin/geodacat python=/opt/geodacat/runtime/bin/python3
fi

say "Use it as a person without special rights"
as ana "$python" "$here/try_program.py" "$program" "$data" || fail "using the program"
if [ "$program" != /usr/bin/geodacat ]; then say "Passed"; exit 0; fi

say "Passwords without a keyring lie in a file of the user"
as ana env PYTHONPATH=/opt/geodacat/server "$python" -c '
from geodacat import secrets
assert secrets.keeper() == "file"
secrets.save("test:place", "Olá 123"); assert secrets.load("test:place") == "Olá 123"
secrets.forget("test:place"); assert secrets.load("test:place") is None'

say "Another user of the computer is not let in"
as ana "$program" --background &
for _ in $(seq 150); do as ana test -s /home/ana/.local/share/GeoDaCat/server.json && break; sleep 0.2; done
address=$(sed -n 's/.*"url": *"\([^"]*\)".*/\1/p' /home/ana/.local/share/GeoDaCat/server.json)
ask() { as "$1" env -u PYTHONHOME "$python" -c '
import sys, urllib.request, urllib.error
try: print(urllib.request.urlopen(sys.argv[1] + "/api/sources", timeout=20).status)
except urllib.error.HTTPError as e: print(e.code)' "$address"; }
[ "$(ask ana)" = 200 ] || fail "the user herself is not let in"
[ "$(ask rui)" = 403 ] || fail "another user got $(ask rui)"
as rui ls /home/ana/.local/share/GeoDaCat >/dev/null 2>&1 && fail "another user can look into the catalogue"

say "Update while it runs"
before=$(find /opt/geodacat | wc -l)
again
gone /opt/geodacat
tail -1 /home/ana/.local/share/GeoDaCat/logs/server.log | grep -q "Finished server process" || fail "the server could not finish its work"
[ "$(find /opt/geodacat | wc -l)" = "$before" ] || fail "the program left files in its folder"

say "Remove it while it runs"
as ana "$program" --background &
for _ in $(seq 150); do as ana test -s /home/ana/.local/share/GeoDaCat/server.json && break; sleep 0.2; done
remove
gone /opt/geodacat
left=$(find /opt /usr /etc -iname '*geodacat*' 2>/dev/null | grep -v '^/usr/share/doc' || true)
[ -z "$left" ] || fail "left behind: $left"
[ -f /home/ana/.local/share/GeoDaCat/catalogue.sqlite ] || fail "the catalogue must stay"
say "Passed"
