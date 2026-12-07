"""Forge 360 v2.2 — onglet de capture de vues à plat depuis une photo 360° ou fisheye.

Section 1 : squelette, chargement de l'image 360°.
Section 2 : viewer (yaw / pitch / FOV) et choix du format de capture.
Section 3 : validation de la frame en pleine résolution.
Section 4 : envoi de la frame validée vers img2img.
Section 5 : viewer 360° WebGL interactif (javascript/forge360_v22.js).
Section 6 : résolution native automatique et alerte de pixellisation.
Section 7 (v2) : photos fisheye / grand-angle (non 2:1) et curseur de correction fisheye.
Section 8 (v2) : plus d'affichage de la frame ; boutons « Send to img2img » et téléchargement.
Section 9 (v2.2) : icône de téléchargement en CSS ; bouton « Cleaner » (envoi vers forge2_cleaner).
Section 10 (v2.2) : interface bilingue français / anglais (sélecteur, choix mémorisé).
"""

import json
import math
from datetime import datetime
from pathlib import Path

import cv2
import gradio as gr
import numpy as np
from PIL import Image

from modules import script_callbacks

try:  # Forge Neo / A1111 >= 1.8
    from modules import infotext_utils as paste_utils
except ImportError:  # anciennes versions
    from modules import generation_parameters_copypaste as paste_utils

TAB_TITLE = "360° Capture v2.2"
TAB_ID = "forge360v22"

# Formats de capture proposés (largeur:hauteur)
RATIOS = ["1:1", "4:3", "3:2", "16:9", "21:9", "3:4", "2:3", "9:16"]
DEFAULT_RATIO = "16:9"

# Type de photo source : valeurs internes indépendantes de la langue
# (le JS repère le mode par la position du bouton coché : 0 = 360°, 1 = fisheye)
MODE_EQUIRECT = "equirect"
MODE_FISHEYE = "fisheye"
MODES = [MODE_EQUIRECT, MODE_FISHEYE]

# ---------------------------------------------------------------------------
# Langue de l'interface (le JS lit la position du bouton coché : 0 = fr, 1 = en)
# ---------------------------------------------------------------------------

LANGS = [("Français", "fr"), ("English", "en")]
DEFAULT_LANG = "en"
SETTINGS_FILE = Path(__file__).resolve().parent.parent / "settings.json"

