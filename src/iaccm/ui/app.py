"""Gradio workbench: the narrowing loop. Upload a sherd photo / profile drawing, say what you
know in free text, and watch the candidate set narrow toward a single published form — the
archaeologist reacts in natural language at each turn (docs/method.md).

Candidate plates are shown as whole PDF pages for now ("whole pages first"); isolated-profile
crops come once bbox localization is refined. gradio is imported lazily so this module stays cheap.
"""

from __future__ import annotations

from pathlib import Path

from ..log import TURN_BUFFER, get_logger, setup_logging

_log = get_logger("iaccm.ui")


def _render_candidate_pages(result, max_pages: int = 4) -> list[tuple[str, str]]:
    """Map the top ranked candidates to their source pages, dedupe, render whole pages. Each shown
    page is logged with its provenance (the gallery set the user actually sees) and captioned with
    it, so a wrong page is diagnosable from the trace."""
    from ..catalog.models import resolve_drawing_form
    from ..catalog.store import CatalogStore
    from ..ingest.pdf import find_source_pdf, render_region

    pool = list(CatalogStore())
    forms = {f.id: f for f in pool}
    gallery: list[tuple[str, str]] = []
    seen: set[tuple[str | None, int]] = set()
    _log.info("plates shown (gallery):")
    for c in result.candidates:
        f = forms.get(c.form_id)
        # A form with no figure of its own shows its family's drawing instead (Form 8 → 8A/8B):
        # render the page of the resolved drawing form, not the bare text-entry page.
        draw = resolve_drawing_form(f, pool) if f else None
        if draw is None or draw.source is None:
            continue
        src = draw.source
        if src.page_pdf is None:
            continue
        key = (src.source_file, src.page_pdf)
        if key in seen:
            continue
        pdf = find_source_pdf(src.checksum, src.source_file)
        if pdf is None:
            _log.info("  %s   (PDF not in corpus — not shown)", c.form_id)
            continue
        img = render_region(pdf, src.page_pdf, None)  # whole page
        seen.add(key)
        via = f" (via {draw.id})" if draw.id != c.form_id else ""
        cite = src.cite()
        _log.info("  %s   %s%s", c.form_id, cite, via)
        gallery.append((str(img), f"{c.form_id}{via} · {cite}"))
        if len(gallery) >= max_pages:
            break
    return gallery


# Curated cloud presets, shown only when that provider's key is in the environment (loaded from .env
# by config._load_dotenv). Ollama entries are discovered at runtime from a running server.
_ANTHROPIC_PRESETS = [("Anthropic / Claude Opus 4.8", "anthropic", "claude-opus-4-8")]
# Vision-capable models Featherless actually serves (checked 2026-11-23 against its /models list;
# the Qwen2.5-VL / Qwen3-VL presets had been withdrawn). Qwen3.5/3.6 are natively multimodal.
_FEATHERLESS_PRESETS = [
    ("Featherless / Qwen3.6-27B", "featherless", "Qwen/Qwen3.6-27B"),  # strongest dense option
    # MoE with 3B active parameters: much faster, somewhat weaker
    ("Featherless / Qwen3.6-35B-A3B (fast)", "featherless", "Qwen/Qwen3.6-35B-A3B"),
    ("Featherless / Qwen3.5-9B (small)", "featherless", "Qwen/Qwen3.5-9B"),
]


def _ollama_models() -> list[tuple[str, str, str]]:
    """Installed models on a running Ollama (``OLLAMA_HOST`` or localhost), else []. Short timeout
    so the UI starts instantly when Ollama isn't running."""
    import json
    import os
    import urllib.request

    host = os.environ.get("OLLAMA_HOST") or "http://localhost:11434"
    if not host.startswith("http"):
        host = "http://" + host
    try:
        with urllib.request.urlopen(host.rstrip("/") + "/api/tags", timeout=0.6) as r:
            data = json.load(r)
    except Exception:
        return []
    return [
        (f"Ollama / {m['name']}", "ollama", m["name"])
        for m in data.get("models", [])
        if m.get("name")
    ]


