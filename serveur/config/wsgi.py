"""Point d'entrée de gunicorn (config.wsgi:application)."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

# Le journal des accès de gunicorn n'est pas dans LOGGING : ses secrets sont masqués ici (§2.2).
from config.journal import proteger_journaux_des_acces  # noqa: E402 - après le chargement de Django

proteger_journaux_des_acces()

# PARTITIONS_ADRESSES relue au démarrage (§6.6) : une adresse que les tablettes refuseraient, ou
# l'absence d'adresse https, est écrite clairement au journal du conteneur (et montrée sur la page État).
from synchro.services import signaler_adresses  # noqa: E402 - après le chargement de Django

signaler_adresses()
