"""
Pages HTML envoyées compressées (gzip) : la page d'une formation passe d'environ 190 Ko à moins de 25, ce qui
se sent en 4G. Django s'en charge (`GZipMiddleware`, qui brouille aussi la longueur contre l'attaque BREACH) ;
ici on le limite aux pages :

- jamais les fichiers (PDF, images, APK) : déjà compressés, et servis par morceaux (`Range`, `Content-Length`,
  ETag = empreinte), ce qu'une compression casserait ;
- jamais l'API des tablettes, dont les versions déjà installées doivent recevoir exactement la même chose ;
- les fichiers statiques ne passent pas ici : dans l'image, WhiteNoise les sert compressés par « collectstatic » (config/settings.py).
"""
from django.middleware.gzip import GZipMiddleware


class CompressionPagesMiddleware(GZipMiddleware):
    def process_response(self, request, response):
        est_page = response.headers.get("Content-Type", "").split(";")[0].strip() == "text/html"
        if response.streaming or response.status_code == 206 or not est_page:
            return response
        return super().process_response(request, response)
