import re
from io import BytesIO

import pandas as pd
import streamlit as st
from PIL import Image

from engine import (
    DEFAULT_LAYOUT, LABELS, PDF_AVAILABLE, QR_AVAILABLE, REMBG_AVAILABLE,
    RECORD_FIELDS, SAMPLE_RECORD, TEXT_FIELDS, blank_canvas,
    ensure_starter_template, list_templates, load_background, load_template,
    make_zip, remove_background, render_poster, save_template, slugify,
)
from llm_parser import ai_available, extract

st.set_page_config(page_title="Placement Poster Studio", page_icon="🎓", layout="wide")

st.markdown("""
<style>
.hero {background: linear-gradient(120deg, #0E6BA8, #1B1B1B); padding: 1.4rem 2rem;
       border-radius: 18px; color: white; margin-bottom: 1rem;}
.hero h1 {margin: 0; font-size: 2rem;}
.hero p {margin: .3rem 0 0; opacity: .85;}
.step {font-weight: 600; color: #0E6BA8; margin: .6rem 0 .2rem;}
.badge {display: inline-block; padding: .15rem .6rem; border-radius: 999px;
        background: #E6F2FA; color: #0E6BA8; font-size: .8rem; font-weight: 600;}
.stDownloadButton button, .stButton button {border-radius: 10px;}
</style>
<div class="hero">
  <h1>🎓 Placement Poster Studio</h1>
  <p>Paste the student details, pick a template, and get print-ready posters in seconds.</p>
</div>
""", unsafe_allow_html=True)

ensure_starter_template()

EXAMPLE_MSG = """Name: Amrutha K
Company: MRV Technologies
Role: Software Engineer
Course: B.Tech
Qualification: Bachelor’s Degree
Department: CSE
Batch: 2023 – 2027
Link: https://linkedin.com/in/amrutha-k"""

st.session_state.setdefault("run_id", 0)


# ---------- sidebar: smart features ----------

with st.sidebar:
    st.markdown("### ⚙️ Smart features")

    ai_on = ai_available()
    st.markdown(
        f"{'🟢' if ai_on else '⚪'} **AI message reading** — "
        + ("ready" if ai_on else "add `ANTHROPIC_API_KEY` to enable")
    )
    st.markdown(
        f"{'🟢' if QR_AVAILABLE else '⚪'} **QR codes** — "
        + ("ready" if QR_AVAILABLE else "install `qrcode`")
    )
    st.markdown(
        f"{'🟢' if REMBG_AVAILABLE else '⚪'} **Background removal** — "
        + ("ready" if REMBG_AVAILABLE else "install `rembg`")
    )
    st.markdown(
        f"{'🟢' if PDF_AVAILABLE else '⚪'} **Canva PDF templates** — "
        + ("ready" if PDF_AVAILABLE else "install `pymupdf`")
    )
    st.divider()
    use_ai = st.toggle("Read messy messages with AI", value=ai_on, disabled=not ai_on)
    remove_bg = st.toggle("Remove photo backgrounds", value=False, disabled=not REMBG_AVAILABLE)
    st.caption("Background removal gives students a cut-out look instead of a circle.")


# ---------- helpers ----------

@st.cache_data(show_spinner=False)
def cached_cutout(photo_bytes: bytes) -> bytes:
    return remove_background(photo_bytes)


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def match_photo(name, index, photos, total):
    """Match by filename containing the student's name, else by upload order."""
    if not photos:
        return None
    key = norm(name)
    for p in photos:
        stem = norm(p.name.rsplit(".", 1)[0])
        if key and (key in stem or stem in key):
            return p
    return photos[index] if len(photos) == total else None


def photo_for(p, remove_bg_on):
    """Returns (bytes or None, is_cutout)."""
    if not p:
        return None, False
    data = p.getvalue()
    if remove_bg_on and REMBG_AVAILABLE:
        try:
            return cached_cutout(data), True
        except Exception:
            st.toast(f"Could not remove background from {p.name}", icon="⚠️")
    return data, False


