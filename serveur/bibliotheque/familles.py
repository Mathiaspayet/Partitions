"""
Les parties montrées pour un morceau dans une formation (architecture §7.4) : la mienne d'abord, puis celles
de ma famille de pupitres (« tous les saxophones »), ou d'une autre famille choisie dans le petit sélecteur.

Fonctions pures sur des dictionnaires (mêmes champs que les « donnees » de la synchro, §6.2, plus « uuid » et
« supprime »), partagées avec le noyau Kotlin par contrats/familles.json. Rien n'est écrit en dur pour un
instrument : tout vient de Instrument.groupe, que la page des instruments et Claude peuvent changer.

    presents = groupes_presents(toutes_les_parties, instruments)     # le sélecteur
    miens = mes_groupes(pupitres, instruments, profil, ensemble)
    groupes = groupes_choisis(choix, miens, presents)                # None : toutes les parties
    parties_montrees(parties_du_morceau, instruments, groupes, ma_partie, mes_instruments(pupitres, ...))

« instruments » est toujours le dictionnaire {uuid: donnees} de TOUS les instruments : les libellés courts
dépendent de la famille entière.
"""
from . import correspondance, libelles
from .correspondance import TACET, TYPES_SANS_INSTRUMENT

# Valeurs du sélecteur, à côté du nom d'une famille.
MES_INSTRUMENTS = "mes"
TOUS = "tous"

# Après les parties d'instrument : grilles, lead sheets, paroles, le reste, et le conducteur en dernier.
_RANG_AUTRE, _RANG_CONDUCTEUR = 4, 5


def groupe_de(instrument):
    """La famille de pupitres d'un instrument ; sans famille, il forme la sienne."""
    return instrument.get("groupe") or instrument["nom"]


def _dans_l_ordre_du_conducteur(uuids_instruments, instruments):
    """Les familles de ces instruments, sans doublon, dans l'ordre du conducteur."""
    connus = {instruments[uuid]["uuid"]: instruments[uuid] for uuid in uuids_instruments if uuid in instruments}
    groupes = []
    for instrument in sorted(connus.values(), key=lambda i: (i.get("ordre") or 0, i["uuid"])):
        if groupe_de(instrument) not in groupes:
            groupes.append(groupe_de(instrument))
    return groupes


def groupes_presents(parties, instruments):
    """Les familles à proposer dans le sélecteur : celles qui ont au moins une partie en service."""
    return _dans_l_ordre_du_conducteur(
        {p.get("instrument") for p in parties if correspondance.est_candidate(p) and p.get("instrument")}, instruments
    )


def _pupitres_d_ici(pupitres, utilisateur, ensemble):
    """Les pupitres de la personne dans cette formation ; aucun ici : tous les siens."""
    siens = [p for p in pupitres if p.get("utilisateur") == utilisateur and not p.get("supprime")]
    return [p for p in siens if ensemble and p.get("ensemble") == ensemble] or siens


def mes_groupes(pupitres, instruments, utilisateur, ensemble=None):
    """
    Les familles que la personne joue dans cette formation ; sans pupitre ici, celles de tous ses pupitres.
    Liste vide : elle n'a aucun pupitre, on lui montre tout.
    """
    siens = _pupitres_d_ici(pupitres, utilisateur, ensemble)
    return _dans_l_ordre_du_conducteur({p.get("instrument") for p in siens}, instruments)


def mes_instruments(pupitres, instruments, utilisateur, ensemble=None):
    """Les instruments (uuid) des mêmes pupitres : ceux d'un pupitre principal, puis dans l'ordre du conducteur."""
    siens = [p for p in _pupitres_d_ici(pupitres, utilisateur, ensemble) if p.get("instrument") in instruments]
    siens.sort(key=lambda p: (not p.get("principal"), instruments[p["instrument"]].get("ordre") or 0, p["instrument"]))
    return list(dict.fromkeys(p["instrument"] for p in siens))


def groupes_choisis(choix, miens, presents):
    """
    Traduit le choix retenu sur l'appareil (MES_INSTRUMENTS, TOUS, ou le nom d'une famille) en liste de
    familles, ou None pour toutes les parties. Pas encore de choix, ou une famille disparue de la formation :
    comme « Mes instruments ».
    """
    if choix == TOUS:
        return None
    if choix in presents:
        return [choix]
    return list(miens) or None


