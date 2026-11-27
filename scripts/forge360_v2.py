"""Forge 360 — onglet de capture de vues à plat depuis une photo 360° équirectangulaire.

Section 1 : squelette, chargement de l'image 360°.
Section 2 : viewer (yaw / pitch / FOV) et choix du format de capture.
Section 3 : validation de la frame en pleine résolution.
Section 4 : envoi de la frame validée vers img2img.
Section 5 : viewer 360° WebGL interactif (javascript/forge360_v2.js).
Section 6 : résolution native automatique et alerte de pixellisation.
"""

import math

import cv2
import gradio as gr
import numpy as np

from modules import script_callbacks

try:  # Forge Neo / A1111 >= 1.8
    from modules import infotext_utils as paste_utils
except ImportError:  # anciennes versions
    from modules import generation_parameters_copypaste as paste_utils

TAB_TITLE = "360° Capture v2"
TAB_ID = "forge360v2"

# Formats de capture proposés (largeur:hauteur)
RATIOS = ["1:1", "4:3", "3:2", "16:9", "21:9", "3:4", "2:3", "9:16"]
DEFAULT_RATIO = "16:9"

# Bornes de la résolution de capture (côté long, px)
MIN_LONG_SIDE = 512
MAX_LONG_SIDE = 4096


# ---------------------------------------------------------------------------
# Projection équirectangulaire -> perspective
# ---------------------------------------------------------------------------

def frame_size(ratio, long_side):
    """Dimensions (multiples de 8) d'une capture au format `ratio`, côté long = `long_side`."""
    a, b = (int(v) for v in ratio.split(":"))
    if a >= b:
        w, h = long_side, long_side * b / a
    else:
        w, h = long_side * a / b, long_side
    return max(8, int(round(w / 8)) * 8), max(8, int(round(h / 8)) * 8)


def equirect_to_perspective(pano, yaw, pitch, fov, width, height):
    """Projette une vue à plat depuis un panorama équirectangulaire (tableau numpy HxWxC).

    yaw   : rotation horizontale en degrés (0 = centre de l'image, positif = vers la droite)
    pitch : rotation verticale en degrés (positif = vers le haut)
    fov   : champ de vision en degrés, mesuré sur le côté le plus long de la capture
    """
    pano_h, pano_w = pano.shape[:2]
    focal = (max(width, height) / 2) / math.tan(math.radians(fov) / 2)

    xs = np.arange(width, dtype=np.float32) - width / 2 + 0.5
    ys = np.arange(height, dtype=np.float32) - height / 2 + 0.5
    x, y = np.meshgrid(xs, -ys)
    z = np.full_like(x, focal)

    # Pitch : rotation autour de l'axe X
    p = math.radians(pitch)
    y_p = y * math.cos(p) + z * math.sin(p)
    z_p = -y * math.sin(p) + z * math.cos(p)

    # Yaw : rotation autour de l'axe Y
    t = math.radians(yaw)
    x_r = x * math.cos(t) + z_p * math.sin(t)
    z_r = -x * math.sin(t) + z_p * math.cos(t)

    norm = np.sqrt(x_r ** 2 + y_p ** 2 + z_r ** 2)
    lon = np.arctan2(x_r, z_r)
    lat = np.arcsin(np.clip(y_p / norm, -1.0, 1.0))

    map_x = ((lon / (2 * math.pi) + 0.5) * pano_w - 0.5).astype(np.float32)
    map_y = np.clip((0.5 - lat / math.pi) * pano_h - 0.5, 0, pano_h - 1).astype(np.float32)

    return cv2.remap(
        pano, map_x, map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_WRAP,
    )


# ---------------------------------------------------------------------------
# Callbacks de l'interface
# ---------------------------------------------------------------------------

def check_equirect(image):
    """Message d'état : vérifie que l'image chargée a bien un ratio 2:1."""
    if image is None:
        return "Chargez une photo 360° au format équirectangulaire (ratio 2:1)."
    width, height = image.size
    ratio = width / height
    if abs(ratio - 2.0) > 0.02:
        return f"⚠️ Ratio {width}×{height} ({ratio:.2f}:1) : une image équirectangulaire doit être en 2:1."
    return f"✅ Image 360° chargée : {width}×{height}."


def native_long_side(pano_width, fov):
    """Côté long (px) pour lequel 1 pixel de capture = 1 pixel de la source au centre de la vue.

    Au-delà, la capture est agrandie et devient pixellisée : il faut alors dézoomer
    (augmenter le FOV) ou baisser la résolution.
    """
    return pano_width * math.tan(math.radians(fov) / 2) / math.pi


