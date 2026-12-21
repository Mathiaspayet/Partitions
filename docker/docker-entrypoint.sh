#!/bin/bash
# Point d'entrée de l'image Partitions (architecture §11.3, sur le modèle de triphotos).
# Le premier mot choisit le rôle du conteneur :
#   app                    -> appli web (gunicorn) ; seul ce rôle met la base à jour (migrations)
#   worker                 -> tâches de fond, en priorité basse ; n'écrit jamais le schéma de la base
#   preparer-installation  -> préparation de l'installation sur le NAS (Planificateur de tâches de DSM)
#   autre chose            -> exécuté tel quel (par exemple « python manage.py restaurer_sauvegarde … »)
set -e
cd /app

case "${1:-app}" in
  app)
    python manage.py migrate --noinput
    # --no-control-socket : la prise de pilotage de gunicorn ne sert pas ici
    # (et elle écrirait une erreur dans le journal, faute de dossier personnel).
    # gthread : 2 processus de 8 fils, pour que les longs téléchargements des tablettes
    # n'empêchent pas la page web de répondre.
    exec gunicorn config.wsgi:application \
      --no-control-socket \
      --bind 0.0.0.0:8000 \
      --worker-class gthread \
      --workers 2 \
      --threads 8 \
      --timeout 120 \
      --access-logfile - \
      --error-logfile -
    ;;
  worker)
    # Attendre que le conteneur app ait mis la base à jour (le worker ne migre jamais).
    python manage.py attendre_base --migrations
    # Priorité basse (processeur et disque) pour ne pas ralentir le NAS.
    if ionice -c 3 true 2>/dev/null; then
      exec ionice -c 3 nice -n 10 python manage.py worker
    fi
    exec nice -n 10 python manage.py worker
    ;;
  preparer-installation)
    shift
    exec python /app/exploitation/preparer_installation.py "$@"
    ;;
  *)
    exec "$@"
    ;;
esac