def _numero(partie):
    """Rang d'un pupitre : « 1 » avant « 2 », « 1 & 2 » avec les premiers ; vide ou « solo » en tête."""
    # isdecimal, pas isdigit : « ² » est un chiffre pour isdigit, mais int() le refuse (Kotlin l'ignore aussi).
    numeros = [int(e) for e in correspondance.ensemble_pupitres(partie.get("pupitre")) if e.isdecimal()]
    return min(numeros, default=0)


def instrument_de_depart(ma_partie, instruments, groupes, mes_instruments=()):
    """
    L'instrument d'où partent les autres parties d'un morceau : celui de ma partie, sinon le premier des miens, s'il est
    d'une famille montrée. None (une autre famille, toutes les parties, aucun pupitre) : l'ordre du conducteur.
    ma_partie : ses données, ou None ; mes_instruments : résultat de mes_instruments().
    """
    if groupes is not None:
        for uuid in ((ma_partie or {}).get("instrument"), *mes_instruments):
            if uuid in instruments and groupe_de(instruments[uuid]) in groupes:
                return instruments[uuid]
    return None


def rang_instrument(instrument, depart=None):
    """
    Clé de tri : l'instrument de départ, ceux de sa famille qui le suivent dans l'ordre du conducteur, ceux qui le
    précèdent, puis les autres familles. Un alto lit « Ténor, Baryton, Soprano » : le soprano, rare, ne passe plus devant.
    """
    ordre = instrument.get("ordre") or 0
    if depart is None or instrument["uuid"] == depart["uuid"]:
        return (0, ordre)
    if groupe_de(instrument) != groupe_de(depart):
        return (3, ordre)
    return (1 if ordre >= (depart.get("ordre") or 0) else 2, ordre)


def _cle_de_tri(partie, instruments, depart):
    ordre, uuid = partie.get("ordre") or 0, str(partie["uuid"]).lower()
    instrument = instruments.get(partie.get("instrument"))
    if partie.get("type") == "conducteur":
        return (_RANG_CONDUCTEUR, 0, 0, ordre, uuid)
    if instrument is not None:
        return (0, rang_instrument(instrument, depart), _numero(partie), ordre, uuid)
    if partie.get("type") in TYPES_SANS_INSTRUMENT:
        return (1 + TYPES_SANS_INSTRUMENT.index(partie["type"]), 0, 0, ordre, uuid)
    return (_RANG_AUTRE, 0, _numero(partie), ordre, uuid)


def parties_montrees(parties, instruments, groupes, ma_partie=None, mes_instruments=()):
    """
    Les parties d'un morceau à montrer, dans l'ordre :
    1. ma partie (résultat de §7.2 : uuid, TACET ou None), toujours, quelle que soit la famille choisie ;
    2. celles des familles choisies : les autres pupitres de mon instrument, les instruments de sa famille qui le
       suivent dans l'ordre du conducteur, puis ceux qui le précèdent (rang_instrument) ; aucun instrument à moi dans
       ces familles : l'ordre du conducteur ; pour un même instrument, l'ordre des pupitres ;
    3. les grilles, lead sheets et paroles qui ne sont à aucun instrument.
    Toutes les parties (groupes=None) : en plus, celles dont l'instrument n'est pas reconnu, et le conducteur
    en dernier. Les anciennes versions et la corbeille n'y sont jamais.

    parties : celles du morceau (et ma partie, si elle vient d'un autre). Renvoie {"ma_partie": uuid, TACET ou
    None, "parties": [{"uuid", "libelle", "mienne"}], "total": nombre de parties en service du morceau}.
    """
    en_service = [p for p in parties if not p.get("supprime") and not p.get("remplacee_par")]
    mienne = next((p for p in en_service if p["uuid"] == ma_partie), None)

    def a_montrer(partie):
        if groupes is None:
            return True
        if partie.get("type") == "conducteur":
            return False
        instrument = instruments.get(partie.get("instrument"))
        if instrument is not None:
            return groupe_de(instrument) in groupes
        return partie.get("type") in TYPES_SANS_INSTRUMENT

    depart = instrument_de_depart(mienne, instruments, groupes, mes_instruments)
    autres = [p for p in en_service if p is not mienne and a_montrer(p)]
    autres.sort(key=lambda p: _cle_de_tri(p, instruments, depart))
    montrees = ([mienne] if mienne is not None else []) + autres
    return {
        "ma_partie": mienne["uuid"] if mienne is not None else (TACET if ma_partie == TACET else None),
        "parties": [
            {"uuid": partie["uuid"], "libelle": libelle, "mienne": partie is mienne}
            for partie, libelle in zip(montrees, libelles_courts(montrees, instruments), strict=True)
        ],
        "total": len(en_service),
    }


