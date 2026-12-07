// Forge 360 v2.2 — viewer 360° WebGL.
// Projette le panorama équirectangulaire en perspective (vue redressée) en temps réel.
// Glisser : orienter · Molette : zoom / dézoom · Double-clic : recentrer.
// Les valeurs sont synchronisées avec les sliders Gradio (yaw, pitch, FOV) :
// la frame validée côté Python utilise exactement la même projection.

(function () {
    "use strict";

    const ID = "forge360v22";
    const FOV_MIN = 10;
    const FOV_MAX = 140;
    const TEXTURE_LIMIT = 8192;

    // mode : 0 = 360° équirectangulaire, 1 = fisheye ; lens : angle diagonal de l'objectif source (°)
    const state = {
        yaw: 0, pitch: 0, fov: 90, ratio: [16, 9],
        mode: 0, lens: 180, panoW: 0, panoH: 0, hasPano: false, lang: "en",
    };
    let container, canvas, overlay, gl, uni = {}, tex;
    let dragging = false, lastX = 0, lastY = 0, syncTimer = null, drawPending = false;

    const app = () => (typeof gradioApp === "function" ? gradioApp() : document);
    const q = (sel) => app().querySelector(sel);

    // Textes du viewer, dans la langue du sélecteur de l'onglet
    const TEXTS = {
        fr: {
            empty: "Chargez une photo 360° ou fisheye · Glisser : orienter · Molette : zoom / dézoom · Double-clic : recentrer",
            native: "résolution native ≈ {n} px (côté long)",
            noWebgl: "WebGL2 indisponible dans ce navigateur : viewer désactivé.",
            webglError: "Erreur WebGL : {msg}",
            noCleaner: "Extension Cleaner introuvable : installez forge2_cleaner.",
        },
        en: {
            empty: "Load a 360° or fisheye photo · Drag: look around · Wheel: zoom in / out · Double-click: re-center",
            native: "native resolution ≈ {n} px (long side)",
            noWebgl: "WebGL2 is not available in this browser: viewer disabled.",
            webglError: "WebGL error: {msg}",
            noCleaner: "Cleaner extension not found: install forge2_cleaner.",
        },
    };
    const t = (key, vars = {}) =>
        (TEXTS[state.lang] || TEXTS.en)[key].replace(/\{(\w+)\}/g, (_, k) => vars[k]);

    // Position du bouton radio coché dans un groupe Gradio (-1 si aucun)
    function checkedIndex(name) {
        const radios = [...app().querySelectorAll(`#${ID}_${name} input[type=radio]`)];
        return radios.findIndex((r) => r.checked);
    }

    const VERT = `#version 300 es
in vec2 pos;
void main() { gl_Position = vec4(pos, 0.0, 1.0); }`;

    // Même convention que project_view() dans scripts/forge360_v22.py
    const FRAG = `#version 300 es
precision highp float;
uniform sampler2D pano;
uniform vec2 size;
uniform float yaw;
uniform float pitch;
uniform float focal;
uniform int mode;        // 0 = équirectangulaire, 1 = fisheye équidistant
uniform float halfLens;  // demi-angle diagonal de l'objectif source (rad)
uniform vec2 srcSize;    // dimensions de la photo source (px)
out vec4 color;
const float PI = 3.14159265358979;
void main() {
    vec2 p = gl_FragCoord.xy - size * 0.5;
    float x = p.x, y = p.y, z = focal;
    float cp = cos(pitch), sp = sin(pitch);
    float yp = y * cp + z * sp;
    float zp = -y * sp + z * cp;
    float ct = cos(yaw), st = sin(yaw);
    float xr = x * ct + zp * st;
    float zr = -x * st + zp * ct;
    vec3 d = normalize(vec3(xr, yp, zr));

    if (mode == 0) {
        float lon = atan(d.x, d.z);
        float lat = asin(clamp(d.y, -1.0, 1.0));
        color = texture(pano, vec2(lon / (2.0 * PI) + 0.5, 0.5 - lat / PI));
        return;
    }

    float theta = acos(clamp(d.z, -1.0, 1.0));
    if (theta > halfLens) { color = vec4(0.0, 0.0, 0.0, 1.0); return; }
    float phi = atan(d.y, d.x);
    float fs = 0.5 * length(srcSize) / halfLens;
    vec2 px = srcSize * 0.5 + fs * theta * vec2(cos(phi), -sin(phi));
    vec2 uv = px / srcSize;
    if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) {
        color = vec4(0.0, 0.0, 0.0, 1.0);
    } else {
        color = texture(pano, uv);
    }
}`;

    // ------------------------------------------------------------------ WebGL

    function compile(type, src) {
        const s = gl.createShader(type);
        gl.shaderSource(s, src);
        gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
        return s;
    }

    function initGL() {
        gl = canvas.getContext("webgl2");
        if (!gl) {
            overlay.textContent = t("noWebgl");
            return false;
        }
        const prog = gl.createProgram();
        gl.attachShader(prog, compile(gl.VERTEX_SHADER, VERT));
        gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, FRAG));
        gl.linkProgram(prog);
        gl.useProgram(prog);

        const buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
        const loc = gl.getAttribLocation(prog, "pos");
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

        for (const n of ["pano", "size", "yaw", "pitch", "focal", "mode", "halfLens", "srcSize"]) uni[n] = gl.getUniformLocation(prog, n);

        tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.uniform1i(uni.pano, 0);
        return true;
    }

    function draw() {
        drawPending = false;
        if (!gl) return;
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clearColor(0.08, 0.08, 0.08, 1);
        gl.clear(gl.COLOR_BUFFER_BIT);
        if (state.hasPano) {
            const longSide = Math.max(canvas.width, canvas.height);
            const focal = (longSide / 2) / Math.tan((state.fov * Math.PI / 180) / 2);
            gl.uniform2f(uni.size, canvas.width, canvas.height);
            gl.uniform1f(uni.yaw, state.yaw * Math.PI / 180);
            gl.uniform1f(uni.pitch, state.pitch * Math.PI / 180);
            gl.uniform1f(uni.focal, focal);
            gl.uniform1i(uni.mode, state.mode);
            gl.uniform1f(uni.halfLens, (state.lens * Math.PI / 180) / 2);
            gl.uniform2f(uni.srcSize, state.panoW, state.panoH);
            gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        }
        updateOverlay();
    }

    function requestDraw() {
        if (!drawPending) {
            drawPending = true;
            requestAnimationFrame(draw);
        }
    }

    // ------------------------------------------------------------------ Panorama

    function loadPano(src) {
        const img = new Image();
        img.onload = () => {
            if (!gl) return;
            state.panoW = img.naturalWidth;
            state.panoH = img.naturalHeight;
            const limit = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE), TEXTURE_LIMIT);
            let source = img;
            if (img.naturalWidth > limit) {
                const c = document.createElement("canvas");
                c.width = limit;
                c.height = Math.round(img.naturalHeight * limit / img.naturalWidth);
                c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
                source = c;
            }
            gl.bindTexture(gl.TEXTURE_2D, tex);
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
            state.hasPano = true;
            requestDraw();
        };
        img.src = src;
    }

    function watchPano() {
        const root = q(`#${ID}_pano`);
        if (!root) return;
        let last = null;
        const check = () => {
            const img = root.querySelector("img");
            const src = img && img.src && !img.src.endsWith(".svg") ? img.src : null;
            if (src === last) return;
            last = src;
            if (src) {
                loadPano(src);
            } else {
                state.hasPano = false;
                state.panoW = 0;
                requestDraw();
            }
        };
        new MutationObserver(check).observe(root, {
            subtree: true, childList: true, attributes: true, attributeFilter: ["src"],
        });
        check();
    }

    // ------------------------------------------------------------------ Sliders Gradio

    function rangeOf(name) {
        return q(`#${ID}_${name} input[type=range]`);
    }

    function readControls() {
        if (dragging || syncTimer) return;
        let changed = false;
        for (const name of ["yaw", "pitch", "fov", "lens"]) {
            const r = rangeOf(name);
            if (r && parseFloat(r.value) !== state[name]) {
                state[name] = parseFloat(r.value);
                changed = true;
            }
        }
        // Mode et langue : position du bouton coché (0 = 360° / français, 1 = fisheye / anglais),
        // indépendante du texte affiché
        const mode = checkedIndex("mode");
        if (mode >= 0 && mode !== state.mode) {
            state.mode = mode;
            changed = true;
        }
        const lang = checkedIndex("lang") === 0 ? "fr" : "en";
        if (lang !== state.lang) {
            state.lang = lang;
            changed = true;
        }
        const checked = q(`#${ID}_ratio input:checked`);
        if (checked) {
            const ratio = checked.value.split(":").map(Number);
            if (ratio[0] !== state.ratio[0] || ratio[1] !== state.ratio[1]) {
                state.ratio = ratio;
                layout();
            }
        }
        if (changed) requestDraw();
    }

    function writeSlider(name, value) {
        const el = q(`#${ID}_${name}`);
        if (!el) return;
        for (const input of el.querySelectorAll("input")) {
            if (input.type === "range" || input.type === "number") input.value = value;
        }
        const r = rangeOf(name);
        if (!r) return;
        if (typeof updateInput === "function") updateInput(r);
        else r.dispatchEvent(new Event("input", { bubbles: true }));
    }

    function scheduleSync() {
        clearTimeout(syncTimer);
        syncTimer = setTimeout(() => {
            writeSlider("yaw", Math.round(state.yaw));
            writeSlider("pitch", Math.round(state.pitch));
            writeSlider("fov", Math.round(state.fov));
            syncTimer = null;
        }, 150);
    }

    // ------------------------------------------------------------------ Interaction

    function wrapYaw(y) {
        return ((y + 180) % 360 + 360) % 360 - 180;
    }

    function degPerPixel() {
        const longCss = Math.max(canvas.clientWidth, canvas.clientHeight) || 1;
        return state.fov / longCss;
    }

    function bindInteraction() {
        canvas.addEventListener("pointerdown", (e) => {
            dragging = true;
            lastX = e.clientX;
            lastY = e.clientY;
            canvas.setPointerCapture(e.pointerId);
            canvas.classList.add("dragging");
        });
        canvas.addEventListener("pointermove", (e) => {
            if (!dragging) return;
            const k = degPerPixel();
            state.yaw = wrapYaw(state.yaw - (e.clientX - lastX) * k);
            state.pitch = Math.max(-90, Math.min(90, state.pitch + (e.clientY - lastY) * k));
            lastX = e.clientX;
            lastY = e.clientY;
            requestDraw();
        });
        const stop = () => {
            if (!dragging) return;
            dragging = false;
            canvas.classList.remove("dragging");
            scheduleSync();
        };
        canvas.addEventListener("pointerup", stop);
        canvas.addEventListener("pointercancel", stop);

        canvas.addEventListener("wheel", (e) => {
            e.preventDefault();
            state.fov = Math.max(FOV_MIN, Math.min(FOV_MAX, state.fov * Math.exp(e.deltaY * 0.001)));
            requestDraw();
            scheduleSync();
        }, { passive: false });

        canvas.addEventListener("dblclick", () => {
            state.yaw = 0;
            state.pitch = 0;
            state.fov = 90;
            requestDraw();
            scheduleSync();
        });

        // Sliders -> viewer (en direct pendant le glissé d'un slider)
        for (const name of ["yaw", "pitch", "fov", "lens"]) {
            const el = q(`#${ID}_${name}`);
            if (el) el.addEventListener("input", () => setTimeout(readControls, 0));
        }
        for (const name of ["ratio", "mode", "lang"]) {
            const el = q(`#${ID}_${name}`);
            if (el) el.addEventListener("change", () => setTimeout(readControls, 0));
        }
        // Filet de sécurité : changements faits côté Python (Recentrer, etc.)
        setInterval(readControls, 250);
    }

    // ------------------------------------------------------------------ Mise en page

    function layout() {
        const w = container.clientWidth;
        if (!w) return;
        const [a, b] = state.ratio;
        let cw = w, ch = w * b / a;
        const maxH = window.innerHeight * 0.7;
        if (ch > maxH) {
            ch = maxH;
            cw = ch * a / b;
        }
        canvas.style.width = `${Math.round(cw)}px`;
        canvas.style.height = `${Math.round(ch)}px`;
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.round(cw * dpr);
        canvas.height = Math.round(ch * dpr);
        requestDraw();
    }

    function updateOverlay() {
        if (!state.hasPano) {
            overlay.textContent = t("empty");
            return;
        }
        // Focale de la source (px/rad au centre), comme source_focal() côté Python
        const srcFocal = state.mode === 0
            ? state.panoW / (2 * Math.PI)
            : (Math.hypot(state.panoW, state.panoH) / 2) / ((state.lens * Math.PI / 180) / 2);
        const native = 2 * srcFocal * Math.tan((state.fov * Math.PI / 180) / 2);
        const lensInfo = state.mode === 1 ? ` · fisheye ${Math.round(state.lens)}°` : "";
        overlay.textContent =
            `Yaw ${Math.round(state.yaw)}° · Pitch ${Math.round(state.pitch)}° · FOV ${Math.round(state.fov)}°` +
            `${lensInfo} · ${state.ratio.join(":")} · ${t("native", { n: Math.round(native) })}`;
    }

    // ------------------------------------------------------------------ Démarrage

    function setup() {
        container = q(`#${ID}_viewer`);
        if (!container || container.dataset.ready) return;
        container.dataset.ready = "1";

        canvas = document.createElement("canvas");
        canvas.className = "forge360v22-canvas";
        overlay = document.createElement("div");
        overlay.className = "forge360v22-overlay";
        container.append(canvas, overlay);

        try {
            if (!initGL()) return;
        } catch (err) {
            overlay.textContent = t("webglError", { msg: err.message });
            return;
        }
        new ResizeObserver(layout).observe(container);
        bindInteraction();
        readControls();
        watchPano();
        layout();
    }

    // ------------------------------------------------------------------ Envoi vers Cleaner

    // Extension forge2_cleaner : onglet #tab_cleaner_tab, image d'entrée dans #Cleaner_image
    function cleanerTabButton() {
        if (!q("#tab_cleaner_tab")) return null;
        const buttons = gradioApp().querySelectorAll("#tabs > .tab-nav > button, #tabs > div > button");
        return [...buttons].find((b) => b.textContent.trim() === "Cleaner") || null;
    }

    function hideCleanerButtonIfMissing() {
        const btn = q(`#${ID}_send_cleaner`);
        if (btn && !cleanerTabButton()) btn.style.display = "none";
    }

    // Appelée après le calcul de la frame (Python) avec la valeur de l'image masquée
    window[`${ID}SendToCleaner`] = async function (img) {
        let url = img && typeof img === "object" ? img.url : null;
        if (!url) {
            const el = q(`#${ID}_frame img`);
            url = el ? el.src : null;
        }
        const tab = cleanerTabButton();
        const input = q("#Cleaner_image .forge-file-upload");
        if (!url) return [];
        if (!tab || !input) {
            alert(t("noCleaner"));
            return [];
        }
        try {
            const blob = await (await fetch(url)).blob();
            tab.click();
            const dt = new DataTransfer();
            dt.items.add(new File([blob], "forge360_frame.png", { type: blob.type || "image/png" }));
            input.value = "";
            input.files = dt.files;
            input.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
        } catch (err) {
            console.error("[Forge 360 v2.2] Envoi vers Cleaner impossible :", err);
        }
        return [];
    };

    function start() {
        setup();
        hideCleanerButtonIfMissing();
    }

    if (typeof onUiLoaded === "function") onUiLoaded(start);
    else document.addEventListener("DOMContentLoaded", () => setTimeout(start, 1000));
})();
