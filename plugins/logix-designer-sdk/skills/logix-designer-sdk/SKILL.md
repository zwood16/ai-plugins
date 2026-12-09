---
name: logix-designer-sdk
description: Run Rockwell Studio 5000 Logix Designer SDK (Python, logix_designer_sdk) operations on the local Windows machine (or a Windows host over SSH) — open/create/convert ACD, L5X, L5K projects, read/write tag values, partial import/export of L5X (tags, UDTs, AOIs, programs, routines, rungs), save-as/convert formats, build, protect/lock/unprotect routines and AOIs (source protection), and (only with explicit approval) go online/download/upload to controllers. Use when testing PLC project changes, scripting Logix Designer, or validating L5X content against the real Logix Designer engine.
---

# Studio 5000 Logix Designer SDK

The SDK depends on Rockwell services (`LdSdkService`, Logix Services COM) that exist only on a Windows
machine with Studio 5000 installed, so **all SDK code runs there**. Write scripts locally, then run them with
`<skill base directory>/scripts/ldsdk.sh` (a bash script; Claude Code's Bash tool on Windows is Git Bash).

## Environment
- Requires Studio 5000 Logix Designer and the Logix Designer SDK (Python package) installed, plus `uv`.
- The SDK supports Logix Designer **v31+**; `build()` needs **v37+**; content protection needs **SDK 2.0.2+**.
- The SDK installs a wheel, docs and examples under
  `C:\Users\Public\Documents\Studio 5000\Logix Designer SDK\python\` (`Documentation\*.html`, `Examples\*.py`).
- The Logix Designer GUI is not needed; the SDK runs from a non-interactive session.
- Workspace: a uv project (Python pinned to 3.12, which the wheel requires) with subfolders `scripts\` (copied scripts),
  `projects\` (input project copies), `out\` (results). Default `%USERPROFILE%\ldsdk`.
- **First time:** run `ldsdk.sh setup`. It creates the workspace, finds the newest SDK wheel and installs it with uv.
  **Re-run `setup` after an SDK upgrade** so the workspace switches to the new wheel. Idempotent.
- Env vars:
  - `LDSDK_WORKSPACE` — workspace folder (default `$USERPROFILE/ldsdk`).
  - `LDSDK_SDK_DIR` — SDK python folder to search for the wheel (default the Public Documents path above).
  - `LDSDK_HOST` — `user@host`: run everything on that Windows host over SSH/scp instead of locally
    (needs OpenSSH server with cmd.exe as default shell and key auth). `setup` must then be run on that machine itself.
  - `LDSDK_REMOTE_WORKSPACE` — workspace on the remote host (default `ldsdk` under the remote user's home; absolute Windows path allowed).

## Helper: `<skill base directory>/scripts/ldsdk.sh`
```bash
LD=<skill base directory>/scripts/ldsdk.sh
$LD setup                                                   # one-time (and after SDK upgrades), local machine only
$LD run  my_test.py "<workspace>\projects\Foo.ACD" arg2     # copy to <workspace>\scripts\ and `uv run` it
$LD put  ./Foo.L5X                                          # -> <workspace>\projects\Foo.L5X   (2nd arg = other subdir, e.g. out)
$LD get  out/result.L5X ./                                  # pull a file back for local inspection
$LD ls   out                                                # list a workspace folder
$LD cmd  "type out\log.txt"                                 # raw cmd.exe in the workspace
```
- Same commands work locally and over SSH. In remote mode each `run` arg is wrapped in double quotes for cmd.exe.
  Avoid `%` and `"` inside args; for complex inputs (XPaths with quotes, lists) hard-code them in the script or pass a JSON file via `put`.
- Write scripts in a scratch/project dir, not in the skill folder. Start from `<skill base directory>/scripts/template.py`.
  Scripts run from `<workspace>\scripts\`; the templates derive the workspace from their own location.
- Scripts should print concise progress (`step()` in template). `StdOutEventLogger()` is very verbose — use it when debugging.
- Pulled/output L5X files can be inspected with the l5x-tools plugin's MCP tools if installed, otherwise grep.

## Smoke test
`$LD run <skill base directory>/scripts/smoke_test.py` — creates a blank v37 project, imports a DINT tag from L5X, sets/saves/reopens/reads
it, saves L5X, partial-exports. Roughly 1 minute (varies by machine). Pass any installed revision (v31+) to test another version:
`$LD run .../smoke_test.py 38`. The default (37) fails if v37 isn't installed. Run it first if anything seems broken.

## Core API (details: `reference/api.md`)
```python
import asyncio
from logix_designer_sdk import LogixProject, OperationMode, ImportCollisionOptions

async def main():
    with await LogixProject.open_logix_project(r"<workspace>\projects\Foo.ACD") as p:
        v = await p.get_tag_value_dint("Controller/Tags/Tag[@Name='Count']", OperationMode.OFFLINE)
        await p.set_tag_value_real("Controller/Programs/Program[@Name='Main']/Tags/Tag[@Name='SP']", OperationMode.OFFLINE, 1.5)
        await p.partial_export_to_xml_file("Controller/DataTypes/DataType[@Name='MyUDT']", r"<workspace>\out\MyUDT.L5X")
        await p.partial_import_from_xml_file("Controller/Tags", r"<workspace>\projects\tags.L5X", ImportCollisionOptions.OVERWRITE_ON_COLL)
        await p.save_as(r"<workspace>\out\Foo_mod.ACD", force=True)
asyncio.run(main())
```
`<workspace>` is e.g. `%USERPROFILE%\ldsdk` expanded to a real absolute path (the SDK needs absolute paths).
Everything is `async` (use `asyncio.run`). Changes live in the server-side copy until `save()`/`save_as()`; `close()` discards.

## Gotchas
- **Slow opens:** create/open an ACD takes roughly 25–60 s each (varies by machine and revision); tag ops and imports are typically < 1 s. Batch work into one script/session
  rather than reopening per check. Use a long Bash timeout (≥ 300 s).
- `create_new_project` makes a **blank** project — no MainTask/MainProgram/tags. Import what you need via L5X.
- `create_new_project` and `partial_export_to_xml_file` **fail if the output file exists**; use timestamped names. `save_as` needs `force=True` to overwrite.
- Typed tag methods throw `OperationFailedError` on type mismatch. Use raw `get_tag_value(..., DataType.BYTE_ARRAY)` for UDTs.
- Offline tag writes persist only after `save()`.
- If the script crashes, the server closes the project after ~10 s; next call gives "Project is not open".
- Errors: "No revision could be found" → project newer than (or requested revision not among) the installed Logix Designer revisions. "RxE_COMM_DTLERROR" → bad comm path / FT Linx.
  "Incorrect Logix Designer register configuration for LD SDK" → needs admin `LdSdkSystemConfigurationUtility.ps1`; ask the user.
- `build()` is v37+ only; on older revisions the SDK can import/export but not verify logic.
- If `LDSDK_HOST` is set and unreachable (e.g. `No route to host`, timeout), ask the user to check that the host is up and reachable.
- A Logix Services crash (`LgxSrv_E_FATAL_ERROR`) stops `LdSdkService`; restart with `$LD cmd "sc start LdSdkService"` (starting a service may need an administrator shell).
- Service check: `$LD cmd "sc query LdSdkService"` should show RUNNING.

## Safety rules
- **Never modify the user's original project files.** Copy inputs into `<workspace>\projects\`, write outputs to `<workspace>\out\`.
- Offline operations (open, tags OFFLINE, import/export, save_as, convert, build, change_controller_type) are safe to run freely.
- **Content protection** (`protect_*`, `lock_*`, `unlock_*`, `unprotect*`) changes project content: only run it on copies in `<workspace>\projects\`/`out\`.
  Ask before license-based protect/lock (needs the user's Wibu CmDongle; locked content can't be opened without the license).
  Password protection needs `sk.dat` populated by an administrator; ask the user, don't edit it yourself.
- **Ask the user before anything that talks to a controller or emulator:** `go_online`, `OperationMode.ONLINE` tag reads/writes,
  `download`, `upload`, `upload_to_new_project`, `change_controller_mode`, SD card store/load, safety lock/unlock/signature.
  State the comm path and the effect. These can stop a running process or overwrite controller memory.
- Don't put project contents, customer names or tag data into anything shared outside the user's organization.