# ---------------------------------------------------------------------------
# Libellés courts
# ---------------------------------------------------------------------------


def nom_court(instrument, instruments):
    """
    « Saxophone alto » -> « Alto » : le premier mot est enlevé quand TOUS les instruments de la famille
    commencent par lui et gardent un nom. « Clarinette basse » reste entière : il y a aussi « Clarinette ».
    """
    groupe = instrument.get("groupe")
    if not groupe:
        return instrument["nom"]
    noms = [i["nom"].split() for i in instruments.values() if i.get("groupe") == groupe and not i.get("supprime")]
    premiers = {mots[0].lower() for mots in noms if mots}
    if len(noms) < 2 or len(premiers) != 1 or any(len(mots) < 2 for mots in noms):
        return instrument["nom"]
    reste = " ".join(instrument["nom"].split()[1:])
    return reste[:1].upper() + reste[1:]


def libelles_courts(parties, instruments):
    """
    Un libellé court par partie, dans le même ordre, pour les boutons d'une ligne :
    - un libellé écrit à la main ne change jamais ;
    - le nom court de l'instrument, seulement si toutes ces parties sont de la même famille ;
    - la transposition et la clé, seulement si elles ne sont pas celles, habituelles, de l'instrument ;
    - deux libellés courts identiques : ces parties reprennent leur libellé complet.
    """
    de_ces_parties = [instruments[p["instrument"]] for p in parties if p.get("instrument") in instruments]
    une_seule_famille = len({groupe_de(instrument) for instrument in de_ces_parties}) == 1
    courts = [_libelle_court(p, instruments, abrege=une_seule_famille) for p in parties]
    return [
        partie["libelle"]
        if partie.get("libelle")
        else (court if courts.count(court) == 1 else libelles.libelle_auto(partie, instruments.get(partie.get("instrument"))))
        for partie, court in zip(parties, courts, strict=True)
    ]


def _libelle_court(partie, instruments, *, abrege):
    if partie.get("libelle"):
        return partie["libelle"]
    instrument = instruments.get(partie.get("instrument"))
    if instrument is None or (partie.get("type") or "partie") != "partie":
        return libelles.libelle_auto(partie, instrument)
    transposition = partie.get("transposition") or ""
    habituelle = transposition == (instrument.get("transposition_defaut") or "")
    # libelle_auto n'écrit pas « en Ut » : ici, un saxophone alto en Ut est une exception à signaler.
    en_ut = " en Ut" if transposition == "ut" and not habituelle and instrument.get("transposition_defaut") else ""
    return libelles.libelle_auto(
        {**partie, "transposition": "" if habituelle else transposition},
        {**instrument, "nom": (nom_court(instrument, instruments) if abrege else instrument["nom"]) + en_ut},
    )


# ---------------------------------------------------------------------------
# Objets de la base
# ---------------------------------------------------------------------------


def donnees_instruments(liste):
    """{uuid: donnees} pour des Instrument de la base (les passer tous)."""
    return {
        str(instrument.uuid): {
            **correspondance.donnees_instrument(instrument),
            "groupe": instrument.groupe,
            "supprime": instrument.supprime,
        }
        for instrument in liste
    }


def donnees_partie(partie):
    """Les champs utiles ici d'une Partie de la base (oeuvre, instrument et remplacee_par déjà chargés)."""
    return {**correspondance.donnees_partie(partie), "libelle": partie.libelle, "tonalite": partie.tonalite}