def _available_presets() -> list[tuple[str, str, str]]:
    """Model-picker entries for the providers usable right now: a cloud provider appears only when
    its key is present; Ollama appears only when its server answers (with its installed models)."""
    import os

    out: list[tuple[str, str, str]] = []
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("IACCM_MODEL_API_KEY"):
        out += _ANTHROPIC_PRESETS  # listed first → the picker's default (the quality bar)
    if os.environ.get("FEATHERLESS_API_KEY"):
        out += _FEATHERLESS_PRESETS
    out += _ollama_models()
    return out


def _colour_note(surface: str | None, fabric: str | None) -> str:
    """Render eyedropper-sampled colours as a short note appended to the user's message, so the
    model has them as observables (surface slip vs the colour of a fresh break)."""
    bits = []
    if surface:
        bits.append(f"surface/slip {surface}")
    if fabric:
        bits.append(f"fresh-break fabric {fabric}")
    return f" [sampled colours — {'; '.join(bits)}]" if bits else ""


# Shell-style history for the "What do you know?" box: ↑ recalls prior entries, ↓ goes forward.
# Gradio has no native input history, so we attach a client-side keydown hook on page load. Every
# submission (Enter or the Send button) is pushed to a window-scoped stack; ↑ only hijacks when the
# caret is at the very start, so multi-line editing still works. Setting .value + dispatching
# 'input' keeps Gradio's own state in sync so the recalled text actually sends.
_RECALL_JS = """
() => {
  const root = document.querySelector('gradio-app') || document;
  const findBox = () => {
    for (const l of root.querySelectorAll('label')) {
      if (l.textContent.trim().startsWith('What do you know'))
        return l.parentElement.querySelector('textarea');
    }
    return null;
  };
  const bind = () => {
    const ta = findBox();
    if (!ta || ta.dataset.histBound) return !!ta;
    ta.dataset.histBound = '1';
    window._iaccmHist = window._iaccmHist || [];
    let idx = window._iaccmHist.length;
    const push = () => {
      const v = ta.value.trim();
      if (!v) return;
      const h = window._iaccmHist;
      if (h[h.length - 1] !== v) h.push(v);
      idx = window._iaccmHist.length;
    };
    const setVal = (v) => {
      ta.value = v;
      ta.setSelectionRange(v.length, v.length);
      ta.dispatchEvent(new Event('input', { bubbles: true }));
    };
    ta.addEventListener('keydown', (e) => {
      const h = window._iaccmHist;
      const atStart = ta.selectionStart === 0 && ta.selectionEnd === 0;
      if (e.key === 'Enter' && !e.shiftKey) {
        push();
      } else if (e.key === 'ArrowUp' && atStart && h.length) {
        e.preventDefault();
        idx = Math.max(0, (idx < 0 ? h.length : idx) - 1);
        setVal(h[idx]);
      } else if (e.key === 'ArrowDown' && idx >= 0 && h.length) {
        if (ta.selectionStart !== ta.value.length) return;
        e.preventDefault();
        idx = idx + 1;
        if (idx >= h.length) { idx = h.length; setVal(''); }
        else setVal(h[idx]);
      }
    });
    for (const b of root.querySelectorAll('button')) {
      if (b.textContent.trim() === 'Send' && !b.dataset.histBound) {
        b.dataset.histBound = '1';
        b.addEventListener('mousedown', push);
      }
    }
    return true;
  };
  if (!bind()) {
    let n = 0;
    const t = setInterval(() => { if (bind() || ++n > 20) clearInterval(t); }, 200);
  }
}
"""


# Hide the file-list rows inside the uploader: the thumbnails below already show the images, so the
# filenames are redundant. The drop zone itself stays (you can still drag-drop / click to add).
# And keep the colour fine-tune swatches collapsed at rest — they expand only when the colour zone
# is hovered for ~0.4s (pure CSS: max-height/opacity, the swatches sit INSIDE the hover zone so
# moving onto them keeps it open). Zero permanent layout cost.
_CSS = """
#sherd-uploader .file-preview, #sherd-uploader table { display: none; }
#colour-zone .tune {
    max-height: 0; opacity: 0; overflow: hidden;
    transition: max-height .25s .4s, opacity .15s .4s;
}
#colour-zone:hover .tune {
    max-height: 160px; opacity: 1;
    transition: max-height .25s, opacity .15s;
}
"""


