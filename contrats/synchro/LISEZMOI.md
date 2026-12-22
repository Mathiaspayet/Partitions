# Scénarios de synchronisation

Quatre fichiers, rejoués par le serveur (`serveur/bibliotheque/tests/test_echanges_scenarios.py`, banc
dans `test_echanges_banc.py`) et par le noyau Kotlin de l'appli contre un serveur de test :

| Fichier | Ce qui est vérifié | Architecture |
| --- | --- | --- |
| `tirage.json` | plafond, tri global, pages et curseur, 2 Mo, pierres tombales, mode complet, réinitialisation | §6.2, §6.3 |
| `envoi.json` | validation, idempotence, création, fusion par champ, conflits, dates des changements | §6.4 |
| `corbeille.json` | corbeille par lot, restauration avec les annotations faites hors ligne, vidage et seuil | §4.0.5, §6.3 |
| `tablettes.json` | moteur de la tablette : hors ligne, coupure, rebasage, réinitialisation, garde-fou, restauration de la base | §12.3, §6.3, §6.5 |

Ces fichiers sont produits par `contrats/outils/generer_scenarios_synchro.py` : on modifie le script,
puis on le relance (un test vérifie qu'ils sont à jour). **Aucun scénario ne perd une annotation** : le
banc le vérifie à la fin de chaque scénario qui a des tablettes (une annotation créée sur une tablette
et pas effacée par la personne est sur le NAS, active ou dans le lot d'un parent à la corbeille, ou
bien dans les rejets de la tablette avec ses données copiées dans l'historique du NAS).

## Forme d'un fichier

```json
{"version": 1, "description": "…", "scenarios": [
  {"nom": "renvoi_d_un_changement_deja_applique",
   "description": "…", "regles": ["§6.4.3 étape 2"],
   "maintenant": "2026-12-22T19:00:00Z",
   "etat_initial": {…}, "etapes": [{…}, …], "attendu_final": {…}}]}
```

- `maintenant` : l'heure du serveur au début du scénario ; elle ne bouge que par l'étape `avancer`.
- Les **révisions** dépendent du serveur : on ne les écrit jamais en dur. Deux symboles les remplacent,
  partout dans un corps d'envoi ou un `depuis` : `"marque:<nom>"` (valeur du compteur notée par l'étape
  `marquer`) et `"actuelle:<uuid>"` (révision actuelle de cet objet sur le serveur, au moment de
  l'étape).
- Comparaison des valeurs attendues : un objet attendu peut omettre des clés ; une liste attendue a la
  même longueur que l'obtenue et se compare élément par élément ; les nombres et textes sont égaux et de
  même type JSON.

## État initial

```json
{"comptes": [{"nom": "camille", "profil": "<uuid du Profil>", "nom_affiche": "Camille"}],
 "appareils": [{"nom": "Tablette de Camille", "uuid": "…", "compte": "camille"}],
 "objets": [{"type": "partie", "uuid": "…", "donnees": {…}, "supprime"?: true,
             "suppression_directe"?: true, "lot"?: "<uuid>", "modifie_le_contenu"?: "…"}],
 "series": [{"type": "annotation", "nombre": 600, "uuid": "a1000000-0000-4000-8000-{n12}",
             "donnees": {…}, "bourrage_octets"?: 300000}],
 "tablettes": [{"nom": "A", "appareil": "Tablette de Camille", "compte": "camille",
                "decalage_s"?: 7200, "age_ms"?: false, "limite"?: 500}]}
```

- `objets` : créés dans l'ordre, au format `donnees` du tirage (§6.2), avec deux facilités : un
  instrument se donne par son nom (`"Trompette"`), et une partie a
  `"fichier": {"sha256", "nb_pages", "taille"?}` (le fichier est créé, ses `pages` sont vierges).
  Sans `modifie_le_contenu`, il vaut `maintenant − 1 h`.
- `series` : `nombre` objets tirés du même modèle ; `{n}` et `{n12}` (n sur 12 chiffres) sont remplacés
  dans les textes. `bourrage_octets` ajoute `"bourrage": "xxx…"` dans `donnees.donnees` (objets lourds).
- `tablettes` : tablettes simulées (moteur de §12.3) ; `decalage_s` : avance de leur horloge sur celle du
  serveur ; `age_ms: false` : elles ont redémarré, donc n'envoient pas `age_ms` (§6.4.4).

## Étapes du serveur

| `action` | Champs | Effet |
| --- | --- | --- |
| `avancer` | `secondes` | l'heure du serveur avance |
| `marquer` | `nom` | note la valeur actuelle du compteur de révisions |
| `envoyer` | `compte`, `appareil` (ou absent : lecteur web, `via: "web"`), `corps` (corps de `POST /api/v1/synchro`), `attendu` | envoi de changements |
| `tirer` | `depuis`, `limite`, `complet`?, `attendu` | une page de `GET /api/v1/synchro` |
| `tirer_tout` | `depuis`, `limite`, `pendant`?, `attendu` | toutes les pages ; `pendant` : étapes exécutées après la page `apres_page` |
| `creer` | comme un élément de `objets` | écriture faite sur le NAS (import, site) |
| `ecrire` | `type`, `uuid`, `donnees`, `compte` | modification sur le site (setlist : `enregistrer_setlist`) |
| `mettre_a_la_corbeille`, `restaurer` | `type`, `uuid`, `compte` | §4.0.5, depuis le site |
| `vider_corbeille` | `compte`, `attendu`? (`{"lignes": {type: nombre}}`) | §4.0.5 |
| `remplacer_partie` | `uuid`, `nouvel_uuid`, `fichier`, `compte` | nouvelle version d'une partie (§4.1) |
| `sauvegarder`, `restaurer_sauvegarde` | `ancien_nas` (facultatif) | sauvegarde de la base, puis restauration avec une nouvelle époque (§6.5) comme `sauvegardes.restaurer()` : le compteur reprend au plus grand des deux et `revision_restauration` (M) publie celui de la sauvegarde ; avec `"ancien_nas": true`, un NAS d'avant ce champ (compteur recopié tel quel, M non publié) |
| `panne` | `nombre` | les `nombre` prochains changements reçus lèvent une exception imprévue : `refuse` `erreur_serveur`, rien d'écrit ni de tracé (§6.4.3) |
| `verifier` | comme `attendu_final` | vérification en cours de route |

`attendu` d'un **envoi** : `resultats` (un par changement, dans l'ordre) avec `uuid`, `statut`,
`erreur`, `id_changement`, `objet` (sous-ensemble de l'objet renvoyé, ou `null` : pas d'objet dans la
réponse), `revision_inchangee` (vrai : la révision de l'objet n'a pas bougé), `message_contient` ; et
`decalage_horloge_s` de l'appareil. Tout résultat autre que `applique` a un message non vide.

`attendu` d'un **tirage** : `encore`, `reinitialiser`, `seuil`, `nombre` (d'objets), `revision`
(nombre, `"plafond"` = `revision_serveur`, `"dernier_objet"` = révision du dernier objet), `par_type`,
`uuids` (ordre relatif de ces uuid), `objets` (sous-ensembles, par uuid), `absents` (uuids). Pour
`tirer_tout` : `pages`, `par_type`, `uuids_distincts`, `contient`. Toujours vérifié : objets triés par
révision, aucune au-delà de `revision_serveur`, curseur qui n'avance jamais à reculons.