def validate_frame(pano_full, yaw, pitch, fov, ratio, auto_res, long_side):
    """Calcule la frame en pleine résolution à partir du panorama d'origine."""
    if pano_full is None:
        return None, "⚠️ Chargez d'abord une photo 360°."

    native = native_long_side(pano_full.shape[1], fov)
    target = native if auto_res else long_side
    target = int(min(max(target, MIN_LONG_SIDE), MAX_LONG_SIDE))

    w, h = frame_size(ratio, target)
    frame = equirect_to_perspective(pano_full, yaw, pitch, fov, w, h)

    info = (
        f"✅ Frame validée : **{w}×{h}** ({ratio}) · yaw {yaw:g}° · pitch {pitch:g}° · FOV {fov:g}°  \n"
        f"Résolution native de la source pour ce FOV : ≈ {round(native)} px (côté long)."
    )
    upscale = max(w, h) / native
    if upscale > 1.05:
        info += (
            f"  \n⚠️ Capture agrandie ×{upscale:.1f} : elle sera pixellisée. "
            "Dézoomez (molette / FOV plus grand) ou baissez la résolution."
        )
    return frame, info


def on_pano_change(image):
    """Chargement du panorama : garde la version pleine résolution pour la capture."""
    status = check_equirect(image)
    if image is None:
        return status, None
    return status, np.asarray(image.convert("RGB"))


VIEWER_HTML = f'<div id="{TAB_ID}_viewer"></div>'


def on_ui_tabs():
    with gr.Blocks(analytics_enabled=False) as tab:
        pano_full = gr.State(None)  # panorama pleine résolution (numpy)

        with gr.Row():
            with gr.Column(scale=2):
                # Viewer 360° WebGL (javascript/forge360_v2.js) : vue redressée en direct
                gr.HTML(VIEWER_HTML, elem_id=f"{TAB_ID}_viewer_wrap")
                validate = gr.Button("Valider la frame", variant="primary",
                                     elem_id=f"{TAB_ID}_validate")

            with gr.Column(scale=1):
                pano = gr.Image(
                    label="Photo 360° (équirectangulaire 2:1)",
                    type="pil",
                    elem_id=f"{TAB_ID}_pano",
                )
                status = gr.Markdown(check_equirect(None), elem_id=f"{TAB_ID}_status")

                ratio = gr.Radio(
                    RATIOS, value=DEFAULT_RATIO,
                    label="Format de la capture",
                    elem_id=f"{TAB_ID}_ratio",
                )
                yaw = gr.Slider(-180, 180, value=0, step=1, label="Yaw — orientation horizontale (°)",
                                elem_id=f"{TAB_ID}_yaw")
                pitch = gr.Slider(-90, 90, value=0, step=1, label="Pitch — orientation verticale (°)",
                                  elem_id=f"{TAB_ID}_pitch")
                fov = gr.Slider(10, 140, value=90, step=1,
                                label="FOV — champ de vision, côté long (°) · molette dans le viewer",
                                elem_id=f"{TAB_ID}_fov")
                auto_res = gr.Checkbox(
                    value=True,
                    label="Résolution native de la source (recommandé, sans pixellisation)",
                    elem_id=f"{TAB_ID}_auto_res",
                )
                long_side = gr.Slider(MIN_LONG_SIDE, MAX_LONG_SIDE, value=1024, step=64,
                                      label="Résolution manuelle de la capture, côté long (px)",
                                      interactive=False,
                                      elem_id=f"{TAB_ID}_long_side")
                reset = gr.Button("Recentrer la vue", elem_id=f"{TAB_ID}_reset")

        with gr.Row():
            with gr.Column():
                frame = gr.Image(
                    label="Frame validée",
                    type="pil",
                    interactive=False,
                    elem_id=f"{TAB_ID}_frame",
                )
                frame_info = gr.Markdown("", elem_id=f"{TAB_ID}_frame_info")
                send = gr.Button("Send to img2img", elem_id=f"{TAB_ID}_send_img2img")

        pano.change(fn=on_pano_change, inputs=[pano], outputs=[status, pano_full])

        # Le viewer JS relit les sliders et suit le changement
        reset.click(fn=lambda: (0, 0, 90), outputs=[yaw, pitch, fov])

        auto_res.change(
            fn=lambda auto: gr.update(interactive=not auto),
            inputs=[auto_res],
            outputs=[long_side],
        )

        validate.click(
            fn=validate_frame,
            inputs=[pano_full, yaw, pitch, fov, ratio, auto_res, long_side],
            outputs=[frame, frame_info],
        )

        # Envoi de la frame validée vers img2img (Forge bascule sur l'onglet
        # et place l'image comme image source ; Qwen Edit prend le relais).
        paste_utils.register_paste_params_button(
            paste_utils.ParamBinding(
                paste_button=send,
                tabname="img2img",
                source_image_component=frame,
            )
        )

    return [(tab, TAB_TITLE, TAB_ID)]


script_callbacks.on_ui_tabs(on_ui_tabs)
