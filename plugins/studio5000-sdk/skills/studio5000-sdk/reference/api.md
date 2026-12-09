# Logix Designer SDK 2.0.2 — Python API reference

Extracted from the installed wheel (`logix_designer_sdk/logix_project.py`, `enums.py`) and the
Doxygen docs in `C:\Users\Public\Documents\Studio 5000\Logix Designer SDK\python\Documentation`.
Authoritative source with full docstrings, readable in the workspace venv:
`<workspace>\.venv\Lib\site-packages\logix_designer_sdk\logix_project.py` (workspace default `%USERPROFILE%\ldsdk`)

All project operations are `async` except `close()` and the event-handler methods.

**New in 2.0.2:** content protection (password or license encryption plus lock/unlock of routines and AOIs, see below) and
`add_event_handler`/`remove_event_handler`/`clear_event_handlers` for attaching loggers after a project is open.

```python
from logix_designer_sdk import (LogixProject, OperationMode, DataType, ImportCollisionOptions,
    PartialImportOption, RequestedBuildTarget, RequestedControllerMode, StdOutEventLogger, LogFileEventLogger)
from logix_designer_sdk.exceptions import OperationFailedError, OperationNotPerformedError
```

## Static constructors (return `LogixProject`)
| Method | Notes |
|---|---|
| `open_logix_project(project_file_path, operation_events=None)` | Opens ACD, L5K or L5X. |
| `create_new_project(project_file_path, major_revision, processor_type_name, controller_name, operation_events=None)` | Fails if file exists. Result is BLANK: no tasks, programs, routines or tags. |
| `convert(project_path, destination_revision, operation_events=None)` | Upgrade only (min v31; target rev must be installed). |
| `upload_to_new_project(project_file_path, comm_path, operation_events=None)` | **Hardware.** Uploads controller into a new file. |
| `get_processor_types(major_rev) -> dict[str, ProcessorType]` | Keys are catalog names, e.g. `"1756-L85E"`. |

`operation_events` = an `OperationEvent` or list of them. `StdOutEventLogger()` prints timestamped progress; `LogFileEventLogger(path)` writes to a file.

## File operations
| Method | Notes |
|---|---|
| `save()` | Overwrites the opened file. Offline values only. |
| `save_as(save_path, force=False, detailed_l5x=False)` | Format from extension: `.ACD`, `.L5K`, `.L5X`. `force=True` to overwrite. `detailed_l5x` adds References/Context/ProductDefinedTypes/IOTags. |
| `close()` | Sync. Discards unsaved changes. `LogixProject` is also a context manager (`with await LogixProject.open_logix_project(...) as p:`). |

## Event handlers (instance methods, sync)
| Method | Notes |
|---|---|
| `add_event_handler(handler)` | Attach another `OperationEvent` (logger) to an open project. Several can be attached. |
| `remove_event_handler(handler)` / `clear_event_handlers()` | Detach one or all. |

## Partial export / import (L5X fragments)
| Method | Notes |
|---|---|
| `partial_export_to_xml_file(x_path, file_path)` | Fails if `file_path` exists. Works online or offline. |
| `partial_import_from_xml_file(x_path, xml_file_to_import, collision_option, continue_on_errors=False)` | Offline only. Handles multi-type content, Modules, Trends, and L5X `Use=` Create/Update/Delete/Overwrite. `x_path` only matters if file has no context. |
| `partial_import_with_target_from_xml_file(x_path, target_name, xml_file_to_import, online_import_option)` | Online or offline; can rename a single object. Not for rungs, Trends, Modules. For a Program, a Task xpath schedules it under that task. |
| `partial_import_rungs_from_xml_file(x_path, insert_position, replace_count, xml_file_to_import, online_import_option)` | `x_path` → routine. Inserts at position, replacing `replace_count` existing rungs. |

`ImportCollisionOptions`: `OVERWRITE_ON_COLL`, `DISCARD_ON_COLL`, `CANCEL_ON_COLL`.
`PartialImportOption` (online pending edits; ignored offline): `LEAVE_EDITS`, `ACCEPT_EDITS`, `FINALIZE_EDITS`.

### XPath examples (export)
```
Controller/DataTypes/DataType                         all UDTs
Controller/DataTypes/DataType[@Name='MyUDT']
Controller/DataTypes/DataType[@Class='User']          (@Class only valid for DataType; needs >= v33)
Controller/Tags/Tag                                   all controller tags
Controller/Tags/Tag[@Name='MyTag']
Controller/Programs/Program/Tags/Tag[@Name='MyTag']   tag in every program
Controller/Programs/Program[@Name='MainProgram']
Controller/Programs/Program[@Name='MainProgram']/Routines/Routine[@Name='Init']
Controller/Programs/Program[@Name='MainProgram']/Routines/Routine[@Name='MainRoutine']/RLLContent/Rung[@Number>='1'][@Number<='2']
Controller/AddOnInstructionDefinitions/AddOnInstructionDefinition[@Name='BSEL']
```
`Controller/Programs` exports a *collection* (importable only via `partial_import_from_xml_file`);
`Controller/Programs/Program` exports all programs with target type Program (importable by GUI and both import methods).

## Tags
Tag path is an XPath:
- Controller scope: `Controller/Tags/Tag[@Name='foo']`
- Program scope: `Controller/Programs/Program[@Name='Prog']/Tags/Tag[@Name='foo']`

