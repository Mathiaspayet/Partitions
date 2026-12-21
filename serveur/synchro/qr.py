"""
QR code d'appairage en SVG (architecture §6.6), produit côté serveur et inséré dans la page.

Jamais une adresse d'image qui contiendrait le code : le dessin est dans le HTML lui-même.
Bibliothèque « qrcode » (épinglée dans requirements.txt), sortie SVG en chemins.
"""
import re

import qrcode
import qrcode.image.svg
from django.utils.html import escape
from django.utils.safestring import mark_safe


def svg(texte, *, titre="QR code"):
    """Le QR code de « texte » en SVG (sans taille fixe : la feuille de style la donne)."""
    code = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        border=4,  # zone blanche réglementaire autour du dessin
        image_factory=qrcode.image.svg.SvgPathImage,
    )
    code.add_data(texte)
    code.make(fit=True)
    dessin = code.make_image().to_string(encoding="unicode")
    dessin = re.sub(r"<\?xml[^>]*\?>", "", dessin)
    # La taille vient de la feuille de style ; le dessin garde ses proportions (viewBox).
    dessin = re.sub(r'\s(width|height)="[^"]*"', "", dessin, count=2)
    dessin = dessin.replace("<svg ", f'<svg class="qr-dessin" role="img" aria-label="{escape(titre)}" ', 1)
    return mark_safe(dessin)  # noqa: S308 - produit ici, sans texte venu de l'extérieur hors aria-label échappé
