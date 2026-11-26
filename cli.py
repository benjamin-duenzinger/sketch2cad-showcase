"""Command-line entry point. All results are stored in a project file (projects/<name>.s2cad).

Examples:
    # new project from a sketch and a description (text or text file)
    python cli.py -p "Motor plate" -s examples/plate_sketch.png -d "NEMA 17 mount, 8 mm thick"
    python cli.py -p "Motor plate" -s examples/plate_sketch.png --description-file spec.txt --attach datasheet.pdf

    # improve the latest version of an existing project
    python cli.py -p "Motor plate" --refine "make the bore 30 mm"
    python cli.py -p "Motor plate" --refine "match this sketch" --refine-attach new_sketch.png

    python cli.py --list                    # list projects
    python cli.py --set-balance 9.80        # balance shown in the Console
    python cli.py --balance
"""

import argparse
from pathlib import Path

from dotenv import load_dotenv

from sketch2cad import GenerationResult, Ledger, Project, generate_cad, make_attachment, refine_cad
from sketch2cad.attachments import read_text_upload
from sketch2cad.ledger import CONSOLE_URL
from sketch2cad.providers import AVAILABLE_MODELS, get_provider


def print_usage(result: GenerationResult) -> None:
    print(
        f"  Model calls: {result.model_calls}   Fix attempts: {result.fix_attempts}\n"
        f"  Tokens: {result.input_tokens:,} in ({result.cache_read_tokens:,} from cache) / "
        f"{result.output_tokens:,} out\n"
        f"  Cost: ${result.cost_usd:.4f}"
    )
    if result.ok and len(result.run.parts) > 1:
        print("  " + result.run.summary().replace("\n", "\n  "))


def print_balance(ledger: Ledger) -> None:
    est = ledger.estimate()
    if not est.known:
        print(f"Balance unknown. Look it up at {CONSOLE_URL} (Settings -> Billing) and run: python cli.py --set-balance <amount>")
        return
    print(
        f"Estimated balance: ${est.remaining_usd:.2f}  "
        f"(${est.start_usd:.2f} entered {est.set_at}, ${est.spent_since_usd:.4f} spent in {est.runs_since} runs since)"
    )


def find_project(name: str) -> Project | None:
    for p in Project.list_projects():
        if p["name"].lower() == name.lower() or p["path"].stem.lower() == name.lower():
            return Project.load(p["path"])
    return None


def attachments_from(paths: list[Path]):
    return [make_attachment(p.name, p.read_bytes()) for p in paths]


def main() -> None:
    load_dotenv(Path(__file__).parent / ".env")
    parser = argparse.ArgumentParser(description="Turn a sketch + description into a CAD model.")
    parser.add_argument("--project", "-p", help="Project name (created if it does not exist)")
    parser.add_argument("--description", "-d", help="What the design is for, with dimensions")
    parser.add_argument("--description-file", type=Path, help="Read the description from a text file")
    parser.add_argument("--notes", help="Additional information")
    parser.add_argument("--sketch", "-s", type=Path, help="Sketch image (PNG/JPEG/WEBP)")
    parser.add_argument("--attach", "-a", type=Path, action="append", default=[],
                        help="Additional file for the project: image, PDF or text (repeatable)")
    parser.add_argument("--refine", "-r", action="append", default=[],
                        help="Change request applied to the latest version (repeat for several rounds)")
    parser.add_argument("--refine-file", type=Path, help="Read one change request from a text file")
    parser.add_argument("--refine-attach", type=Path, action="append", default=[],
                        help="File attached to the first change request, e.g. a new sketch (repeatable)")
    parser.add_argument("--model", "-m", default="Claude Opus 5.5", choices=list(AVAILABLE_MODELS))
    parser.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--no-review", action="store_true", help="Skip the visual self-review step")
    parser.add_argument("--list", action="store_true", help="List projects and exit")
    parser.add_argument("--set-balance", type=float, metavar="USD", help="Enter your current Console balance")
    parser.add_argument("--balance", action="store_true", help="Show the estimated balance and exit")
    args = parser.parse_args()

    ledger = Ledger()
    if args.list:
        for p in Project.list_projects():
            print(f"{p['name']:<40} {p['versions']:>3} version(s)   updated {p['updated']}   {p['path'].name}")
        return
    if args.set_balance is not None:
        ledger.set_balance(args.set_balance)
        print(f"Balance set to ${args.set_balance:.2f}")
    if args.balance or args.set_balance is not None:
        print_balance(ledger)
        return

    description = args.description or ""
    if args.description_file:
        description = read_text_upload(args.description_file.read_bytes())
    refinements = list(args.refine)
    if args.refine_file:
        refinements.insert(0, read_text_upload(args.refine_file.read_bytes()))
    has_new_input = bool(description or args.sketch or args.attach or args.notes)
    if not has_new_input and not refinements:
        parser.error("give a description, sketch or files to generate, or --refine to improve a project")

    # --- open or create the project ---
    project = find_project(args.project) if args.project else None
    if project is None:
        name = args.project or (description[:40] if description else "untitled")
        project = Project.new(name)
        print(f"Created project '{project.name}' -> {project.path}")
    else:
        print(f"Opened project '{project.name}' ({len(project.versions)} versions)")
    if description:
        project.inputs.description = description
    if args.notes:
        project.inputs.extra_text = args.notes
    if args.sketch:
        project.inputs.sketch = make_attachment(args.sketch.name, args.sketch.read_bytes())
    if args.attach:
        project.add_attachments(attachments_from(args.attach))
    project.save()

    provider = get_provider(args.model, effort=args.effort)
    log = lambda s: print(f"[{s.kind}] {s.detail}")
    total = 0.0

    # --- generate (when new inputs were given, or the project has no versions yet) ---
    if has_new_input or not project.versions:
        v = project.next_version
        print(f"\n--- Generating v{v}")
        result = generate_cad(project.inputs, provider, project.work_dir(v), version=v,
                              self_review=not args.no_review, on_step=log)
        project.add_version(result, "generate")
        ledger.record_result(result, "generate", f"{project.name}: v{v}")
        print_usage(result)
        total += result.cost_usd

    # --- refinements, each based on the newest successful version ---
    for i, instruction in enumerate(refinements):
        good = [r for r in project.versions if r.ok]
        if not good:
            print("No successful version to refine.")
            break
        base = good[-1]
        v = project.next_version
        files = attachments_from(args.refine_attach) if i == 0 else []
        print(f"\n--- v{v} from v{base.version}: {instruction}")
        result = refine_cad(project.refine_base(base), instruction, provider, project.work_dir(v), version=v,
                            attachments=files, self_review=not args.no_review, on_step=log)
        project.add_version(result, "refine", based_on=base.version, instruction=instruction, request_files=files)
        ledger.record_result(result, "refine", f"{project.name}: v{v}")
        print_usage(result)
        total += result.cost_usd

    last = project.versions[-1]
    print()
    print(f"{'Done' if last.ok else 'Failed: ' + last.error} - latest: {last.label()}")
    print(f"Project file: {project.path}   (working files: {project.work_dir(last.version)})")
    print(f"Cost of this command: ${total:.4f}   Project total: ${project.total_cost():.4f}")
    print_balance(ledger)
    if not last.ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
