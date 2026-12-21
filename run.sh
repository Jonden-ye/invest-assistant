#!/bin/sh
# Run the same Python from Finder, Terminal and project hooks, without installing anything.
set -eu
CDPATH=''
export CDPATH
cd -P "$(dirname "$0")" || exit 1
umask 077
if [ "$#" -eq 0 ]; then set -- doctor.py; fi
for python in "$(command -v python3 || :)" /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
    [ -x "$python" ] || continue
    if [ "$python" = /usr/bin/python3 ] && [ -x /usr/bin/xcode-select ] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
        continue
    fi
    if "$python" -E -s -B -X utf8 -c 'import sys, sqlite3; sys.exit(sys.version_info < (3, 10))' </dev/null >/dev/null 2>&1; then
        exec "$python" -E -s -B -X utf8 "$@"
    fi
done
echo '没有找到含 SQLite 的 Python 3.10 或更高版本。请安装 Python 3 并重开终端，再运行 sh ./run.sh doctor.py。' >&2
exit 1
