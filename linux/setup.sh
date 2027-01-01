#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Unprivileged, transactional setup. No system Python and no network calls from dpkg.
set -euo pipefail
umask 077
base=$1
runtime=$2
source_dir=$3
parent=$(dirname "$runtime")
mkdir -p -- "$parent"
exec 9>"$parent/.setup.lock"
flock -w 1200 9
if [[ -f "$runtime/READY" && -x "$runtime/python/bin/python3.12" ]];then
    echo '100'
    echo '# Environment ready'
    exit 0
fi
if [[ -e "$runtime" ]]; then
    echo "Incomplete environment at $runtime. Move it aside and retry." >&2
    exit 1
fi
if [[ -n "$source_dir" ]]; then source_dir=$(realpath -e -- "$source_dir");fi
stage=$(mktemp -d "$parent/.setup-XXXXXXXX")
cleanup() { rm -rf -- "$stage"; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
echo '1'
echo '# Retrieving Python 3.12.16'
if [[ -n "$source_dir" ]]; then
    cp -- "$source_dir/py.tar.gz" "$stage/py.tar.gz"
else
    curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 20 --max-time 900 "$(cat "$base/linux/python.url")" -o "$stage/py.tar.gz"
fi
cd -- "$stage"
printf '%s  py.tar.gz\n' "$(cat "$base/linux/python.sha256")" | sha256sum -c --strict --quiet -
echo '12'
echo '# Preparing Python'
tar --no-same-owner --no-same-permissions -xzf py.tar.gz
rm -- py.tar.gz
"$stage/python/bin/python3.12" -IB "$base/linux/environment.py" "$base" "$stage" "$source_dir"
cd -- "$parent"
cp "$base/RUNTIME_ID" "$stage/READY"
mv -T -- "$stage" "$runtime"
trap - EXIT
echo '100'
echo '# Environment ready'
