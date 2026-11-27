"""Forge 360 — onglet de capture de vues à plat depuis une photo 360° équirectangulaire.

Section 1 : squelette. L'onglet s'affiche et accepte une image 360°.
"""

import gradio as gr

from modules import script_callbacks

TAB_TITLE = "360° Capture"
TAB_ID = "forge360"


def check_equirect(image):
    """Vérifie que l'image chargée a bien un ratio 2:1."""
    if image is None:
        return "Chargez une photo 360° au format équirectangulaire (ratio 2:1)."
    width, height = image.size
    ratio = width / height
    if abs(ratio - 2.0) > 0.02:
        return f"⚠️ Ratio {width}×{height} ({ratio:.2f}:1) : une image équirectangulaire doit être en 2:1."
    return f"✅ Image 360° chargée : {width}×{height}."


def on_ui_tabs():
    with gr.Blocks(analytics_enabled=False) as tab:
        with gr.Row():
            with gr.Column():
                pano = gr.Image(
                    label="Photo 360° (équirectangulaire 2:1)",
                    type="pil",
                    elem_id=f"{TAB_ID}_pano",
                )
                status = gr.Markdown(check_equirect(None), elem_id=f"{TAB_ID}_status")

        pano.change(fn=check_equirect, inputs=[pano], outputs=[status])

    return [(tab, TAB_TITLE, TAB_ID)]


script_callbacks.on_ui_tabs(on_ui_tabs)
