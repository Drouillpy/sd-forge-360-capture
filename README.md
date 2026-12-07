# Forge 360 Capture (v2.2)

An extension for **[Stable Diffusion WebUI Forge Neo](https://github.com/Haoming02/sd-webui-forge-classic/tree/neo)** that turns a 360° photo (or a fisheye / wide-angle shot) into clean, undistorted flat frames, ready to send to **img2img**, to the **Cleaner** extension, or to your Downloads folder.

The typical use case: shoot or generate a 360° panorama of a place, aim a "virtual camera" at the spot you like, and send that frame to img2img, where an edit model (for example Forge's Qwen Image Edit mode) inserts a person or an object into the scene.

![Forge 360 Capture tab](images/screenshot.webp)

## Features

- **Interactive 360° viewer** (WebGL): the panorama is shown as a real rectilinear view, with no equirectangular distortion.
  - Drag to look around, use the mouse wheel to zoom (field of view), double-click to re-center.
  - An overlay shows yaw, pitch, FOV, aspect ratio and the native resolution available for the current view.
- **Two source types**, detected automatically from the image ratio:
  - **360° equirectangular (2:1)** panoramas.
  - **Fisheye / wide-angle** photos, with a *fisheye correction* slider (lens angle measured on the diagonal) to straighten lines.
- **English / French interface**: a language switch at the top of the tab changes every label, message and viewer hint instantly. Your choice is remembered (stored in `settings.json` in the extension folder).
- **Capture formats**: 1:1, 4:3, 3:2, 16:9, 21:9, 3:4, 2:3, 9:16.
- **Native resolution** (recommended): the frame is rendered at the resolution the source can actually provide for the chosen FOV, so it never looks pixelated. You can also set the long side manually (512–4096 px). A warning appears if the frame would be upscaled.
- **Full-resolution rendering**: frames are computed in Python from the original image, not from the on-screen preview.
- **Three outputs**:
  - **Send to img2img**: switches to img2img with the frame as the source image.
  - **🧹 Cleaner**: switches to the Cleaner tab ([forge2_cleaner](https://github.com/DenOfEquity/forge2_cleaner) extension) with the frame loaded in its canvas, so you can remove unwanted objects. The button is hidden when Cleaner is not installed.
  - **Download** (arrow icon): saves the frame as PNG in your `Downloads` folder, named with the yaw / pitch / FOV used.

## Installation

1. In Forge Neo, open **Extensions → Install from URL** and paste this repository's URL, then click **Install**.
   Or clone / copy this folder into `extensions/` of your Forge Neo install.
2. Restart Forge Neo. A new **360° Capture v2.2** tab appears.

No extra Python package is needed: the extension only uses what Forge already ships (Gradio, NumPy, OpenCV, Pillow).

## Usage

1. Pick your language (**English** / **Français**) at the top right of the tab.
2. Drop a 360° panorama (2:1) or a fisheye photo into **Source photo**. The source type is chosen automatically.
3. For a fisheye photo, adjust **Fisheye correction** until straight lines look straight.
4. Pick a **capture format** (16:9 by default).
5. Aim in the viewer: drag to look around, wheel to zoom. The yaw / pitch / FOV sliders follow and can also be set by hand.
6. Click **Send to img2img**, **🧹 Cleaner** or the **download** button.

Tips:
- Wider FOV = more of the scene and fewer pixels per degree; narrower FOV = zoomed-in detail. Keep an eye on the native resolution in the overlay.
- A FOV above ~100° gives strong perspective stretching at the edges, as with any rectilinear wide-angle lens.

## Notes

- The interface is available in English (default) and French.
- Tested with Forge Neo (Gradio 4).

## License

[MIT](LICENSE)