def _swatch_js(option: str) -> str:
    """JS that paints the sampled colour onto the ``option`` radio pill (surface/fabric) and picks a
    readable text colour by luminance. Wired to the matching hidden ColorPicker's change event, so
    the pills double as the colour swatches — no separate picker blocks."""
    return (
        "(c) => {"
        "  const r = document.querySelector('gradio-app') || document;"
        "  for (const l of r.querySelectorAll('label')) {"
        f"    if (l.textContent.trim() === '{option}') {{"
        "      l.style.backgroundColor = c || '';"
        "      const m = /^#([0-9a-f]{6})$/i.exec(c || '');"
        "      if (m) {"
        "        const n = parseInt(m[1], 16);"
        "        const lum = 0.299*((n>>16)&255) + 0.587*((n>>8)&255) + 0.114*(n&255);"
        "        l.style.color = lum < 140 ? '#fff' : '#000';"
        "      } else { l.style.color = ''; }"
        "    }"
        "  }"
        "}"
    )


def build_app(provider: str | None = None, model: str | None = None):
    """Build and return the Gradio Blocks app. ``provider``/``model`` (the `iaccm ui --provider …`
    flags) set the picker's default; the user switches model in the dropdown. Keys from .env."""
    import gradio as gr  # lazy import

    # Gradio detects the ``evt: gr.SelectData`` param via ``typing.get_type_hints``, which resolves
    # annotations against the handler's *module* globals — not this function's locals. With ``gr``
    # imported lazily here, that lookup fails silently (NameError → {}), Gradio sets
    # collects_event_data=False, and the eyedropper's click coords get misbound. Bind ``gr`` into
    # module globals so the annotation resolves and SelectData is injected correctly.
    globals().setdefault("gr", gr)

    from ..agent.identify import Identifier
    from ..config import get_settings
    from ..model import get_model_client

    get_settings()  # load .env keys into the environment before checking provider availability
    setup_logging()  # console + rotating file + the UI trace buffer
    presets = _available_presets() or [("(.env default)", "", "")]
    default_label = presets[0][0]
    if provider or model:  # a launch flag pre-selects (adding a custom entry if it's not a preset)
        match = next((lbl for lbl, p, m in presets if p == provider and m == model), None)
        if match:
            default_label = match
        else:
            default_label = f"{provider or 'default'} / {model or 'default'}"
            presets.insert(0, (default_label, provider or "", model or ""))
    by_label = {lbl: (p, m) for lbl, p, m in presets}

    # The uploaded photos double as the colour samplers (no separate preview/eyedropper copy). We
    # render a small fixed pool of Image slots driven by files.change — reliable, unlike gr.render's
    # implicit triggering, which did not re-fire on upload. Two slots covers the usual workflow
    # (surface photo + fresh-break photo); a third is headroom. Extra uploads still go to the model.
    MAX_SAMPLERS = 3

    def show_uploads(file_list):
        """Fill the sampler slots from the uploads: show one clickable Image (+ its ✕ remove button)
        per photo, hide the rest. Returns updates for the image slots then the remove buttons,
        positionally mapped to ``sample_imgs + remove_btns``."""
        paths = [str(f) for f in (file_list or [])][:MAX_SAMPLERS]
        imgs = [
            gr.update(value=paths[i], visible=True)
            if i < len(paths)
            else gr.update(value=None, visible=False)
            for i in range(MAX_SAMPLERS)
        ]
        btns = [gr.update(visible=i < len(paths)) for i in range(MAX_SAMPLERS)]
        return imgs + btns

    def remove_at(idx):
        """A handler that drops upload #idx from the file list (the source of truth); files.change
        then re-renders the slots."""
        def _remove(file_list):
            paths = [str(f) for f in (file_list or [])]
            if 0 <= idx < len(paths):
                paths.pop(idx)
            return paths

        return _remove

    def sample_color(image, mode, surface, fabric, evt: gr.SelectData):
        """Eyedropper: set the surface or fabric colour from the clicked pixel (RGB → hex)."""
        if image is None or evt.index is None:
            return surface, fabric
        x, y = int(evt.index[0]), int(evt.index[1])
        h, w = image.shape[0], image.shape[1]
        if not (0 <= y < h and 0 <= x < w):
            return surface, fabric
        px = image[y, x]
        hexc = f"#{int(px[0]):02x}{int(px[1]):02x}{int(px[2]):02x}"
        return (surface, hexc) if mode == "fabric" else (hexc, fabric)

    def _client_for(label):
        prov, mod = by_label.get(label, (None, None))
        return get_model_client(provider=prov, model=mod) if (prov or mod) else get_model_client()

    def on_send(user_text, files, show_all, surface_color, fabric_color, model_label,
                chat_history, ident):
        if not user_text and not files:
            return chat_history or [], [], ident, ""
        mark = TURN_BUFFER.mark()  # capture only this turn's trace lines for the panel
        if ident is None:
            ident = Identifier(client=_client_for(model_label))
        else:
            # honour the current dropdown WITHOUT wiping history — switching model mid-conversation
            # just rebinds the backend; the replayed dialogue carries over to the new model.
            ident.client = _client_for(model_label)
        imgs = [Path(f) for f in (files or [])]
        sent_text = (user_text or "") + _colour_note(surface_color, fabric_color)  # inject colours
        chat_history = chat_history or []
        chat_history.append({"role": "user", "content": sent_text or "(image only)"})

        # A model/backend failure (e.g. an open model returning non-JSON, or an API error) must NOT
        # wipe the conversation — surface it as a chat message and keep the history so the user can
        # retry or switch models. (The Identifier records a turn only on success, so its replayed
        # history stays clean.)
        try:
            result = ident.step(
                sent_text or "(see attached image)", images=imgs or None, show_all=bool(show_all)
            )
        except Exception as e:  # noqa: BLE001 — any backend error should land in the chat, not crash
            msg = str(e).strip() or type(e).__name__
            chat_history.append(
                {"role": "assistant", "content": f"⚠️ **Error** ({model_label}): {msg[:800]}"}
            )
            return chat_history, [], ident, TURN_BUFFER.text_since(mark)

        parts: list[str] = []
        if result.understood:
            parts.append(f"**Understood:** {result.understood}")
        if result.observed_parts:
            parts.append(f"**Reading part(s):** {', '.join(result.observed_parts)}")
        if result.candidates:
            top = "\n".join(
                f"- **{c.form_id}** ({c.score:.2f}) — {c.why}" for c in result.candidates[:5]
            )
            parts.append(f"**Most likely:**\n{top}")
        if result.candidates_note:
            parts.append(f"_{result.candidates_note}_")
        if result.question:
            parts.append(f"**To narrow further:** {result.question}")
        if result.conclusion:
            parts.append(f"**Conclusion ({result.confidence}):** {result.conclusion}")
        chat_history.append({"role": "assistant", "content": "\n\n".join(parts) or "(no result)"})
        try:
            gallery = _render_candidate_pages(result)
        except Exception:  # noqa: BLE001 — a render hiccup shouldn't drop a good result
            gallery = []
        return chat_history, gallery, ident, TURN_BUFFER.text_since(mark)

    with gr.Blocks(title="IACCM — narrow a sherd to a published form") as app:
        # Header: title carries the tagline (no separate subtitle line); the model picker rides
        # top-right, small and out of the working column.
        with gr.Row():
            with gr.Column(scale=4):
                gr.Markdown("# IACCM — narrow a sherd to a published form")
            with gr.Column(scale=1, min_width=260):
                # show_label=False keeps the picker one line (the selected value names the model).
                model_pick = gr.Dropdown(
                    choices=list(by_label.keys()), value=default_label,
                    show_label=False, container=False,
                )
        ident_state = gr.State()
        with gr.Row():
            with gr.Column(scale=2):
                msg = gr.Textbox(
                    label="What do you know?",
                    placeholder="e.g. 'ARS C, looks like a deep bowl, marli rim'",
                    lines=2,
                )
                files = gr.File(
                    label="Sherd photo(s) / profile drawing — drag here or click",
                    file_count="multiple",
                    file_types=["image"],
                    height=80,
                    elem_id="sherd-uploader",
                )
                # Clickable photo slots: the uploads themselves are the colour samplers (one per
                # photo, so surface can come from one and fabric from another). Driven by
                # files.change below — no separate preview image.
                sample_imgs = []
                remove_btns = []
                with gr.Row():  # photos side by side, compact — not stacked full-width
                    for _ in range(MAX_SAMPLERS):
                        with gr.Column(min_width=120):
                            sample_imgs.append(
                                gr.Image(
                                    type="numpy", interactive=False, visible=False, height=200,
                                    show_label=False,
                                )
                            )
                            remove_btns.append(
                                gr.Button("✕ remove", size="sm", visible=False)
                            )
                # Resting layout stays clean: just the radio with its colour-filled pills. Hovering
                # the colour zone for a moment expands the two editable swatches (pure-CSS reveal,
                # see _CSS) pre-filled with the sample — so an off white-balance can be nudged
                # without any permanent UI. Editing a swatch repaints its pill (_swatch_js) and
                # updates the prompt's colour note.
                with gr.Group(elem_id="colour-zone"):
                    sample_mode = gr.Radio(
                        ["surface", "fabric"], value="surface",
                        label="Click a photo to sample — hover here to fine-tune the colour",
                    )
                    with gr.Row(elem_classes=["tune"]):
                        surface_pick = gr.ColorPicker(value=None, label="Surface / slip")
                        fabric_pick = gr.ColorPicker(value=None, label="Fabric (fresh break)")
                show_all = gr.Checkbox(label="Show all candidates (no top-N cap)", value=False)
                with gr.Row():
                    send = gr.Button("Send", variant="primary", scale=3)
                    clear = gr.Button("Clear conversation", variant="secondary", scale=2)
            with gr.Column(scale=3):
                chat = gr.Chatbot(label="Narrowing", height=460)
                gallery = gr.Gallery(label="Candidate plate pages", columns=2, height=360)
                with gr.Accordion("Log / trace", open=False):
                    # gr.Code = plain monospace + a one-click copy button → the trace pastes cleanly
                    # into a bug report. Shows this turn's trace only (see TURN_BUFFER.text_since).
                    log_panel = gr.Code(label=None, value="")

        inputs = [msg, files, show_all, surface_pick, fabric_pick, model_pick, chat, ident_state]
        outputs = [chat, gallery, ident_state, log_panel]  # msg omitted → Send keeps your prompt
        files.change(show_uploads, files, [*sample_imgs, *remove_btns])
        for _im in sample_imgs:
            _im.select(
                sample_color, [_im, sample_mode, surface_pick, fabric_pick],
                [surface_pick, fabric_pick],
            )
        for _i, _rm in enumerate(remove_btns):
            _rm.click(remove_at(_i), files, files)  # drop that photo → files.change re-renders
        send.click(on_send, inputs, outputs)
        msg.submit(on_send, inputs, outputs)

        def clear_conversation():
            """Start a fresh identification context: drop the Identifier (so the next Send builds a
            new one) and clear the dialogue/gallery/trace — but leave the uploaded images, sampled
            colours and model picker untouched (they're re-read from their components each turn)."""
            return [], [], None, ""

        clear.click(clear_conversation, None, [chat, gallery, ident_state, log_panel])
        # Paint each sampled colour onto its radio pill (client-side only; the hidden pickers above
        # remain the source of truth for the prompt's colour note).
        surface_pick.change(None, surface_pick, None, js=_swatch_js("surface"))
        fabric_pick.change(None, fabric_pick, None, js=_swatch_js("fabric"))
        app.load(js=_RECALL_JS)  # ↑/↓ history recall in the "What do you know?" box
        # No model_pick.change handler: switching model keeps the conversation; on_send swaps the
        # backend on the next turn (the dialogue history is replayed to the new model).
    return app


def launch(provider: str | None = None, model: str | None = None, **kwargs) -> None:
    kwargs.setdefault("css", _CSS)  # Gradio 6 takes css at launch(), not on Blocks
    build_app(provider=provider, model=model).launch(**kwargs)
