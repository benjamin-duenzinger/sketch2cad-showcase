"""Streamlit web UI.  Run with:  streamlit run app.py   (or double-click start.bat)"""

from pathlib import Path

import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from sketch2cad import Ledger, Project, apikey, generate_cad, make_attachment, refine_cad
from sketch2cad.attachments import TEXT_UPLOAD_TYPES, UPLOAD_TYPES, read_text_upload
from sketch2cad.ledger import CONSOLE_URL
from sketch2cad.project import seed_examples
from sketch2cad.pricing import cost_usd
from sketch2cad.providers import AVAILABLE_MODELS, Usage, get_provider
from sketch2cad.render import load_mesh, part_color

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
st.set_page_config(page_title="sketch2cad", page_icon="📐", layout="wide")

STEP_ICONS = {"generate": "🧠", "refine": "✏️", "run": "⚙️", "fix": "🔧", "review": "👀", "error": "❌"}
IMAGE_UPLOAD_TYPES = ["png", "jpg", "jpeg", "webp"]
ledger = Ledger()
ss = st.session_state


# --- helpers -----------------------------------------------------------------

def open_project(path: Path) -> None:
    ss["project_path"] = str(path)
    ss["selected_version"] = None


def current_project() -> Project | None:
    path = ss.get("project_path")
    if not path or not Path(path).exists():
        return None
    return Project.load(Path(path))


def bump(key: str) -> None:
    """Change a widget key counter - gives a fresh, empty file uploader after its files were stored."""
    ss[key] = ss.get(key, 0) + 1


def mesh_figure(meshes: list[tuple[dict, bytes]]) -> go.Figure:
    fig = go.Figure()
    for i, (part, stl) in enumerate(meshes):
        verts = load_mesh(stl).reshape(-1, 3).astype(float)
        idx = list(range(len(verts)))
        r, g, b = (int(c * 255) for c in part_color(i, part.get("color")))
        fig.add_trace(go.Mesh3d(
            # Plain lists: plotly's binary (bdata) encoding of numpy arrays is not decoded for mesh3d here.
            x=verts[:, 0].tolist(), y=verts[:, 1].tolist(), z=verts[:, 2].tolist(),
            i=idx[0::3], j=idx[1::3], k=idx[2::3],
            color=f"rgb({r},{g},{b})", flatshading=True, name=part["name"], showlegend=len(meshes) > 1,
            lighting=dict(ambient=0.45, diffuse=0.8, specular=0.2),
        ))
    fig.update_layout(
        scene=dict(aspectmode="data", xaxis_title="X (mm)", yaxis_title="Y (mm)", zaxis_title="Z (mm)",
                   camera=dict(eye=dict(x=1.3, y=1.3, z=0.9))),
        margin=dict(l=0, r=0, t=30, b=0), height=560,
        legend=dict(itemclick="toggle", font=dict(size=11), y=0.95),
    )
    return fig


def mm(value: float) -> str:
    """Format a length for display: 800.002 -> '800', 12.25 -> '12.3'."""
    return f"{value:,.1f}".rstrip("0").rstrip(".")


def size(bbox: dict) -> str:
    return f"{mm(bbox['x'])} × {mm(bbox['y'])} × {mm(bbox['z'])} mm"


def progress_box(label: str):
    status = st.status(label, expanded=True)

    def on_step(step):
        with status:
            st.write(f"{STEP_ICONS.get(step.kind, '•')} {step.detail.splitlines()[0]}")
            if step.kind == "run" and "failed" in step.detail:
                st.code(step.detail, language="text")

    return status, on_step


# --- Sidebar: project, settings, balance -----------------------------------------

seed_examples()  # first start: copy the bundled example projects
projects = Project.list_projects()

# Deep link: http://localhost:8501/?project=<file name without .s2cad> opens that project.
if (wanted := st.query_params.get("project")) and "project_path" not in ss:
    for p in projects:
        if p["path"].stem == wanted:
            open_project(p["path"])

