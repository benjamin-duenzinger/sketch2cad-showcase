"""Projects: everything that belongs to one design, stored in a single file.

A project file (`projects/<name>.s2cad`) is a ZIP archive:

    project.json                  name, inputs, and one record per version
    inputs/sketch/<file>          the sketch
    inputs/attachments/<file>     additional files (images, PDFs, text)
    versions/v<N>/model.py        generated CadQuery script
    versions/v<N>/model.step      CAD file (with assembly structure)
    versions/v<N>/model.stl       mesh of all parts
    versions/v<N>/parts/*.stl     one mesh per part
    versions/v<N>/view_<i>.png    rendered views
    versions/v<N>/request/<file>  files attached to that change request

`output/<project>/v<N>/` is only a scratch folder used while generating.
"""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .attachments import Attachment
from .pipeline import DesignInput, GenerationResult, RefineBase

ROOT = Path(__file__).resolve().parent.parent
PROJECTS_DIR = ROOT / "projects"
WORK_DIR = ROOT / "output"
EXAMPLES_DIR = ROOT / "examples" / "projects"
EXTENSION = ".s2cad"
FORMAT_VERSION = 1


def seed_examples(directory: Path = PROJECTS_DIR) -> int:
    """On first start, copy the bundled example projects so the app has something to show
    without an API key. Returns the number of projects copied."""
    if directory.exists() and any(directory.glob(f"*{EXTENSION}")):
        return 0
    directory.mkdir(parents=True, exist_ok=True)
    copied = 0
    for src in sorted(EXAMPLES_DIR.glob(f"*{EXTENSION}")):
        shutil.copy2(src, directory / src.name)
        copied += 1
    return copied


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", name.strip()).strip("-")[:50] or "project"


@dataclass
class VersionRecord:
    version: int
    kind: str  # "generate" or "refine"
    created: str
    ok: bool
    error: str = ""
    based_on: int | None = None  # version a refinement started from
    instruction: str = ""
    request_files: list[str] = field(default_factory=list)
    requirements: str = ""
    model: str = ""
    fix_attempts: int = 0
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    usages: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    bbox: dict | None = None
    volume: float = 0.0
    is_assembly: bool = False
    parts: list[dict] = field(default_factory=list)
    interferences: list[dict] = field(default_factory=list)
    n_views: int = 0

    @property
    def folder(self) -> str:
        return f"versions/v{self.version}"

    @property
    def model_calls(self) -> int:
        return len(self.usages)

    def label(self) -> str:
        if self.kind == "generate":
            what = "generated"
        else:
            text = self.instruction if len(self.instruction) <= 50 else self.instruction[:47] + "..."
            what = f"from v{self.based_on}: {text}"
        status = "" if self.ok else " - failed"
        return f"v{self.version} · {what}{status}"