def build_posters(records, bg, layout, photos, remove_bg_on):
    outputs = []
    for i, rec in enumerate(records):
        p = match_photo(rec["name"], i, photos, len(records))
        data, is_cutout = photo_for(p, remove_bg_on)
        poster = render_poster(bg, rec, data, layout, style="cutout" if is_cutout else None)
        buf = BytesIO()
        poster.save(buf, "PNG", dpi=(300, 300))
        fname = f"{i + 1:02d}_{slugify(rec['name'])}.png"
        outputs.append((fname, buf.getvalue()))
    return outputs


def position_controls(prefix, cfg, label, lo, hi):
    """Shared x / y / size sliders for the photo and QR code."""
    return {
        "x": st.slider("Horizontal position", 0.0, 100.0, float(cfg["x"]), 0.5, key=f"{prefix}_x"),
        "y": st.slider("Vertical position", 0.0, 100.0, float(cfg["y"]), 0.5, key=f"{prefix}_y"),
        "size": st.slider(f"{label} size", lo, hi, float(cfg["size"]), 0.5, key=f"{prefix}_size"),
    }


tab_create, tab_templates = st.tabs(["✨ Create posters", "🎨 Templates"])


# ---------------- Create tab ----------------
with tab_create:
    templates = list_templates()
    left, right = st.columns([1, 1], gap="large")

    with left:
        st.markdown('<div class="step">1 · Choose a template</div>', unsafe_allow_html=True)
        tname = st.selectbox("Template", list(templates), label_visibility="collapsed")

        st.markdown('<div class="step">2 · Paste the student details</div>', unsafe_allow_html=True)
        message = st.text_area(
            "Details", height=240, label_visibility="collapsed", placeholder=EXAMPLE_MSG,
        )

        st.markdown('<div class="step">3 · Attach photos (optional)</div>', unsafe_allow_html=True)
        st.caption("Name the files after students (e.g. amrutha.jpg) or upload them in the same order as the list.")
        photos = st.file_uploader(
            "Photos", type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True, label_visibility="collapsed",
        )

        if st.button("✨ Extract details", type="primary", use_container_width=True):
            spinner_text = "Reading the message with AI..." if use_ai and ai_on else "Reading the message..."
            with st.spinner(spinner_text):
                recs, method, warning = extract(message, use_ai)
            if recs:
                st.session_state.records_df = pd.DataFrame(recs)[RECORD_FIELDS]
                st.session_state.run_id += 1
                st.session_state.outputs = None
                st.session_state.method = method
                if warning:
                    st.warning(warning)
            else:
                st.warning(
                    "No students found. Use lines like `Name: Amrutha K`, "
                    "with a blank line between students."
                )

    with right:
        df = st.session_state.get("records_df")
        if df is None:
            st.info("Your review table and live preview will appear here once you extract the details.")
        else:
            st.markdown('<div class="step">4 · Review and fix</div>', unsafe_allow_html=True)
            st.markdown(
                f'<span class="badge">Extracted with {st.session_state.get("method", "rules")}</span>',
                unsafe_allow_html=True,
            )
            edited = st.data_editor(
                df,
                num_rows="dynamic",
                use_container_width=True,
                key=f"editor_{st.session_state.run_id}",
                column_config={k: st.column_config.TextColumn(LABELS[k]) for k in RECORD_FIELDS},
            )
            records = [r for r in edited.fillna("").to_dict("records") if str(r["name"]).strip()]

            if records and templates:
                bg, layout, _ = load_template(templates[tname])
                matched = sum(
                    match_photo(r["name"], i, photos, len(records)) is not None
                    for i, r in enumerate(records)
                )
                st.caption(f"{len(records)} students · {matched} photo(s) matched")

                pick = st.selectbox(
                    "Preview student", range(len(records)),
                    format_func=lambda i: records[i]["name"],
                )
                p = match_photo(records[pick]["name"], pick, photos, len(records))
                data, is_cutout = photo_for(p, remove_bg)
                st.image(
                    render_poster(bg, records[pick], data, layout, style="cutout" if is_cutout else None),
                    use_container_width=True,
                )

                st.markdown('<div class="step">5 · Generate</div>', unsafe_allow_html=True)
                if st.button("🚀 Generate all posters", type="primary", use_container_width=True):
                    with st.spinner("Designing posters..."):
                        st.session_state.outputs = build_posters(records, bg, layout, photos, remove_bg)
                    st.toast("Posters ready!", icon="🎉")

                outputs = st.session_state.get("outputs")
                if outputs:
                    st.download_button(
                        "⬇️ Download all (ZIP)", make_zip(outputs),
                        "placement_posters.zip", "application/zip", use_container_width=True,
                    )
                    cols = st.columns(3)
                    for i, (fname, data_png) in enumerate(outputs):
                        with cols[i % 3]:
                            st.image(data_png, caption=fname, use_container_width=True)
                            st.download_button("PNG", data_png, fname, "image/png", key=f"dl_{i}")


