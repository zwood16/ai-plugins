"""
Template for a Logix Designer SDK script. Copy, rename, edit, then run with:
    ldsdk.sh run my_script.py "<workspace>\\projects\\MyProj.ACD"
Scripts run from <workspace>/scripts/, so the workspace is derived from this file's location.
"""

import asyncio
import sys
import time
from pathlib import Path

from logix_designer_sdk import LogixProject, OperationMode, StdOutEventLogger  # noqa: F401
from logix_designer_sdk.exceptions import LogixSdkError

WS = Path(__file__).resolve().parents[1]  # workspace root (scripts live in <WS>/scripts)
T0 = time.perf_counter()


def step(msg: str) -> None:
    print(f"[{time.perf_counter() - T0:6.1f}s] {msg}", flush=True)


async def main(project_path: str) -> None:
    # Pass StdOutEventLogger() as 2nd arg for verbose SDK progress logs.
    with await LogixProject.open_logix_project(project_path) as project:
        step(f"opened {project_path}")

        # --- work here ---
        # value = await project.get_tag_value_dint("Controller/Tags/Tag[@Name='foo']", OperationMode.OFFLINE)
        # await project.save_as(str(WS / "out" / "result.ACD"), force=True)

    step("done")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(f"usage: {sys.argv[0]} <project.ACD|L5X|L5K>")
    try:
        asyncio.run(main(sys.argv[1]))
    except LogixSdkError as e:
        step(f"SDK ERROR {type(e).__name__}: {e}")
        sys.exit(2)
