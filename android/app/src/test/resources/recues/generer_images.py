"""
Images d'essai de la réception des partitions (tests Robolectric de l'appli, dossier recues/).

Pour les refaire (Pillow et pillow-heif nécessaires) :
    python3 generer_images.py android/app/src/test/resources/recues
"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw
import pillow_heif

pillow_heif.register_heif_opener()
dossier = Path(sys.argv[1])

def dessin(l, h, couleur):
    im = Image.new("RGB", (l, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([4, 4, l - 5, h - 5], outline="black", width=3)
    d.rectangle([8, 8, 8 + l // 4, 8 + h // 4], fill=couleur)  # repère en haut à gauche
    for y in range(h // 3, h - 10, 12):
        d.line([10, y, l - 10, y], fill="black", width=1)
    return im

# JPEG 160 x 100 dont l'EXIF dit « tourner de 90° » (orientation 6) : affiché 100 x 160.
im = dessin(160, 100, "red")
exif = Image.Exif()
exif[0x0112] = 6
im.save(dossier / "photo-exif6.jpg", "JPEG", quality=85, exif=exif.tobytes(), dpi=(150, 150))

# JPEG simple sans EXIF, en niveaux de gris.
dessin(120, 90, "gray").convert("L").save(dossier / "photo-gris.jpg", "JPEG", quality=85)

# PNG avec transparence.
png = Image.new("RGBA", (90, 60), (0, 0, 0, 0))
ImageDraw.Draw(png).ellipse([10, 10, 80, 50], fill=(0, 0, 255, 255))
png.save(dossier / "dessin.png", "PNG")

# HEIC (photo d'iPhone).
dessin(80, 120, "green").save(dossier / "photo.heic", "HEIF", quality=80)

# Un GIF : refusé.
dessin(40, 40, "blue").save(dossier / "anime.gif", "GIF")
