"""
Gestionnaires des tâches de l'application « importation » (exécutées par le worker).

Exemple :

    from bibliotheque.taches import gestionnaire

    @gestionnaire("nom_de_la_tache")
    def ma_tache(tache):
        ...  # tache.parametres ; renvoie un dict (rangé dans tache.resultat)
"""