TEXTS = {
    "fr": {
        "pano": "Photo source (360° 2:1 ou fisheye)",
        "mode": "Type de photo (choisi automatiquement selon le ratio)",
        "mode_equirect": "360° équirectangulaire (2:1)",
        "mode_fisheye": "Fisheye / grand-angle",
        "lens": "Correction fisheye — angle de l'objectif source, diagonale (°) · plus haut = plus redressé",
        "ratio": "Format de la capture",
        "yaw": "Yaw — orientation horizontale (°)",
        "pitch": "Pitch — orientation verticale (°)",
        "fov": "FOV — champ de vision, côté long (°) · molette dans le viewer",
        "auto_res": "Résolution native de la source (recommandé, sans pixellisation)",
        "long_side": "Résolution manuelle de la capture, côté long (px)",
        "reset": "Recentrer la vue",
        "status_empty": "Chargez une photo 360° (équirectangulaire 2:1) ou une photo fisheye / grand-angle.",
        "status_360": "✅ Photo 360° chargée : {w}×{h}.",
        "status_fisheye": ("✅ Photo {w}×{h} ({r:.2f}:1) : mode **fisheye** activé. Réglez le curseur "
                           "« Correction fisheye » jusqu'à ce que les lignes droites le redeviennent."),
        "no_photo": "⚠️ Chargez d'abord une photo.",
        "lens_info": " · correction fisheye {lens:g}°",
        "frame_ok": "✅ Frame validée : **{w}×{h}** ({ratio}) · yaw {yaw:g}° · pitch {pitch:g}° · FOV {fov:g}°{lens_info}",
        "native": "Résolution native de la source pour ce FOV : ≈ {native} px (côté long).",
        "upscale": ("⚠️ Capture agrandie ×{k:.1f} : elle sera pixellisée. "
                    "Dézoomez (molette / FOV plus grand) ou baissez la résolution."),
        "saved": "💾 Enregistrée : `{path}`",
    },
    "en": {
        "pano": "Source photo (360° 2:1 or fisheye)",
        "mode": "Photo type (chosen automatically from the aspect ratio)",
        "mode_equirect": "360° equirectangular (2:1)",
        "mode_fisheye": "Fisheye / wide-angle",
        "lens": "Fisheye correction — source lens angle, diagonal (°) · higher = straighter",
        "ratio": "Capture format",
        "yaw": "Yaw — horizontal direction (°)",
        "pitch": "Pitch — vertical direction (°)",
        "fov": "FOV — field of view, long side (°) · mouse wheel in the viewer",
        "auto_res": "Native source resolution (recommended, no pixelation)",
        "long_side": "Manual capture resolution, long side (px)",
        "reset": "Re-center view",
        "status_empty": "Load a 360° photo (2:1 equirectangular) or a fisheye / wide-angle photo.",
        "status_360": "✅ 360° photo loaded: {w}×{h}.",
        "status_fisheye": ("✅ Photo {w}×{h} ({r:.2f}:1): **fisheye** mode enabled. Adjust the "
                           "“Fisheye correction” slider until straight lines look straight again."),
        "no_photo": "⚠️ Load a photo first.",
        "lens_info": " · fisheye correction {lens:g}°",
        "frame_ok": "✅ Frame ready: **{w}×{h}** ({ratio}) · yaw {yaw:g}° · pitch {pitch:g}° · FOV {fov:g}°{lens_info}",
        "native": "Native source resolution for this FOV: ≈ {native} px (long side).",
        "upscale": ("⚠️ Capture upscaled ×{k:.1f}: it will look pixelated. "
                    "Zoom out (mouse wheel / wider FOV) or lower the resolution."),
        "saved": "💾 Saved: `{path}`",
    },
}


def tr(lang, key, **kwargs):
    """Texte de l'interface dans la langue choisie (anglais si la langue est inconnue)."""
    text = TEXTS.get(lang, TEXTS[DEFAULT_LANG])[key]
    return text.format(**kwargs) if kwargs else text


def load_lang():
    try:
        lang = json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("lang")
        return lang if lang in TEXTS else DEFAULT_LANG
    except (OSError, ValueError):
        return DEFAULT_LANG


def save_lang(lang):
    try:
        SETTINGS_FILE.write_text(json.dumps({"lang": lang}), encoding="utf-8")
    except OSError:
        pass  # dossier en lecture seule : le choix ne sera simplement pas mémorisé


def mode_choices(lang):
    return [(tr(lang, "mode_equirect"), MODE_EQUIRECT), (tr(lang, "mode_fisheye"), MODE_FISHEYE)]

# Correction fisheye : angle de l'objectif source, mesuré sur la diagonale de la photo
LENS_MIN, LENS_MAX, LENS_DEFAULT = 40, 240, 180

# Bornes de la résolution de capture (côté long, px)
MIN_LONG_SIDE = 512
MAX_LONG_SIDE = 4096


# ---------------------------------------------------------------------------
# Projections (même convention que le shader de javascript/forge360_v22.js)
# ---------------------------------------------------------------------------

def frame_size(ratio, long_side):
    """Dimensions (multiples de 8) d'une capture au format `ratio`, côté long = `long_side`."""
    a, b = (int(v) for v in ratio.split(":"))
    if a >= b:
        w, h = long_side, long_side * b / a
    else:
        w, h = long_side * a / b, long_side
    return max(8, int(round(w / 8)) * 8), max(8, int(round(h / 8)) * 8)


