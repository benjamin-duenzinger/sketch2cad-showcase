"""Runs a generated CadQuery script in a separate process and exports the result.

Usage: python _exec_cad.py <script.py> <output_dir>

`result` in the script may be:
  - a single part:           cq.Workplane / cq.Shape with one solid
  - several separate bodies: cq.Workplane / cq.Compound with several solids
                             (they may float freely, not touching)
  - named parts:             a dict {"name": Workplane/Shape} or a list of them
  - an assembly:             cq.Assembly with named, positioned (and coloured) components

Writes into <output_dir>:
  model.step     one STEP file (with assembly structure and names for several parts)
  model.stl      all parts combined, for preview and 3D printing
  parts/*.stl    one STL per part (for coloured previews)
  info.json      bounding box, volume, parts, interferences between parts
Exits non-zero and prints a traceback if anything fails.
This file is executed as a subprocess by runner.py, never imported.
"""

import json
import re
import runpy
import sys
import traceback
from pathlib import Path


def _solids_of(cq, obj) -> list:
    """All solids in a Workplane or Shape."""
    if isinstance(obj, cq.Workplane):
        shapes = [v for v in obj.vals() if isinstance(v, cq.Shape)]
    elif isinstance(obj, cq.Shape):
        shapes = [obj]
    else:
        raise TypeError(f"Expected a cq.Workplane or cq.Shape, got {type(obj).__name__}.")
    solids = []
    for s in shapes:
        solids.extend(s.Solids() or [])
    return solids


def _collect_parts(cq, result) -> tuple[list[dict], bool]:
    """Normalize `result` to a list of {"name", "shape", "color"}. Returns (parts, is_assembly)."""
    if isinstance(result, cq.Assembly):
        parts = []

        def walk(assy, parent_loc):
            loc = parent_loc * assy.loc
            if assy.obj is not None:
                solids = _solids_of(cq, assy.obj)
                color = assy.color.toTuple() if assy.color is not None else None
                for i, s in enumerate(solids):
                    name = assy.name if len(solids) == 1 else f"{assy.name}_{i + 1}"
                    parts.append({"name": name, "shape": s.moved(loc), "color": color})
            for child in assy.children:
                walk(child, loc)

        walk(result, cq.Location())
        return parts, True

    if isinstance(result, dict):
        items = list(result.items())
    elif isinstance(result, (list, tuple)):
        items = [(f"part_{i + 1}", obj) for i, obj in enumerate(result)]
    else:
        items = [("part", result)]

    parts = []
    for base_name, obj in items:
        solids = _solids_of(cq, obj)
        for i, s in enumerate(solids):
            name = base_name if len(solids) == 1 else f"{base_name}_{i + 1}"
            parts.append({"name": str(name), "shape": s, "color": None})
    return parts, len(parts) > 1


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:60] or "part"


def main() -> int:
    script, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    try:
        import cadquery as cq

        namespace = runpy.run_path(str(script), run_name="__cad__")
        result = namespace.get("result")
        if result is None:
            raise ValueError("The script did not assign the final part or assembly to a variable named `result`.")

        parts, is_assembly = _collect_parts(cq, result)
        if not parts:
            raise ValueError("`result` contains no solid geometry.")

        for p in parts:
            if not p["shape"].isValid():
                raise ValueError(f"Part '{p['name']}' is not a valid solid (check fillets and boolean operations).")
            if p["shape"].Volume() <= 0:
                raise ValueError(f"Part '{p['name']}' has zero volume.")

        compound = cq.Compound.makeCompound([p["shape"] for p in parts])

        # STEP: keep names (and colours) when there are several parts.
        if isinstance(result, cq.Assembly):
            result.export(str(out_dir / "model.step"), exportType="STEP")
        elif len(parts) > 1:
            assy = cq.Assembly(name="model")
            for p in parts:
                assy.add(p["shape"], name=p["name"])
            assy.export(str(out_dir / "model.step"), exportType="STEP")
        else:
            cq.exporters.export(parts[0]["shape"], str(out_dir / "model.step"))

        cq.exporters.export(compound, str(out_dir / "model.stl"), tolerance=0.05, angularTolerance=0.1)

        parts_dir = out_dir / "parts"
        parts_dir.mkdir(exist_ok=True)
        part_info = []
        for i, p in enumerate(parts):
            fname = f"{i + 1:02d}_{_safe(p['name'])}.stl"
            cq.exporters.export(p["shape"], str(parts_dir / fname), tolerance=0.05, angularTolerance=0.1)
            bb = p["shape"].BoundingBox()
            part_info.append({
                "name": p["name"],
                "file": f"parts/{fname}",
                "volume": p["shape"].Volume(),
                "bbox": {"x": round(bb.xlen, 3), "y": round(bb.ylen, 3), "z": round(bb.zlen, 3)},
                "color": p["color"],
            })

        # Interference check: overlapping parts are usually a design error in an assembly.
        interferences = []
        if 1 < len(parts) <= 15:
            for i in range(len(parts)):
                for j in range(i + 1, len(parts)):
                    try:
                        common = parts[i]["shape"].intersect(parts[j]["shape"])
                        vol = common.Volume() if common is not None else 0.0
                    except Exception:
                        continue
                    if vol > 1e-3:
                        interferences.append({"a": parts[i]["name"], "b": parts[j]["name"], "volume": round(vol, 3)})

        bb = compound.BoundingBox()
        info = {
            "bbox": {"x": round(bb.xlen, 3), "y": round(bb.ylen, 3), "z": round(bb.zlen, 3)},
            "volume": sum(p["volume"] for p in part_info),
            "is_assembly": is_assembly,
            "parts": part_info,
            "interferences": interferences,
        }
        (out_dir / "info.json").write_text(json.dumps(info))
        return 0
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
