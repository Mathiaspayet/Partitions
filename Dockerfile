# ============================================================
# Image Partitions (architecture §1 et §11) : la même image sert à l'appli web (app), au worker
# et à la préparation de l'installation (voir docker/docker-entrypoint.sh).
# Construite sur une liste blanche (.dockerignore) : serveur/, docker/, aide/, contrats/,
# requirements.txt et l'APK produit par la CI. Ni docs/, ni android/, ni jeu-essai/, ni e2e/, ni ci/.
# ============================================================

# --- Étape 1 : rassembler les fichiers de /app ---------------------------------------------
# aide/ et l'APK peuvent manquer (premier essai, branche sans appli Android) : on les copie s'ils
# sont là, sans faire échouer la construction.
FROM python:3.11-slim-trixie AS sources
COPY . /contexte/
RUN set -eu; \
    mkdir -p /app; \
    cp -a /contexte/serveur/. /app/; \
    cp /contexte/docker/docker-entrypoint.sh /contexte/docker/sante_app.py /contexte/docker/sante_worker.py /app/; \
    cp -a /contexte/contrats /app/contrats; \
    if [ -d /contexte/aide ]; then cp -a /contexte/aide /app/aide; fi; \
    if [ -f /contexte/apk/partitions.apk ]; then \
      mkdir -p /app/apk; \
      cp /contexte/apk/partitions.apk /contexte/apk/version.json /app/apk/; \
    fi; \
    rm -rf /app/.local /app/staticfiles; \
    find /app -name __pycache__ -prune -exec rm -rf {} +

# --- Étape 2 : l'image publiée ---------------------------------------------------------------
FROM python:3.11-slim-trixie

# UTF-8 partout : noms de dossiers avec accents (« À importer », « été »...).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    LANG=C.UTF-8 \
    TZ=Europe/Paris

ARG BUILD_VERSION=dev
ARG BUILD_DATE=
ENV BUILD_VERSION=${BUILD_VERSION} \
    BUILD_DATE=${BUILD_DATE}

WORKDIR /app

# Tesseract (lecture du texte des scans) : français, anglais, allemand, italien, espagnol ;
# les modèles « eng » et « osd » (orientation des pages) viennent avec tesseract-ocr.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       tzdata tesseract-ocr tesseract-ocr-fra tesseract-ocr-deu tesseract-ocr-ita tesseract-ocr-spa \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY --from=sources /app /app

# Fichiers statiques rassemblés une fois pour toutes (servis par whitenoise). Les variables ne
# servent qu'à cette commande : rien n'est écrit dans /app en dehors de staticfiles/.
RUN chmod +x /app/docker-entrypoint.sh \
    && PARTITIONS_DONNEES=/tmp/construction DJANGO_SECRET_KEY=construction-de-l-image \
       python manage.py collectstatic --noinput \
    && rm -rf /tmp/construction

EXPOSE 8000
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["app"]
