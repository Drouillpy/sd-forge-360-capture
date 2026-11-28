# Forge 360 v2

Une extension pour **Forge Neo**. Elle sert à charger une photo 360° (au format équirectangulaire 2:1), à viser une vue à plat avec l'orientation horizontale (yaw), l'orientation verticale (pitch) et le champ de vision (FOV), puis à envoyer la frame capturée dans l'onglet **img2img**. Le mode Qwen Edit de Forge prend ensuite le relais pour y intégrer un personnage ou un objet.

## Installation

Copier ou cloner ce dossier dans `extensions/` de Forge Neo, puis redémarrer l'interface. Un onglet **360° Capture v2** apparaît. La v1 (dossier « Extension Forge 360 », tag `v1`) peut rester installée à côté.

## Avancement

- [x] Section 1 : squelette de l'extension et onglet
- [x] Section 2 : viewer 360° (yaw / pitch / FOV)
- [x] Section 3 : capture de la vue à plat
- [x] Section 4 : bouton « Send to img2img »
- [x] Section 5 : viewer 360° WebGL (vue redressée, glisser / molette / double-clic)
- [x] Section 6 : résolution native automatique et alerte de pixellisation
- [x] Section 7 (v2) : photos fisheye / grand-angle et curseur « Correction fisheye »
- [x] Section 8 (v2) : boutons « Send to img2img » et téléchargement (dossier Téléchargements), sans affichage de la frame
