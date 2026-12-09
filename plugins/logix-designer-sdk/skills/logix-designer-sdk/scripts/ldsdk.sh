#!/usr/bin/env bash
# Helper for running Logix Designer SDK scripts (local Windows machine under Git Bash, or a Windows host over SSH).
#
#   ldsdk.sh setup                          (local only) create the workspace and install the SDK wheel with uv
#   ldsdk.sh run  <local_script.py> [args...]  copy script into <workspace>/scripts and run it with `uv run`
#   ldsdk.sh put  <local_file> [subdir]     copy a file/dir into the workspace (default subdir: projects)
#   ldsdk.sh get  <rel_path> [local_dir]    copy a file/dir from the workspace to local_dir (default: .)
#   ldsdk.sh ls   [subdir]                  list a workspace folder
#   ldsdk.sh cmd  "<cmd.exe command>"       run a raw cmd.exe command inside the workspace
#
# Env: LDSDK_WORKSPACE (default $USERPROFILE/ldsdk), LDSDK_SDK_DIR (SDK python folder holding the wheel),
#      LDSDK_HOST (user@host: run everything on that Windows host over SSH/scp instead),
#      LDSDK_REMOTE_WORKSPACE (remote workspace, default "ldsdk" relative to the remote home; absolute Windows path allowed).
# Workspace-relative paths may use forward or back slashes.
set -euo pipefail

HOST="${LDSDK_HOST:-}"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10 -o LogLevel=ERROR)

to_win() { printf '%s' "$1" | tr '/' '\\'; }
to_fwd() { printf '%s' "$1" | tr '\\' '/'; }

if [[ -n "$HOST" ]]; then
  # ---- remote mode: Windows OpenSSH server, cmd.exe default shell ----
  WS_WIN="$(to_win "${LDSDK_REMOTE_WORKSPACE:-ldsdk}")"
  WS_SCP="$(to_fwd "$WS_WIN")"

  # OpenSSH prints a post-quantum key-exchange warning on every connection; drop it.
  filter() { grep -v -E 'post-quantum|store now, decrypt later|server may need to be upgraded' || true; }

  remote() { ssh "${SSH_OPTS[@]}" "$HOST" "cd /d $WS_WIN && $1" 2> >(filter >&2); }

  do_run() {
    local script="$1"; shift
    local name a args=""
    name="$(basename "$script")"
    scp -q "${SSH_OPTS[@]}" "$script" "$HOST:$WS_SCP/scripts/$name" 2> >(filter >&2)
    for a in "$@"; do args+=" \"$a\""; done
    remote "uv run --quiet python -u scripts\\$name$args"
  }
  do_put() {
    local src="$1" dest="${2:-projects}"
    scp -q -r "${SSH_OPTS[@]}" "$src" "$HOST:$WS_SCP/$(to_fwd "$dest")/" 2> >(filter >&2)
    echo "copied to $WS_WIN\\$(to_win "$dest")\\$(basename "$src")"
  }
  do_get() {
    local src dest="${2:-.}"
    src="$(to_fwd "$1")"
    # scp to Windows needs spaces escaped inside the remote path
    scp -q -r "${SSH_OPTS[@]}" "$HOST:$WS_SCP/${src// /\\ }" "$dest" 2> >(filter >&2)
    echo "copied to $dest/$(basename "$src")"
  }
  do_ls() { remote "dir /b /o:d \"$(to_win "${1:-.}")\""; }
  do_cmd() { remote "$1"; }
  do_setup() {
    echo "setup must be run on the remote machine itself (unset LDSDK_HOST there and run: ldsdk.sh setup)" >&2
    exit 1
  }