Typed methods: `get_tag_value_<t>(tag_path, mode)` / `set_tag_value_<t>(tag_path, mode, value)`
for `t` in `bool, sint, int, dint, lint, usint, uint, udint, ulint, string, real, lreal`.
They raise `OperationFailedError` if the tag type doesn't match (`usint` returns `bytes`).
Raw: `get_tag_value(tag_path, mode, data_type) -> bytes`, `set_tag_value(tag_path, mode, tag_value: bytes, data_type)` (short data is zero-padded; long data errors). Use raw bytes for UDT/array members you can't address with a typed call; read first to learn the layout.

`OperationMode.OFFLINE` = values in the project file (call `save()` to persist). `OperationMode.ONLINE` = live controller values (~0.5 s per read). Online-connected + OFFLINE request is forbidden (go offline first); offline-connected + ONLINE request temporarily connects.

## Controller / communications — **all touch hardware or a controller (incl. Echo emulator)**
| Method | Notes |
|---|---|
| `get_communications_path()` / `set_communications_path(path)` | Set only while offline. Path is a FactoryTalk Linx path; the SDK example uses `AB_ETH-1\10.88.44.99` (driver name must match the machine's FT Linx config — check with the user). Get/set path alone does not connect. |
| `go_online()` / `go_offline()` / `read_connected_state() -> ConnectedState` | `UNKNOWN, OFFLINE, CONNECTED, ONLINE` |
| `read_controller_mode() -> ControllerMode` | `RUN, PROGRAM, FAULTED, TEST` |
| `change_controller_mode(RequestedControllerMode)` | `RUN, PROGRAM, TEST`. Keyswitch must be REMOTE. |
| `download()` | Controller must already be in PROGRAM. Does NOT change mode or save afterward. Leaves offline. |
| `upload()` | Merges controller into open file. Leaves offline. |
| `build(target=RequestedBuildTarget.DEFAULT_TARGET)` | Offline compile cache into ACD (v37+). Targets: `DEFAULT_TARGET, PHYSICAL_CONTROLLER, ECHO_CONTROLLER`. Safe — no hardware. |
| `store_image_on_sd_card(...)` / `load_image_from_sd_card()` | Drops all connections; overwrites stored image. v34+. |
| `change_controller_type(processor_type_name)` | Offline project change (morph). ICE1→ICE2 ok, ICE2→ICE1 not. |

## Safety (v37+ for lock/signature ops)
`get_safety_network_number(module_name)`, `is_safety_locked()`, `safety_lock(pw)`, `safety_unlock(pw)`,
`set_safety_lock_password(old, new)`, `set_safety_unlock_password(old, new)`,
`generate_safety_signature()`, `delete_safety_signature()`, `get_safety_signature()`.

## Content protection (2.0.2; Logix v32+) — modifies the project
Targets are routines or AOIs, given as one XPath or a list, for example
`/Controller/Programs/Program[@Name='Main']/Routines/Routine[@Name='R']` or
`/Controller/AddOnInstructionDefinitions/AddOnInstructionDefinition[@Name='MyAOI']`. Changes persist only after `save()`/`save_as()`.
Docs: `Documentation\ContentProtection.html`; examples: `Examples\protect_*.py`, `lock_unlock_*.py`, `unprotect_*.py`, `get_all_executables.py`.

| Method | Notes |
|---|---|
| `protect_with_password(x_path, password)` / `protect_all_with_password(password)` | Key-based ("legacy, less secure"). **Needs admin setup:** the SDK service reads passwords from `C:\Windows\ServiceProfiles\LocalService\Rockwell Software\RSLogix 5000\SourceKeyFile\sk.dat` (created empty by the installer), not from the user's Logix Designer source-key configuration. Shared by all SDK users on the machine. |
| `protect_with_license(x_path, firm_code, product_code)` / `protect_all_with_license(...)` | License-based (recommended). **Needs a Wibu CmDongle** plugged into the machine running the SDK. Firm code (6 digits) and product code (3 digits) are shown in CodeMeter WebAdmin. |
| `lock_executable(x_path)` / `lock_all()` | Order: protect, then lock. Lock works only on license-protected content. |
| `unlock_executable(x_path)` / `unlock_all()` | Order: unlock, then unprotect. Needs the license (dongle) for license-locked content. |
| `unprotect(x_path)` / `unprotect_all()` | Removes the encryption. |
| `is_executable_protected(x_path) -> bool` / `is_executable_locked(x_path) -> bool` | `is_executable_locked` raises `OperationFailedError` if the protection source isn't available. |
| `get_all_executables() -> list[str]` | XPaths of every routine and AOI in the project. |

The `*_all` variants run in parallel and **don't raise** for individual failures (safety routines, unprotected content and so on);
they only log. Check the results with `is_executable_*`. Locked components are always exported in encoded form (the L5X then
carries encrypted content instead of logic).

## Exceptions (`logix_designer_sdk.exceptions`)
`LogixSdkError` → `ProjectError` → `OperationFailedError` (operation ran and failed: bad xpath, wrong type, bad comm path),
`OperationNotPerformedError` (server/internal failure, project went offline), `LoggerFailedError`; plus `EventLoggerRuntimeError`.
Message ends with the project path in parentheses.

## Minimum Logix Designer version (`Documentation\LDReleaseLimitations.html`)
Most ops v31. Typed USINT/UINT/UDINT/ULINT/LREAL tags v32. Content protection v32. SD card v34. Build, safety lock/password/signature v37
(`build()` on v33/v35 raises "Operation not supported on Logix Designer version 33.4", verified).