## Étapes d'une tablette

Une étape avec `"tablette": "A"` s'adresse à la tablette simulée `A` :

| `action` | Champs | Effet |
| --- | --- | --- |
| `creer` | `type`, `uuid`, `donnees` | création locale, hors ligne |
| `modifier` | `uuid`, `donnees` (pour `pages` : `{"1": {"rotation": 90}}`) | modification locale |
| `supprimer` | `uuid` | suppression locale (gomme, setlist supprimée…) |
| `synchroniser` | `attendu`? | `GET /moi`, réconciliation si l'époque a changé, envoi de la file, tirage (§12.3 règle 2) ; `attendu` compte aussi les renvois de la réconciliation |
| `confirmer_retrait` | `attendu`? | bouton du garde-fou des 50 % (§6.3 étape 5) : rien si le garde-fou n'est pas levé ; sinon envoi de la file puis tirage complet qui retire les absents sans garde-fou |
| `envoyer` | `perdre_reponse`?, `pendant`? (étapes locales faites pendant l'envoi), `attendu`? | envoi seul ; `perdre_reponse` : coupure, la réponse n'arrive jamais |
| `tirer` | — | tirage seul |
| `redemarrer` | — | nouveau `BOOT_COUNT` : plus d'`age_ms` pour les modifications d'avant |
| `verifier` | `objets` (`uuid`, `donnees`?, `en_attente`?), `absents`, `en_attente` (taille de la file), `rejets`, `nombre` (`{type: n}`), `journal_contient`, `curseur` (`"serveur"`), `garde_fou` (indicateur levé ou non) | état local |

`attendu` d'un envoi de tablette : `statuts` (`{"applique": 2}`, exact) et `resultats` (par uuid).

## Vérifications finales (`attendu_final`, et l'étape `verifier`)

- `objets` : `{"type", "uuid", "supprime"?, "suppression_directe"?, "modifie_le_contenu"?, "donnees"?}`,
  comparé à l'objet du serveur au format du tirage ;
- `absents` : `{"type", "uuid"}` effacés définitivement du serveur ;
- `compter` : `{"type", "supprime"?, "titre_contient"?, "nombre"}` ;
- `historique` : `{"action", "objet_uuid"?, "nombre"?, "details_contient"?}` (lignes de `Historique`) ;
- `seuil` : valeur de `plus_ancienne_revision_conservee` (`"positif"` : plus grande que 0) ;
- `tablettes` : `{"A": <comme l'étape verifier>}`.

## Règles du moteur de la tablette appliquées par le banc

Le banc (`TabletteSimulee`) suit §12.3 et §6.3 ; deux précisions y sont écrites (architecture §6.4.3
étape 3 et §12.3 règle 4) : un changement d'une ligne qui n'existe plus sur le NAS (corbeille vidée) est
refusé `objet_efface` ; si la tablette peut créer ce type, la ligne reste en attente et repart en entier
comme une création (`base_revision: null`, nouvel `id_changement`) au lieu d'aller dans les rejets. Une
ligne en attente absente du tirage complet d'une réinitialisation est gardée et repart de même. Un refus
`erreur_serveur` laisse la ligne en attente, renvoyée avec le même `id_changement`. Le rebasage ne
repose que ce qui a changé depuis l'envoi, `pages` réglage par réglage. La réconciliation après une
restauration compare les contenus, jamais les numéros de révision (§12.3 règle 8 b) ; le banc et le
noyau Kotlin appliquent la même règle (`TabletteSimulee.reconcilier`, `MoteurSynchro.prendreReconciliation`).
Une version reçue ou acquittée garde la date que le NAS lui donne (`modifie_le_contenu`) : la réconciliation
s'en sert pour savoir laquelle de deux versions est la plus récente, et la renvoie sans `horloge_envoi`,
dans une requête à part (§6.4.4). Un rejet `parent_efface` n'empêche pas de rendre l'objet à la
réconciliation suivante.
