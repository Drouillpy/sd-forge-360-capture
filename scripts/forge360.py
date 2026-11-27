"""Forge 360 — onglet de capture de vues à plat depuis une photo 360° équirectangulaire.

Section 1 : squelette, chargement de l'image 360°.
Section 2 : viewer (yaw / pitch / FOV) et choix du format de capture.
Section 3 : validation de la frame en pleine résolution.
Section 4 : envoi de la frame validée vers img2img.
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

TAB_TITLE = "360° Capture"
TAB_ID = "forge360"

# Formats de capture proposés (largeur:hauteur)
RATIOS = ["1:1", "4:3", "3:2", "16:9", "21:9", "3:4", "2:3", "9:16"]
DEFAULT_RATIO = "16:9"

# Aperçu rapide : panorama réduit et vue de petite taille
PREVIEW_PANO_WIDTH = 2048
PREVIEW_LONG_SIDE = 640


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


def render_preview(pano_small, yaw, pitch, fov, ratio):
    if pano_small is None:
        return None
    w, h = frame_size(ratio, PREVIEW_LONG_SIDE)
    return equirect_to_perspective(pano_small, yaw, pitch, fov, w, h)


def validate_frame(pano_full, yaw, pitch, fov, ratio, long_side):
    """Calcule la frame en pleine résolution à partir du panorama d'origine."""
    if pano_full is None:
        return None, "⚠️ Chargez d'abord une photo 360°."
    w, h = frame_size(ratio, int(long_side))
    frame = equirect_to_perspective(pano_full, yaw, pitch, fov, w, h)
    info = f"✅ Frame validée : {w}×{h} ({ratio}) · yaw {yaw:g}° · pitch {pitch:g}° · FOV {fov:g}°"
    return frame, info


def on_pano_change(image, yaw, pitch, fov, ratio):
    """Chargement du panorama : stocke la version pleine et la version réduite, affiche l'aperçu."""
    status = check_equirect(image)
    if image is None:
        return status, None, None, None

    full = np.asarray(image.convert("RGB"))
    h, w = full.shape[:2]
    if w > PREVIEW_PANO_WIDTH:
        small = cv2.resize(
            full, (PREVIEW_PANO_WIDTH, round(h * PREVIEW_PANO_WIDTH / w)),
            interpolation=cv2.INTER_AREA,
        )
    else:
        small = full

    return status, full, small, render_preview(small, yaw, pitch, fov, ratio)


def on_ui_tabs():
    with gr.Blocks(analytics_enabled=False) as tab:
        pano_full = gr.State(None)   # panorama pleine résolution (numpy)
        pano_small = gr.State(None)  # panorama réduit pour l'aperçu

        with gr.Row():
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
                fov = gr.Slider(20, 120, value=90, step=1, label="FOV — champ de vision, côté long (°)",
                                elem_id=f"{TAB_ID}_fov")
                long_side = gr.Slider(512, 2048, value=1024, step=64,
                                      label="Résolution de la capture, côté long (px)",
                                      elem_id=f"{TAB_ID}_long_side")
                reset = gr.Button("Recentrer la vue", elem_id=f"{TAB_ID}_reset")

            with gr.Column(scale=1):
                preview = gr.Image(
                    label="Aperçu de la vue",
                    type="numpy",
                    interactive=False,
                    elem_id=f"{TAB_ID}_preview",
                )
                validate = gr.Button("Valider la frame", variant="primary",
                                     elem_id=f"{TAB_ID}_validate")
                frame = gr.Image(
                    label="Frame validée",
                    type="pil",
                    interactive=False,
                    elem_id=f"{TAB_ID}_frame",
                )
                frame_info = gr.Markdown("", elem_id=f"{TAB_ID}_frame_info")
                send = gr.Button("Send to img2img", elem_id=f"{TAB_ID}_send_img2img")

        view_inputs = [pano_small, yaw, pitch, fov, ratio]

        pano.change(
            fn=on_pano_change,
            inputs=[pano, yaw, pitch, fov, ratio],
            outputs=[status, pano_full, pano_small, preview],
        )
        for slider in (yaw, pitch, fov):
            slider.release(fn=render_preview, inputs=view_inputs, outputs=[preview])
        ratio.change(fn=render_preview, inputs=view_inputs, outputs=[preview])

        reset.click(
            fn=lambda: (0, 0, 90),
            outputs=[yaw, pitch, fov],
        ).then(fn=render_preview, inputs=view_inputs, outputs=[preview])

        validate.click(
            fn=validate_frame,
            inputs=[pano_full, yaw, pitch, fov, ratio, long_side],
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