class Project:
    def __init__(self, path: Path, name: str):
        self.path = path
        self.name = name
        self.created = _now()
        self.updated = self.created
        self.inputs = DesignInput()
        self.versions: list[VersionRecord] = []
        self._files: dict[str, bytes] = {}

    # --- create / open / save ---------------------------------------------

    @classmethod
    def new(cls, name: str, directory: Path = PROJECTS_DIR) -> "Project":
        directory.mkdir(parents=True, exist_ok=True)
        base = _slug(name)
        path, n = directory / f"{base}{EXTENSION}", 2
        while path.exists():
            path, n = directory / f"{base}-{n}{EXTENSION}", n + 1
        project = cls(path, name.strip() or base)
        project.save()
        return project

    @classmethod
    def load(cls, path: Path) -> "Project":
        with zipfile.ZipFile(path) as zf:
            files = {n: zf.read(n) for n in zf.namelist()}
        meta = json.loads(files.pop("project.json"))
        project = cls(path, meta["name"])
        project.created, project.updated = meta["created"], meta["updated"]
        project._files = files

        inp = meta["inputs"]
        sketch = None
        if inp.get("sketch"):
            s = inp["sketch"]
            sketch = Attachment(s["name"], files[s["file"]], s["media_type"])
        attachments = [Attachment(a["name"], files[a["file"]], a["media_type"]) for a in inp.get("attachments", [])]
        project.inputs = DesignInput(inp.get("description", ""), inp.get("extra_text", ""), sketch, attachments)

        known = {f.name for f in dataclasses.fields(VersionRecord)}
        project.versions = [VersionRecord(**{k: v for k, v in rec.items() if k in known}) for rec in meta["versions"]]
        return project

    def save(self) -> None:
        self.updated = _now()
        inp = self.inputs
        files = {k: v for k, v in self._files.items() if not k.startswith("inputs/")}

        sketch_meta = None
        if inp.sketch is not None:
            f = f"inputs/sketch/{inp.sketch.name}"
            files[f] = inp.sketch.data
            sketch_meta = {"name": inp.sketch.name, "media_type": inp.sketch.media_type, "file": f}
        att_meta = []
        for a in inp.attachments:
            f = f"inputs/attachments/{a.name}"
            files[f] = a.data
            att_meta.append({"name": a.name, "media_type": a.media_type, "file": f})

        meta = {
            "format": FORMAT_VERSION,
            "name": self.name,
            "created": self.created,
            "updated": self.updated,
            "inputs": {
                "description": inp.description,
                "extra_text": inp.extra_text,
                "sketch": sketch_meta,
                "attachments": att_meta,
            },
            "versions": [dataclasses.asdict(v) for v in self.versions],
        }

        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(EXTENSION + ".tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("project.json", json.dumps(meta, indent=2))
            for name, data in sorted(files.items()):
                zf.writestr(name, data)
        tmp.replace(self.path)  # atomic: a crash never leaves a half-written project
        self._files = files

    @staticmethod
    def list_projects(directory: Path = PROJECTS_DIR) -> list[dict]:
        """Projects in the folder, most recently changed first."""
        out = []
        for path in directory.glob(f"*{EXTENSION}"):
            try:
                with zipfile.ZipFile(path) as zf:
                    meta = json.loads(zf.read("project.json"))
                out.append({"path": path, "name": meta["name"], "updated": meta["updated"],
                            "versions": len(meta["versions"])})
            except (zipfile.BadZipFile, KeyError, json.JSONDecodeError):
                continue
        return sorted(out, key=lambda p: p["updated"], reverse=True)

    # --- inputs ---------------------------------------------------------------

    def add_attachments(self, attachments: list[Attachment]) -> None:
        """Add files; a file with the same name replaces the old one."""
        names = {a.name for a in attachments}
        self.inputs.attachments = [a for a in self.inputs.attachments if a.name not in names] + list(attachments)

    def remove_attachment(self, name: str) -> None:
        self.inputs.attachments = [a for a in self.inputs.attachments if a.name != name]

    # --- versions -------------------------------------------------------------

    @property
    def next_version(self) -> int:
        return max((v.version for v in self.versions), default=0) + 1

    def work_dir(self, version: int) -> Path:
        return WORK_DIR / self.path.stem / f"v{version}"

    def version(self, number: int) -> VersionRecord:
        return next(v for v in self.versions if v.version == number)

    def file(self, path: str) -> bytes | None:
        return self._files.get(path)

    def code(self, rec: VersionRecord) -> str:
        data = self.file(f"{rec.folder}/model.py")
        return data.decode("utf-8") if data else ""

    def views(self, rec: VersionRecord) -> list[bytes]:
        return [self._files[f"{rec.folder}/view_{i}.png"] for i in range(rec.n_views)]

    def part_meshes(self, rec: VersionRecord) -> list[tuple[dict, bytes]]:
        return [(p, self._files[f"{rec.folder}/{p['file']}"]) for p in rec.parts if f"{rec.folder}/{p['file']}" in self._files]

    def refine_base(self, rec: VersionRecord) -> RefineBase:
        """Refinements always use the project's current inputs plus that version's code."""
        return RefineBase(self.inputs.to_message(), rec.requirements, self.code(rec))

    def add_version(self, result: GenerationResult, kind: str, based_on: int | None = None,
                    instruction: str = "", request_files: list[Attachment] | None = None) -> VersionRecord:
        """Store a finished (or failed) run in the project and save the file."""
        request_files = request_files or []
        run = result.run if result.ok else None
        rec = VersionRecord(
            version=result.version,
            kind=kind,
            created=_now(),
            ok=result.ok,
            error=result.error,
            based_on=based_on,
            instruction=instruction,
            request_files=[a.name for a in request_files],
            requirements=result.requirements,
            model=result.requested_model,
            fix_attempts=result.fix_attempts,
            cost_usd=round(result.cost_usd, 6),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cache_read_tokens=result.cache_read_tokens,
            usages=[dataclasses.asdict(u) for u in result.usages],
            steps=[{"kind": s.kind, "detail": s.detail} for s in result.steps],
            bbox=run.bbox if run else None,
            volume=run.volume if run else 0.0,
            is_assembly=run.is_assembly if run else False,
            parts=run.parts if run else [],
            interferences=run.interferences if run else [],
            n_views=len(result.renders),
        )
        folder = rec.folder
        if result.code:
            self._files[f"{folder}/model.py"] = result.code.encode("utf-8")
        if run:
            src = result.out_dir
            for name in ("model.step", "model.stl"):
                self._files[f"{folder}/{name}"] = (src / name).read_bytes()
            for p in run.parts:
                self._files[f"{folder}/{p['file']}"] = (src / p["file"]).read_bytes()
            for i, png in enumerate(result.renders):
                self._files[f"{folder}/view_{i}.png"] = png
        for a in request_files:
            self._files[f"{folder}/request/{a.name}"] = a.data

        self.versions.append(rec)
        self.save()
        return rec

    def total_cost(self) -> float:
        return sum(v.cost_usd for v in self.versions)