else
  # ---- local mode: Git Bash on the Windows machine ----
  # cygpath converts between POSIX and Windows path forms; fall back to identity if unavailable.
  if command -v cygpath >/dev/null 2>&1; then
    to_u() { cygpath -u "$1"; }
    to_w() { cygpath -w "$1"; }
  else
    to_u() { printf '%s' "$1"; }
    to_w() { printf '%s' "$1"; }
  fi

  WS_IN="${LDSDK_WORKSPACE:-}"
  if [[ -z "$WS_IN" ]]; then
    [[ -n "${USERPROFILE:-}" ]] || { echo "USERPROFILE is not set; set LDSDK_WORKSPACE" >&2; exit 1; }
    WS_IN="$USERPROFILE/ldsdk"
  fi
  WS="$(to_u "$WS_IN")"
  WS_WIN="$(to_w "$WS")"

  do_run() {
    local script="$1"; shift
    local name
    name="$(basename "$script")"
    mkdir -p "$WS/scripts"
    cp "$script" "$WS/scripts/$name"
    (cd "$WS" && uv run --quiet python -u "scripts/$name" "$@")
  }
  do_put() {
    local src="$1" dest="${2:-projects}"
    mkdir -p "$WS/$(to_fwd "$dest")"
    cp -r "$src" "$WS/$(to_fwd "$dest")/"
    echo "copied to $WS_WIN\\$(to_win "$dest")\\$(basename "$src")"
  }
  do_get() {
    local src dest="${2:-.}"
    src="$(to_fwd "$1")"
    mkdir -p "$dest"
    cp -r "$WS/$src" "$dest/"
    echo "copied to $dest/$(basename "$src")"
  }
  do_ls() { (cd "$WS" && MSYS_NO_PATHCONV=1 cmd.exe //c "dir /b /o:d \"$(to_win "${1:-.}")\""); }
  do_cmd() { (cd "$WS" && MSYS_NO_PATHCONV=1 cmd.exe //c "$1"); }
  do_setup() {
    local sdk_dir wheel wheel_win
    sdk_dir="$(to_u "${LDSDK_SDK_DIR:-C:/Users/Public/Documents/Studio 5000/Logix Designer SDK/python}")"
    mkdir -p "$WS/scripts" "$WS/projects" "$WS/out"

    wheel=""
    if [[ -d "$sdk_dir" ]]; then
      # sort by file name (version) rather than full path, then keep the path
      wheel="$(find "$sdk_dir" -maxdepth 2 -name '*.whl' -printf '%f\t%p\n' 2>/dev/null | sort -V | tail -1 | cut -f2-)"
    fi
    if [[ -z "$wheel" ]]; then
      echo "No Logix Designer SDK wheel (*.whl) found under: $sdk_dir" >&2
      echo "Install the Logix Designer SDK or set LDSDK_SDK_DIR to its python folder." >&2
      exit 1
    fi
    wheel_win="$(to_w "$wheel")"

    cd "$WS"
    if [[ ! -f pyproject.toml ]]; then
      uv init --bare --no-workspace --python 3.12 --name ldsdk-workspace
    fi
    # The SDK wheel requires Python 3.12; pin it so a newer system Python is not picked.
    if grep -q -E '^requires-python' pyproject.toml; then
      sed -i -E 's/^requires-python[[:space:]]*=.*/requires-python = ">=3.12,<3.13"/' pyproject.toml
    else
      echo "pyproject.toml has no requires-python line; add: requires-python = \">=3.12,<3.13\"" >&2
      exit 1
    fi
    # Re-running after an SDK upgrade points [tool.uv.sources] at the newest wheel.
    uv add "$wheel_win"
    uv sync
    echo "workspace: $WS_WIN"
    echo "SDK wheel: $wheel_win"
  }
fi

sub="${1:-}"; shift || true
case "$sub" in
  setup) do_setup ;;
  run)   [[ $# -ge 1 ]] || { echo "run needs a script" >&2; exit 1; }; do_run "$@" ;;
  put)   [[ $# -ge 1 ]] || { echo "put needs a file" >&2; exit 1; }; do_put "$@" ;;
  get)   [[ $# -ge 1 ]] || { echo "get needs a path" >&2; exit 1; }; do_get "$@" ;;
  ls)    do_ls "$@" ;;
  cmd)   [[ $# -ge 1 ]] || { echo "cmd needs a command" >&2; exit 1; }; do_cmd "$1" ;;
  *)
    sed -n '2,15p' "$0"; exit 1 ;;
esac