with st.sidebar:
    st.header("Project")
    if projects:
        paths = [str(p["path"]) for p in projects]
        labels = {str(p["path"]): f"{p['name']}  ·  {p['versions']} version(s)" for p in projects}
        current = ss.get("project_path")
        choice = st.selectbox("Open project", paths, index=paths.index(current) if current in paths else None,
                              format_func=lambda p: labels[p], placeholder="Choose a project")
        if choice and choice != current:
            open_project(Path(choice))
            st.rerun()
    with st.popover("➕ New project", use_container_width=True):
        new_name = st.text_input("Project name", placeholder="e.g. NEMA 17 motor mount")
        if st.button("Create project", type="primary", disabled=not new_name.strip()):
            open_project(Project.new(new_name).path)
            st.rerun()

    st.divider()
    st.header("Model settings")
    model_label = st.selectbox("Model", list(AVAILABLE_MODELS),
                               help="Any model behind the ModelProvider interface can be added here.")
    effort = st.select_slider("Reasoning effort", ["low", "medium", "high", "xhigh", "max"], value="high",
                              help="More effort: more careful designs, more output tokens, higher cost.")
    max_fixes = st.slider("Max fix attempts", 0, 5, 3,
                          help="How often the error message goes back to the model if the code fails.")
    self_review = st.toggle("Visual self-review", value=True,
                            help="Render the result and let the model check it against the requirements.")

    st.divider()
    api_key = apikey.current()
    if api_key is None:
        st.header("API key")
        st.caption(f"Needed to generate designs. Create one in the [Console]({CONSOLE_URL}) under "
                   "API keys. The example projects work without a key.")
    with st.expander(f"API key · {apikey.masked(api_key)}" if api_key else "Enter API key",
                     expanded=api_key is None):
        new_key = st.text_input("Anthropic API key", type="password", placeholder="sk-ant-...",
                                key="key_in", label_visibility="collapsed")
        # Not disabled while empty: Streamlit only registers typed text on Enter or blur, and the
        # click itself does that, so a pasted key is already available when this runs.
        if st.button("Save key", type="primary" if api_key is None else "secondary", use_container_width=True):
            with st.spinner("Checking the key..."):
                problem = apikey.check(new_key.strip()) if new_key.strip() else "Paste your API key first."
            if problem:
                st.error(problem)
            else:
                apikey.save(new_key.strip())
                st.rerun()
        st.caption("Stored only in the local `.env` file on this computer. It is never committed to git.")
        if api_key and st.button("Remove key", use_container_width=True):
            apikey.remove()
            st.rerun()

    est = ledger.estimate()
    with st.expander(f"API balance · ${est.remaining_usd:.2f}" if est.known else "API balance"):
        if est.known:
            st.caption(f"${est.start_usd:.2f} entered on {est.set_at[:10]}, minus ${est.spent_since_usd:.3f} "
                       f"spent in {est.runs_since} runs since.")
        st.caption(
            f"The API cannot report the prepaid balance, so copy it from the [Console]({CONSOLE_URL}) "
            "(Settings → Billing). The app then subtracts the cost of every run."
        )
        new_balance = st.number_input("Current balance (USD)", min_value=0.0, step=1.0, format="%.2f", key="bal_in")
        if st.button("Save balance", key="bal_save"):
            ledger.set_balance(new_balance)
            st.rerun()


# --- No project open ---------------------------------------------------------------