def view_rays(yaw, pitch, fov, width, height):
    """Directions (x, y, z) des rayons de la vue à plat, après rotation yaw / pitch.

    yaw   : rotation horizontale en degrés (0 = centre de l'image, positif = vers la droite)
    pitch : rotation verticale en degrés (positif = vers le haut)
    fov   : champ de vision en degrés, mesuré sur le côté le plus long de la capture
    """
    focal = (max(width, height) / 2) / math.tan(math.radians(fov) / 2)

    xs = np.arange(width, dtype=np.float32) - width / 2 + 0.5
    ys = np.arange(height, dtype=np.float32) - height / 2 + 0.5
    x, y = np.meshgrid(xs, -ys)
    z = np.full_like(x, focal)

    p = math.radians(pitch)
    y_p = y * math.cos(p) + z * math.sin(p)
    z_p = -y * math.sin(p) + z * math.cos(p)

    t = math.radians(yaw)
    x_r = x * math.cos(t) + z_p * math.sin(t)
    z_r = -x * math.sin(t) + z_p * math.cos(t)

    norm = np.sqrt(x_r ** 2 + y_p ** 2 + z_r ** 2)
    return x_r / norm, y_p / norm, z_r / norm


def source_focal(mode, src_w, src_h, lens):
    """Focale de la source en px/radian au centre de l'image."""
    if mode == MODE_EQUIRECT:
        return src_w / (2 * math.pi)
    return (math.hypot(src_w, src_h) / 2) / (math.radians(lens) / 2)


def project_view(src, mode, lens, yaw, pitch, fov, width, height):
    """Calcule la vue à plat (rectilinéaire) depuis la photo source."""
    src_h, src_w = src.shape[:2]
    dx, dy, dz = view_rays(yaw, pitch, fov, width, height)

    if mode == MODE_EQUIRECT:
        lon = np.arctan2(dx, dz)
        lat = np.arcsin(np.clip(dy, -1.0, 1.0))
        map_x = (lon / (2 * math.pi) + 0.5) * src_w - 0.5
        map_y = np.clip((0.5 - lat / math.pi) * src_h - 0.5, 0, src_h - 1)
        border = cv2.BORDER_WRAP
    else:
        # Fisheye équidistant : rayon dans la source = focale × angle à l'axe
        theta = np.arccos(np.clip(dz, -1.0, 1.0))
        phi = np.arctan2(dy, dx)
        r = source_focal(mode, src_w, src_h, lens) * theta
        map_x = src_w / 2 + r * np.cos(phi) - 0.5
        map_y = src_h / 2 - r * np.sin(phi) - 0.5
        outside = theta > math.radians(lens) / 2
        map_x[outside] = -10
        map_y[outside] = -10
        border = cv2.BORDER_CONSTANT

    return cv2.remap(
        src, map_x.astype(np.float32), map_y.astype(np.float32),
        interpolation=cv2.INTER_LINEAR,
        borderMode=border,
        borderValue=0,
    )


def native_long_side(mode, src_w, src_h, lens, fov):
    """Côté long (px) pour lequel 1 pixel de capture = 1 pixel de la source au centre de la vue.

    Au-delà, la capture est agrandie et devient pixellisée : il faut alors dézoomer
    (augmenter le FOV) ou baisser la résolution.
    """
    return 2 * source_focal(mode, src_w, src_h, lens) * math.tan(math.radians(fov) / 2)


# ---------------------------------------------------------------------------
# Callbacks de l'interface
# ---------------------------------------------------------------------------

def is_equirect(image):
    width, height = image.size
    return abs(width / height - 2.0) <= 0.02


def status_message(image, lang=DEFAULT_LANG):
    if image is None:
        return tr(lang, "status_empty")
    width, height = image.size
    if is_equirect(image):
        return tr(lang, "status_360", w=width, h=height)
    return tr(lang, "status_fisheye", w=width, h=height, r=width / height)


def on_pano_change(image, lang):
    """Chargement : garde la photo pleine résolution et choisit le mode selon le ratio."""
    status = status_message(image, lang)
    if image is None:
        return status, None, gr.update()
    mode = MODE_EQUIRECT if is_equirect(image) else MODE_FISHEYE
    return status, np.asarray(image.convert("RGB")), gr.update(value=mode)


def on_lang_change(lang, image, mode):
    """Bascule FR / EN : libellés, choix du type de photo et message d'état ; choix mémorisé."""
    save_lang(lang)
    label = lambda key: gr.update(label=tr(lang, key))
    return (
        label("pano"),
        status_message(image, lang),
        gr.update(label=tr(lang, "mode"), choices=mode_choices(lang), value=mode),
        label("lens"), label("ratio"), label("yaw"), label("pitch"), label("fov"),
        label("auto_res"), label("long_side"),
        gr.update(value=tr(lang, "reset")),
        "",  # l'ancien message de frame était dans l'autre langue
    )


