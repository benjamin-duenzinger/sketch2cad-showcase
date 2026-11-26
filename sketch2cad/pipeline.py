"""Core pipeline: user input -> model writes CadQuery code -> run -> fix -> self-review.

    1. Ask the model for a CadQuery script.
    2. Run it in a subprocess. If it fails, send the error back and ask for a fix.
    3. Once it runs, render the result and show the renders to the model next to
       the sketch. The model either confirms ("OK") or sends a corrected script.

`refine_cad` takes a finished version plus a change request (text and optional
files) and runs steps 2-3 again on the updated script, producing a new version.
"""

from __future__ import annotations

import dataclasses
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import prompts
from .attachments import Attachment
from .pricing import cost_usd
from .providers import Document, Image, Message, ModelProvider, ProviderError, Usage
from .render import render_views
from .runner import RunResult, run_cad_code

_CODE_BLOCK = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)


# --- Inputs ------------------------------------------------------------------

@dataclass
class DesignInput:
    """Everything the user provides for a design."""

    description: str = ""
    extra_text: str = ""
    sketch: Attachment | None = None
    attachments: list[Attachment] = field(default_factory=list)

    def requirements(self) -> str:
        parts = [self.description.strip() or "(no description - follow the sketch)"]
        if self.extra_text.strip():
            parts.append(self.extra_text.strip())
        parts += [f'(see attached file "{a.name}")' for a in self.attachments]
        return "\n".join(parts)

    def to_message(self) -> Message:
        text = prompts.INITIAL_REQUEST.format(description=self.description.strip() or "(none)")
        if self.extra_text.strip():
            text += prompts.ADDITIONAL_INFO.format(text=self.extra_text.strip())
        return attach(text, self.attachments, sketch=self.sketch)


def attach(text: str, attachments: list[Attachment], sketch: Attachment | None = None) -> Message:
    """Build a user message: images and PDFs as blocks, text files inline."""
    images: list[Image] = []
    documents: list[Document] = []
    if sketch is not None:
        images.append(Image(sketch.data, sketch.media_type))
    for a in attachments:
        if a.kind == "image":
            images.append(Image(a.data, a.media_type))
        elif a.kind == "pdf":
            documents.append(Document(a.data, a.media_type, a.name))
        else:
            text += prompts.ATTACHED_TEXT_FILE.format(name=a.name, content=a.text())

    has_extra_images = any(a.kind == "image" for a in attachments)
    if sketch is not None:
        text += prompts.SKETCH_NOTE.format(more=prompts.MORE_IMAGES_NOTE if has_extra_images else "")
    elif has_extra_images:
        text += prompts.ONLY_REFERENCE_IMAGES_NOTE
    else:
        text += prompts.NO_SKETCH_NOTE
    return Message("user", text, images, documents)


@dataclass
class RefineBase:
    """What a refinement starts from: the original request, the requirements so far and the code."""

    request: Message
    requirements: str
    code: str


# --- Results -----------------------------------------------------------------

@dataclass
class Step:
    kind: str  # "generate", "run", "fix", "review", "refine", "error"
    detail: str
    code: str = ""


@dataclass
class GenerationResult:
    ok: bool
    version: int = 1
    code: str = ""
    run: RunResult | None = None
    out_dir: Path | None = None
    renders: list[bytes] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    error: str = ""
    usages: list[Usage] = field(default_factory=list)
    fix_attempts: int = 0
    requested_model: str = ""
    request: Message | None = None
    requirements: str = ""

    def base(self) -> RefineBase:
        if not self.ok or self.request is None:
            raise ValueError("Only a successfully generated design can be refined.")
        return RefineBase(self.request, self.requirements, self.code)

    @property
    def model_calls(self) -> int:
        return len(self.usages)

    @property
    def input_tokens(self) -> int:
        return sum(u.total_input for u in self.usages)

    @property
    def output_tokens(self) -> int:
        return sum(u.output_tokens for u in self.usages)

    @property
    def cache_read_tokens(self) -> int:
        return sum(u.cache_read_tokens for u in self.usages)

    @property
    def cost_usd(self) -> float:
        return sum(cost_usd(u, self.requested_model) for u in self.usages)


def extract_code(reply: str) -> str | None:
    blocks = _CODE_BLOCK.findall(reply)
    return blocks[-1].strip() + "\n" if blocks else None


# --- The loop ----------------------------------------------------------------