st.title("📐 sketch2cad")
project = current_project()
if project is None:
    st.markdown("#### From a hand sketch and a short description to an editable CAD model")
    st.write("The language model writes **CadQuery code, not CAD files**. The code runs on the OpenCascade "
             "geometry kernel, errors go back to the model, and the model checks pictures of its own result. "
             "You get a STEP file for any CAD tool, an STL, and the parametric Python script.")
    h1, h2, h3 = st.columns(3)
    h1.markdown("**1 · Describe**  \nWhat the part has to do, key dimensions, a sketch or photo, datasheets.")
    h2.markdown("**2 · Generate**  \nThe model writes code, runs it, repairs errors and reviews the result.")
    h3.markdown("**3 · Improve**  \nSend change requests in plain language. Every change is a new version.")
    st.write("")
    if api_key is None:
        st.info("Open one of the example projects to look around. To generate your own designs, "
                "enter an Anthropic API key in the sidebar.")

    c_new, c_open = st.columns(2)
    with c_new, st.form("create_project"):
        st.markdown("**New project**")
        name = st.text_input("Project name", placeholder="e.g. NEMA 17 motor mount")
        if st.form_submit_button("Create project", type="primary") and name.strip():
            open_project(Project.new(name).path)
            st.rerun()
    with c_open:
        if projects:
            st.markdown("**Recent projects**")
            for p in projects[:5]:
                if st.button(f"{p['name']}  ·  {p['versions']} version(s)", key=f"open_{p['path'].stem}",
                             use_container_width=True):
                    open_project(p["path"])
                    st.rerun()
    st.stop()

pkey = project.path.stem  # namespaces widget keys per project
st.subheader(project.name)
st.caption(f"{len(project.versions)} version(s) · total cost ${project.total_cost():.2f} · "
           f"saved in `{project.path.relative_to(ROOT)}`")


# --- Inputs --------------------------------------------------------------------------

with st.expander("Inputs: description, sketch and files", expanded=not project.versions):
    desc_key, notes_key = f"desc_{pkey}", f"notes_{pkey}"
    ss.setdefault(desc_key, project.inputs.description)
    ss.setdefault(notes_key, project.inputs.extra_text)

    # A description loaded from a text file replaces the text area content.
    up_key = f"desc_file_{pkey}_{ss.get('desc_file_n', 0)}"
    desc_file = st.file_uploader("Load the description from a text file (optional)", type=TEXT_UPLOAD_TYPES, key=up_key)
    if desc_file is not None:
        ss[desc_key] = read_text_upload(desc_file.getvalue())
        project.inputs.description = ss[desc_key]
        project.save()
        bump("desc_file_n")
        st.rerun()

    def save_texts():
        """Store edited text in the project file right away, so switching projects loses nothing."""
        p = current_project()
        if p is not None:
            p.inputs.description, p.inputs.extra_text = ss[desc_key], ss[notes_key]
            p.save()

    st.text_area("Description: what the design is for, plus key dimensions in mm", height=150, key=desc_key,
                 on_change=save_texts,
                 placeholder="e.g. Bracket to mount a 40 mm fan to a 2020 aluminium extrusion. 3 mm sheet, "
                             "two M5 holes for the extrusion (20 mm apart), fan holes on a 32 mm square pattern.")
    st.text_area("Additional information (optional)", height=80, key=notes_key, on_change=save_texts,
                 placeholder="Material, manufacturing method, mating parts, things to avoid ...")

    c_sketch, c_files = st.columns(2)
    with c_sketch:
        st.markdown("**Sketch**")
        if project.inputs.sketch:
            st.image(project.inputs.sketch.data, caption=project.inputs.sketch.name, width=260)
            if st.button("Remove sketch", key=f"rm_sketch_{pkey}"):
                project.inputs.sketch = None
                project.save()
                st.rerun()
        sk = st.file_uploader("Upload or replace the sketch", type=IMAGE_UPLOAD_TYPES,
                              key=f"sketch_{pkey}_{ss.get('sketch_n', 0)}")
        if sk is not None:
            project.inputs.sketch = make_attachment(sk.name, sk.getvalue())
            project.save()
            bump("sketch_n")
            st.rerun()
    with c_files:
        st.markdown("**Additional files**")
        st.caption("Reference images, datasheets (PDF) or text files. They are sent to the model with every request.")
        for a in project.inputs.attachments:
            fc1, fc2 = st.columns([5, 1])
            fc1.write(f"📎 {a.name} ({a.kind}, {len(a.data) / 1024:.0f} KB)")
            if fc2.button("✕", key=f"rm_{pkey}_{a.name}", help=f"Remove {a.name}"):
                project.remove_attachment(a.name)
                project.save()
                st.rerun()
        extra = st.file_uploader("Add files", type=UPLOAD_TYPES, accept_multiple_files=True,
                                 key=f"files_{pkey}_{ss.get('files_n', 0)}")
        if extra:
            try:
                project.add_attachments([make_attachment(f.name, f.getvalue()) for f in extra])
                project.save()
            except ValueError as e:
                st.error(str(e))
            bump("files_n")
            st.rerun()

    has_input = bool(ss[desc_key].strip() or ss[notes_key].strip() or project.inputs.sketch or project.inputs.attachments)
    if api_key is None:
        st.caption("Enter an API key in the sidebar to generate.")
    if st.button(f"Generate v{project.next_version} from these inputs", type="primary",
                 disabled=not has_input or api_key is None):
        project.inputs.description = ss[desc_key]
        project.inputs.extra_text = ss[notes_key]
        project.save()
        version = project.next_version
        provider = get_provider(model_label, effort=effort)
        status, on_step = progress_box(f"Generating v{version}...")
        result = generate_cad(project.inputs, provider, project.work_dir(version), version=version,
                              max_fix_attempts=max_fixes, self_review=self_review, on_step=on_step)
        project.add_version(result, "generate")
        ledger.record_result(result, "generate", f"{project.name}: v{version}")
        status.update(label="Done" if result.ok else "Failed", state="complete" if result.ok else "error")
        ss["selected_version"] = version
        st.rerun()