def validate_frame(src, mode, lens, yaw, pitch, fov, ratio, auto_res, long_side, lang=DEFAULT_LANG):
    """Calcule la frame en pleine résolution à partir de la photo d'origine."""
    if src is None:
        return None, tr(lang, "no_photo")

    src_h, src_w = src.shape[:2]
    native = native_long_side(mode, src_w, src_h, lens, fov)
    target = native if auto_res else long_side
    target = int(min(max(target, MIN_LONG_SIDE), MAX_LONG_SIDE))

    w, h = frame_size(ratio, target)
    frame = project_view(src, mode, lens, yaw, pitch, fov, w, h)

    lens_info = tr(lang, "lens_info", lens=lens) if mode == MODE_FISHEYE else ""
    info = (
        tr(lang, "frame_ok", w=w, h=h, ratio=ratio, yaw=yaw, pitch=pitch, fov=fov, lens_info=lens_info)
        + "  \n" + tr(lang, "native", native=round(native))
    )
    upscale = max(w, h) / native
    if upscale > 1.05:
        info += "  \n" + tr(lang, "upscale", k=upscale)
    return frame, info


DOWNLOAD_DIR = Path.home() / "Downloads"


def save_frame(*args):
    """Calcule la frame et l'enregistre en PNG dans le dossier Téléchargements."""
    frame, info = validate_frame(*args)
    if frame is None:
        return info
    _, mode, lens, yaw, pitch, fov, ratio = args[:7]
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"forge360_{stamp}_yaw{yaw:g}_pitch{pitch:g}_fov{fov:g}.png"
    path = DOWNLOAD_DIR / name
    Image.fromarray(frame).save(path)
    lang = args[9] if len(args) > 9 else DEFAULT_LANG
    return info + "  \n" + tr(lang, "saved", path=path)


def chain_js(dependency, js, **kwargs):
    """Enchaîne une fonction JS après un évènement (Gradio 4 : js=, Gradio 3 : _js=)."""
    try:
        return dependency.then(fn=None, js=js, **kwargs)
    except TypeError:
        return dependency.then(fn=None, _js=js, **kwargs)


VIEWER_HTML = f'<div id="{TAB_ID}_viewer"></div>'