class _Session:
    """One generation or refinement run: holds the chat history and does the logging."""

    def __init__(self, provider: ModelProvider, result: GenerationResult, on_step):
        self.provider = provider
        self.result = result
        self.on_step = on_step
        self.history: list[Message] = []

    def log(self, kind: str, detail: str, code: str = "") -> None:
        step = Step(kind, detail, code)
        self.result.steps.append(step)
        if self.on_step:
            self.on_step(step)

    def ask(self, purpose: str) -> str:
        completion = self.provider.complete(prompts.SYSTEM_PROMPT, self.history)
        completion.usage.purpose = purpose
        self.result.usages.append(completion.usage)
        self.history.append(Message("assistant", completion.text))
        return completion.text

    @staticmethod
    def _render(run: RunResult) -> list[bytes]:
        return render_views(run.part_stl_paths(), [p.get("color") for p in run.parts])

    def run_and_review(self, code: str, max_fix_attempts: int, self_review: bool) -> None:
        """Steps 2 and 3. Fills in self.result."""
        result, out_dir = self.result, self.result.out_dir

        # --- run, and fix errors ---
        while True:
            run = run_cad_code(code, out_dir)
            if run.ok:
                self.log("run", f"Script ran. {len(run.parts)} part(s), bounding box {run.bbox} mm", code)
                break
            self.log("run", f"Script failed:\n{run.error}", code)
            if result.fix_attempts >= max_fix_attempts:
                result.error = f"Still failing after {max_fix_attempts} fix attempts."
                result.code = code
                self.log("error", result.error)
                return
            result.fix_attempts += 1
            self.log("fix", f"Sending the error back to the model (fix {result.fix_attempts}/{max_fix_attempts})")
            self.history.append(Message("user", prompts.FIX_ERROR_REQUEST.format(error=run.error)))
            code = extract_code(self.ask("fix")) or code

        renders = self._render(run)

        # --- visual self-review ---
        if self_review:
            self.log("review", "Showing renders to the model for a visual check")
            self.history.append(
                Message(
                    "user",
                    prompts.REVIEW_REQUEST.format(
                        bbox=run.bbox, volume=run.volume, parts=run.summary(), requirements=result.requirements
                    ),
                    [Image(png, "image/png") for png in renders],
                )
            )
            reply = self.ask("review")
            revised = extract_code(reply)
            if revised is None:
                self.log("review", "Model confirmed the design meets the requirements")
            else:
                reason = reply.split("```")[0].strip()
                self.log("review", f"Model revised the design: {reason}")
                revised_run = run_cad_code(revised, out_dir / "revised")
                if revised_run.ok:
                    code, run = revised, revised_run
                    renders = self._render(run)
                    self.log("run", f"Revised script ran. {len(run.parts)} part(s), bounding box {run.bbox} mm", code)
                else:
                    self.log("run", "Revised script failed - keeping the previous version", revised)

        # Make sure the top-level output folder holds the final version.
        if run.folder != out_dir:
            for name in ("model.py", "model.step", "model.stl", "info.json"):
                shutil.copyfile(run.folder / name, out_dir / name)
            shutil.rmtree(out_dir / "parts", ignore_errors=True)
            shutil.copytree(run.folder / "parts", out_dir / "parts")
            run = dataclasses.replace(run, step_path=out_dir / "model.step", stl_path=out_dir / "model.stl")
        shutil.rmtree(out_dir / "revised", ignore_errors=True)
        for i, png in enumerate(renders):
            (out_dir / f"view_{i}.png").write_bytes(png)

        result.ok, result.code, result.run, result.renders = True, code, run, renders


def generate_cad(
    inputs: DesignInput,
    provider: ModelProvider,
    out_dir: Path,
    version: int = 1,
    max_fix_attempts: int = 3,
    self_review: bool = True,
    on_step: Callable[[Step], None] | None = None,
) -> GenerationResult:
    """Generate a design from scratch (no earlier versions are sent to the model)."""
    result = GenerationResult(
        ok=False,
        version=version,
        out_dir=out_dir,
        requested_model=getattr(provider, "model", ""),
        requirements=inputs.requirements(),
        request=inputs.to_message(),
    )
    session = _Session(provider, result, on_step)
    session.history.append(result.request)

    try:
        session.log("generate", f"Asking {provider.name} for a CadQuery script")
        code = extract_code(session.ask("generate"))
        if code is None:
            result.error = "The model did not return a code block."
            session.log("error", result.error)
            return result
        session.run_and_review(code, max_fix_attempts, self_review)
    except ProviderError as e:
        result.error = str(e)
        session.log("error", result.error)
    return result


def refine_cad(
    base: RefineBase,
    instruction: str,
    provider: ModelProvider,
    out_dir: Path,
    version: int,
    attachments: list[Attachment] | None = None,
    max_fix_attempts: int = 3,
    self_review: bool = True,
    on_step: Callable[[Step], None] | None = None,
) -> GenerationResult:
    """Apply a change request (text plus optional files) to a finished version."""
    attachments = attachments or []
    instruction = instruction.strip() or "(see the attached files)"
    requirements = f"{base.requirements}\nChange request (v{version}): {instruction}"
    requirements += "".join(f' (see attached file "{a.name}")' for a in attachments)

    result = GenerationResult(
        ok=False,
        version=version,
        out_dir=out_dir,
        requested_model=getattr(provider, "model", ""),
        request=base.request,
        requirements=requirements,
    )
    session = _Session(provider, result, on_step)

    note = ""
    if any(a.kind == "image" for a in attachments):
        note = "\nThe attached images (e.g. a new or marked-up sketch) belong to this change request.\n"
    change = attach(prompts.REFINE_REQUEST.format(instruction=instruction, attachments_note=note), attachments)
    # The sketch remarks are for the initial request, not for a change request.
    for remark in (prompts.NO_SKETCH_NOTE, prompts.ONLY_REFERENCE_IMAGES_NOTE):
        change.text = change.text.replace(remark, "")

    # Compact history: the original request (with the sketch), the current
    # code, and the change. Earlier attempts and renders are left out to save tokens.
    session.history = [
        base.request,
        Message("assistant", prompts.PREVIOUS_RESULT.format(code=base.code)),
        change,
    ]

    try:
        session.log("refine", f"Asking {provider.name} to apply: {instruction}")
        code = extract_code(session.ask("refine"))
        if code is None:
            result.error = "The model did not return a code block."
            session.log("error", result.error)
            return result
        session.run_and_review(code, max_fix_attempts, self_review)
    except ProviderError as e:
        result.error = str(e)
        session.log("error", result.error)
    return result