# ---------------- Templates tab ----------------
with tab_templates:
    templates = list_templates()
    options = ["➕ New template"] + list(templates)
    choice = st.selectbox("Template to edit", options)
    is_new = choice == options[0]

    if is_new:
        pfx, existing_bg, base_layout, name_default, tid = "new", None, DEFAULT_LAYOUT, "", None
    else:
        tid = templates[choice]
        pfx = tid
        existing_bg, base_layout, name_default = load_template(tid)

    controls, preview = st.columns([1, 1], gap="large")

    with controls:
        name = st.text_input("Template name", value=name_default, key=f"{pfx}_name")

        upload = st.file_uploader(
            "Background (PNG, JPG, WEBP, or PDF from Canva)",
            type=["png", "jpg", "jpeg", "webp", "pdf"], key=f"{pfx}_bg",
        )
        new_bg = None
        if upload:
            try:
                new_bg = load_background(upload.getvalue(), upload.name)
            except Exception as e:
                st.error(f"Could not read that file: {e}")
        bg = new_bg or existing_bg
        st.caption("Positions are percentages of the image, so one layout works at any resolution.")

        base_photo = base_layout["photo"]
        with st.expander("📷 Student photo", expanded=True):
            photo_cfg = position_controls(f"{pfx}_ph", base_photo, "Photo", 5.0, 40.0)
            photo_cfg["style"] = st.radio(
                "Photo style", ["circle", "cutout"],
                index=0 if base_photo.get("style", "circle") == "circle" else 1,
                horizontal=True, key=f"{pfx}_style",
                help="Circle crops the photo into a ring. Cutout works best with background removal.",
            )

        base_qr = base_layout.get("qr", DEFAULT_LAYOUT["qr"])
        with st.expander("🔳 QR code (from the student's link)"):
            qr_cfg = position_controls(f"{pfx}_qr", base_qr, "QR code", 4.0, 25.0)

        layout = {"photo": photo_cfg, "qr": qr_cfg, "fields": {}}
        for key in TEXT_FIELDS:
            f = base_layout["fields"][key]
            with st.expander(f"✏️ {LABELS[key]}"):
                layout["fields"][key] = {
                    "x": st.slider("Horizontal position", 0.0, 100.0, float(f["x"]), 0.5, key=f"{pfx}_{key}_x"),
                    "y": st.slider("Vertical position", 0.0, 100.0, float(f["y"]), 0.5, key=f"{pfx}_{key}_y"),
                    "size": st.slider("Font size", 1.0, 12.0, float(f["size"]), 0.1, key=f"{pfx}_{key}_size"),
                    "min_size": st.slider("Smallest size when shrinking", 1.0, 12.0, float(f["min_size"]), 0.1, key=f"{pfx}_{key}_min"),
                    "max_width": st.slider("Max width", 10.0, 100.0, float(f["max_width"]), 1.0, key=f"{pfx}_{key}_mw"),
                    "color": st.color_picker("Color", f["color"], key=f"{pfx}_{key}_color"),
                }

        if st.button("💾 Save template", type="primary", use_container_width=True, key=f"{pfx}_save"):
            if not name.strip():
                st.error("Give the template a name.")
            elif bg is None:
                st.error("Upload a background image or PDF.")
            else:
                save_id = tid or slugify(name)
                save_template(save_id, name.strip(), new_bg, layout)
                st.toast(f"Saved “{name.strip()}”", icon="✅")

    with preview:
        st.markdown("**Live preview**")
        canvas = bg or blank_canvas()
        st.image(render_poster(canvas, SAMPLE_RECORD, None, layout), use_container_width=True)
        st.caption("The grey circle marks the photo position. The QR code previews from the sample link.")