# --- Results -------------------------------------------------------------------------

if not project.versions:
    st.info("No versions yet. Fill in the inputs above and generate the first version.")
    st.stop()

st.divider()
numbers = [v.version for v in project.versions][::-1]  # newest first
selected = ss.get("selected_version")
if selected not in numbers:
    selected = numbers[0]
labels = {v.version: v.label() for v in project.versions}
selected = st.selectbox("Version", numbers, index=numbers.index(selected), format_func=lambda n: labels[n])
ss["selected_version"] = selected
rec = project.version(selected)

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Model calls", rec.model_calls)
m2.metric("Fix attempts", rec.fix_attempts)
m3.metric("Input tokens", f"{rec.input_tokens:,}", help=f"{rec.cache_read_tokens:,} read from cache")
m4.metric("Output tokens", f"{rec.output_tokens:,}", help="Includes the model's reasoning")
m5.metric("Cost", f"${rec.cost_usd:.4f}")
with st.expander("Details per model call"):
    st.table([
        {
            "Step": u["purpose"], "Model": u["model"], "Input": u["input_tokens"],
            "Cache write": u["cache_write_tokens"], "Cache read": u["cache_read_tokens"],
            "Output": u["output_tokens"],
            "Cost (USD)": f"{cost_usd(Usage(**u), rec.model):.4f}",
        }
        for u in rec.usages
    ])
    st.caption("Costs are calculated from list prices in sketch2cad/pricing.py.")

if rec.kind == "refine":
    st.caption(f"Change request (based on v{rec.based_on}): {rec.instruction}"
               + (f" · files: {', '.join(rec.request_files)}" if rec.request_files else ""))

if not rec.ok:
    st.error(rec.error)
    code = project.code(rec)
    if code:
        with st.expander("Last generated code"):
            st.code(code, language="python")
    st.stop()

n_parts = len(rec.parts)
kind = f"assembly of {n_parts} parts" if n_parts > 1 else "single part"
st.success(f"v{rec.version} · {kind} · size {size(rec.bbox)} · volume {rec.volume / 1000:,.1f} cm³")
if rec.interferences:
    st.warning("Overlapping parts: " + ", ".join(f"{i['a']} ↔ {i['b']} ({i['volume']:.1f} mm³)" for i in rec.interferences))

