"""
Smoke test for the Logix Designer SDK environment on this machine. Touches no hardware.

Creates a blank project (blank SDK projects have NO tasks/programs/tags), imports a DINT
controller tag from a generated L5X, sets it offline, saves, reopens, reads it back,
saves an L5X copy and partial-exports the tag.

Usage (from the skill's scripts dir):
    ldsdk.sh run smoke_test.py [major_rev] [processor_type]
    defaults: 37 1756-L85E
Any Logix Designer revision installed and supported by the SDK (v31+) can be passed as major_rev;
the default (37) fails with "No revision could be found" if that revision is not installed.
"""

import asyncio
import sys
import time
from pathlib import Path

from logix_designer_sdk import (
    ImportCollisionOptions,
    LogixProject,
    OperationMode,
    StdOutEventLogger,
)

WS = Path(__file__).resolve().parents[1]  # workspace root (scripts live in <WS>/scripts)
OUT = WS / "out" / "smoke"
TAG = "SmokeDint"
TAG_XPATH = f"Controller/Tags/Tag[@Name='{TAG}']"

TAG_L5X = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<RSLogix5000Content SchemaRevision="1.0" TargetName="{TAG}" TargetType="Tag" ContainsContext="true">
<Controller Use="Context" Name="SmokeTest">
<Tags Use="Context">
<Tag Use="Target" Name="{TAG}" TagType="Base" DataType="DINT" Radix="Decimal" Constant="false" ExternalAccess="Read/Write">
<Data Format="Decorated"><DataValue DataType="DINT" Radix="Decimal" Value="0"/></Data>
</Tag>
</Tags>
</Controller>
</RSLogix5000Content>
"""


async def main() -> None:
    rev = int(sys.argv[1]) if len(sys.argv) > 1 else 37
    proc = sys.argv[2] if len(sys.argv) > 2 else "1756-L85E"
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    acd = OUT / f"smoke_{stamp}.ACD"
    t0 = time.perf_counter()

    def step(msg: str) -> None:
        print(f"[{time.perf_counter() - t0:6.1f}s] {msg}", flush=True)

    types = await LogixProject.get_processor_types(rev)
    step(f"v{rev}: {len(types)} processor types; {proc} present: {proc in types}")

    project = await LogixProject.create_new_project(str(acd), rev, proc, "SmokeTest")
    try:
        step(f"created {acd.name}")
        tag_file = OUT / f"smoke_{stamp}_tag_in.L5X"
        tag_file.write_text(TAG_L5X, encoding="utf-8")
        await project.partial_import_from_xml_file(
            "Controller/Tags", str(tag_file), ImportCollisionOptions.OVERWRITE_ON_COLL
        )
        step(f"imported tag {TAG}")
        await project.set_tag_value_dint(TAG_XPATH, OperationMode.OFFLINE, 12345)
        await project.save()
        step("set tag = 12345 and saved")
    finally:
        project.close()

    with await LogixProject.open_logix_project(str(acd), StdOutEventLogger()) as project:
        step("reopened")
        value = await project.get_tag_value_dint(TAG_XPATH, OperationMode.OFFLINE)
        step(f"read back {TAG} = {value}")
        assert value == 12345, value
        await project.save_as(str(acd.with_suffix(".L5X")), force=True)
        export = OUT / f"smoke_{stamp}_tag_out.L5X"
        await project.partial_export_to_xml_file(TAG_XPATH, str(export))
        step(f"saved L5X + partial export ({export.stat().st_size} bytes)")
    step("OK")


if __name__ == "__main__":
    asyncio.run(main())