def on_ui_tabs():
    lang0 = load_lang()  # langue choisie la dernière fois
    t = lambda key: tr(lang0, key)

    with gr.Blocks(analytics_enabled=False) as tab:
        src_full = gr.State(None)  # photo source pleine résolution (numpy)

        with gr.Row():
            with gr.Column(scale=2):
                # Viewer WebGL (javascript/forge360_v22.js) : vue redressée en direct
                gr.HTML(VIEWER_HTML, elem_id=f"{TAB_ID}_viewer_wrap")
                with gr.Row():
                    send = gr.Button("Send to img2img", variant="primary", scale=1,
                                     elem_id=f"{TAB_ID}_send_img2img")
                    # Masqué par le JS si l'extension Cleaner n'est pas installée
                    to_cleaner = gr.Button("🧹 Cleaner", scale=0, min_width=110,
                                           elem_id=f"{TAB_ID}_send_cleaner")
                    # Icône dessinée en CSS (style.css) : Forge Neo ne sert pas
                    # le fichier passé en icon=, l'image restait vide.
                    download = gr.Button("", scale=0, min_width=56,
                                         elem_id=f"{TAB_ID}_download",
                                         elem_classes=["forge360v22-download"])
                frame_info = gr.Markdown("", elem_id=f"{TAB_ID}_frame_info")

                # Éléments techniques masqués : la frame calculée et le bouton
                # qui la transmet à img2img via le mécanisme natif de Forge.
                frame = gr.Image(type="pil", interactive=False,
                                 elem_id=f"{TAB_ID}_frame", elem_classes=["forge360v22-hidden"])
                send_proxy = gr.Button("send", elem_id=f"{TAB_ID}_send_proxy",
                                       elem_classes=["forge360v22-hidden"])

            with gr.Column(scale=1):
                # value=load_lang : relu à chaque chargement de la page ; s'il diffère de
                # lang0, l'évènement change remet tous les libellés dans la bonne langue.
                lang = gr.Radio(
                    LANGS, value=load_lang, show_label=False, container=False,
                    elem_id=f"{TAB_ID}_lang", elem_classes=["forge360v22-lang"],
                )
                pano = gr.Image(
                    label=t("pano"),
                    type="pil",
                    elem_id=f"{TAB_ID}_pano",
                )
                status = gr.Markdown(status_message(None, lang0), elem_id=f"{TAB_ID}_status")

                mode = gr.Radio(
                    mode_choices(lang0), value=MODE_EQUIRECT,
                    label=t("mode"),
                    elem_id=f"{TAB_ID}_mode",
                )
                lens = gr.Slider(
                    LENS_MIN, LENS_MAX, value=LENS_DEFAULT, step=1,
                    label=t("lens"),
                    elem_id=f"{TAB_ID}_lens",
                )
                ratio = gr.Radio(
                    RATIOS, value=DEFAULT_RATIO,
                    label=t("ratio"),
                    elem_id=f"{TAB_ID}_ratio",
                )
                yaw = gr.Slider(-180, 180, value=0, step=1, label=t("yaw"),
                                elem_id=f"{TAB_ID}_yaw")
                pitch = gr.Slider(-90, 90, value=0, step=1, label=t("pitch"),
                                  elem_id=f"{TAB_ID}_pitch")
                fov = gr.Slider(10, 140, value=90, step=1, label=t("fov"),
                                elem_id=f"{TAB_ID}_fov")
                auto_res = gr.Checkbox(
                    value=True,
                    label=t("auto_res"),
                    elem_id=f"{TAB_ID}_auto_res",
                )
                long_side = gr.Slider(MIN_LONG_SIDE, MAX_LONG_SIDE, value=1024, step=64,
                                      label=t("long_side"),
                                      interactive=False,
                                      elem_id=f"{TAB_ID}_long_side")
                reset = gr.Button(t("reset"), elem_id=f"{TAB_ID}_reset")

        pano.change(fn=on_pano_change, inputs=[pano, lang], outputs=[status, src_full, mode])

        # Bascule de langue (le viewer JS suit le bouton coché de son côté)
        lang.change(
            fn=on_lang_change, inputs=[lang, pano, mode],
            outputs=[pano, status, mode, lens, ratio, yaw, pitch, fov, auto_res, long_side, reset, frame_info],
        )

        # Le viewer JS relit les sliders et suit le changement
        reset.click(fn=lambda: (0, 0, 90), outputs=[yaw, pitch, fov])

        auto_res.change(
            fn=lambda auto: gr.update(interactive=not auto),
            inputs=[auto_res],
            outputs=[long_side],
        )

        capture_inputs = [src_full, mode, lens, yaw, pitch, fov, ratio, auto_res, long_side, lang]

        # Send : calcule la frame, puis déclenche le bouton masqué d'envoi vers img2img
        # (Forge bascule sur l'onglet et place l'image comme image source ; Qwen Edit prend le relais).
        computed = send.click(fn=validate_frame, inputs=capture_inputs, outputs=[frame, frame_info])
        chain_js(computed, f"() => {{ gradioApp().querySelector('#{TAB_ID}_send_proxy').click(); }}")

        # Cleaner : calcule la frame, puis le JS la dépose dans l'onglet Cleaner (extension forge2_cleaner)
        cleaner_computed = to_cleaner.click(fn=validate_frame, inputs=capture_inputs,
                                            outputs=[frame, frame_info])
        chain_js(cleaner_computed, f"(img) => window.{TAB_ID}SendToCleaner(img)", inputs=[frame])

        # Téléchargement : enregistre la frame en PNG dans le dossier Téléchargements
        download.click(fn=save_frame, inputs=capture_inputs, outputs=[frame_info])

        paste_utils.register_paste_params_button(
            paste_utils.ParamBinding(
                paste_button=send_proxy,
                tabname="img2img",
                source_image_component=frame,
            )
        )

    return [(tab, TAB_TITLE, TAB_ID)]


script_callbacks.on_ui_tabs(on_ui_tabs)