tab3d, tabviews, tabcode, tabparts, tabsteps = st.tabs(["3D view", "Rendered views", "CadQuery code", "Parts", "Steps"])
with tab3d:
    st.plotly_chart(mesh_figure(project.part_meshes(rec)), use_container_width=True)
    if n_parts > 1:
        st.caption("Click a part name in the legend to hide or show it.")
with tabviews:
    views = project.views(rec)
    for c, png in zip(st.columns(len(views)), views):
        c.image(png, use_container_width=True)
with tabcode:
    st.code(project.code(rec), language="python")
with tabparts:
    st.table([{"Part": p["name"], "X (mm)": mm(p["bbox"]["x"]), "Y (mm)": mm(p["bbox"]["y"]),
               "Z (mm)": mm(p["bbox"]["z"]), "Volume (cm³)": f"{p['volume'] / 1000:,.1f}"} for p in rec.parts])
with tabsteps:
    for s in rec.steps:
        st.write(f"{STEP_ICONS.get(s['kind'], '•')} {s['detail'].splitlines()[0]}")

safe = project.path.stem
d1, d2, d3 = st.columns(3)
d1.download_button("⬇ STEP (for CAD tools)", project.file(f"{rec.folder}/model.step"), f"{safe}_v{rec.version}.step", use_container_width=True)
d2.download_button("⬇ STL (for 3D printing)", project.file(f"{rec.folder}/model.stl"), f"{safe}_v{rec.version}.stl", use_container_width=True)
d3.download_button("⬇ CadQuery script", project.code(rec), f"{safe}_v{rec.version}.py", use_container_width=True)


# --- Improve -------------------------------------------------------------------------

st.subheader(f"Improve v{rec.version}")
ckey = f"change_{pkey}_{ss.get('change_n', 0)}"
cf_key = f"change_file_{pkey}_{ss.get('change_n', 0)}"
cfile = st.file_uploader("Load the change request from a text file (optional)", type=TEXT_UPLOAD_TYPES, key=cf_key)
if cfile is not None and not ss.get(f"{cf_key}_loaded"):
    ss[ckey] = read_text_upload(cfile.getvalue())
    ss[f"{cf_key}_loaded"] = True
    st.rerun()
instruction = st.text_area("Change request", key=ckey, height=100,
                           placeholder="e.g. Make the mounting holes 8 mm, add a 1 mm chamfer on the top edges, "
                                       "and add a matching lid as a separate part.")
change_files = st.file_uploader("Attach files to this change (e.g. a new or marked-up sketch, a datasheet)",
                                type=UPLOAD_TYPES, accept_multiple_files=True, key=f"change_att_{pkey}_{ss.get('change_n', 0)}")

new_version = project.next_version
if api_key is None:
    st.caption("Enter an API key in the sidebar to create new versions.")
if st.button(f"Create v{new_version} from v{rec.version}", type="primary",
             disabled=not (instruction.strip() or change_files) or api_key is None):
    try:
        attachments = [make_attachment(f.name, f.getvalue()) for f in change_files or []]
    except ValueError as e:
        st.error(str(e))
        st.stop()
    provider = get_provider(model_label, effort=effort)
    status, on_step = progress_box(f"Creating v{new_version}...")
    result = refine_cad(project.refine_base(rec), instruction, provider, project.work_dir(new_version),
                        version=new_version, attachments=attachments, max_fix_attempts=max_fixes,
                        self_review=self_review, on_step=on_step)
    project.add_version(result, "refine", based_on=rec.version, instruction=instruction.strip(), request_files=attachments)
    ledger.record_result(result, "refine", f"{project.name}: v{new_version}")
    status.update(label="Done" if result.ok else "Failed", state="complete" if result.ok else "error")
    ss["selected_version"] = new_version
    bump("change_n")
    st.rerun()
