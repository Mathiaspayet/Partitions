"""
Navigation dans le lecteur (architecture §12.6 et §12.7) : implémentation Python de référence.

Le noyau Kotlin (appli Android) et le lecteur web (JavaScript) suivent exactement ces règles ; les
cas de test communs sont dans contrats/modes_de_page.json, contrats/setlist.json,
contrats/minutage.json et contrats/gestes_tete.json. Tout est écrit en fonctions pures sur des
dictionnaires (comme les contrats) : un état entre, un état sort.

Vocabulaire :
- une **position** est un index dans l'ordre de lecture de la partie (§5.3) ; positions[p] est
  l'index de la page affichée à la position p ;
- un **état** de lecture : {"position", "demi", "decalage", "retour"} ; « demi » (mode demi-page)
  vaut vrai quand l'écran montre le haut de la position suivante au-dessus du bas de la position
  courante ; « decalage » (mode défilement) est le nombre de pixels défilés depuis le haut de la
  première position ; « retour » est l'état d'où l'on a suivi un lien (bouton « ← retour ») ;
- un **mode** : {"type": "une_page"}, {"type": "deux_pages", "avance": 1 ou 2},
  {"type": "demi_page"} ou {"type": "defilement"} ;
- le **bord** : "fin" quand « suivante » ne peut plus avancer, "debut" quand « précédente » ne
  peut plus reculer (en setlist, c'est là qu'on passe au morceau voisin).
"""
import math

from . import ordre_lecture

MODES = ("une_page", "deux_pages", "demi_page", "defilement")
PAS_DEFILEMENT = 0.9  # une pression fait défiler de 90 % de la hauteur visible
MARGE_BORD_PX = 0.5  # en défilement, à moins d'un demi-pixel du bout, on est au bout



class ErreurNavigation(ValueError):
    """Partie ou mode inutilisable. « code » : mode_inconnu, partie_vide, defilement_incomplet."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# Contexte d'une partie
# ---------------------------------------------------------------------------


def contexte_partie(positions, mode, defilement=None):
    """
    Ce que la navigation doit savoir d'une partie : ses positions (pages dans l'ordre de lecture),
    le mode, et en défilement {"hauteur_ecran", "pages": [{"hauteur", "y0", "y1"} par page]}
    (hauteur affichée en pixels et bornes de la boîte dans le repère de lecture, voir
    geometrie.pages_defilement).
    """
    mode = dict(mode or {"type": "une_page"})
    if mode.get("type") not in MODES:
        raise ErreurNavigation("mode_inconnu", f"Mode de page inconnu : {mode.get('type')}")
    if mode["type"] == "deux_pages":
        mode["avance"] = 2 if mode.get("avance") == 2 else 1
    if not positions:
        raise ErreurNavigation("partie_vide", "Une partie a au moins une page.")
    contexte = {"positions": list(positions), "mode": mode}
    if mode["type"] == "defilement":
        if not defilement or defilement.get("hauteur_ecran") is None or defilement.get("pages") is None:
            raise ErreurNavigation("defilement_incomplet", "Le défilement demande la hauteur de l'écran et celle des pages.")
        hauteurs = [float(defilement["pages"][page]["hauteur"]) for page in positions]
        hauts = [0.0]
        for hauteur in hauteurs[:-1]:
            hauts.append(hauts[-1] + hauteur)
        contexte.update(
            hauteur_ecran=float(defilement["hauteur_ecran"]),
            pages=defilement["pages"],
            hauteurs=hauteurs,
            hauts=hauts,
            decalage_max=max(0.0, hauts[-1] + hauteurs[-1] - float(defilement["hauteur_ecran"])),
        )
    return contexte


def positions_de(nb_pages, ordre):
    """Les pages à lire : l'ordre de lecture de la partie, ou toutes ses pages dans l'ordre."""
    return ordre_lecture.positions(ordre, nb_pages)


def _etat(position, demi=False, decalage=None, retour=None):
    return {"position": position, "demi": demi, "decalage": decalage, "retour": retour}


def _sans_retour(etat):
    return _etat(etat["position"], etat["demi"], etat["decalage"], None)


# ---------------------------------------------------------------------------
# Défilement
# ---------------------------------------------------------------------------


def _position_au_decalage(contexte, decalage):
    """La position dont la page occupe le haut de l'écran (à une jonction : celle qui commence)."""
    position = 0
    for index, haut in enumerate(contexte["hauts"]):
        if haut <= decalage + 1e-9:
            position = index
    return position


def _decalage_vers(contexte, position, y=None):
    """Décalage qui met la hauteur y (repère de lecture) de la position en haut de l'écran."""
    decalage = contexte["hauts"][position]
    if y is not None:
        page = contexte["pages"][contexte["positions"][position]]
        y0, y1 = float(page["y0"]), float(page["y1"])
        if y1 > y0:
            decalage += (min(max(float(y), y0), y1) - y0) / (y1 - y0) * contexte["hauteurs"][position]
    return min(max(decalage, 0.0), contexte["decalage_max"])


def _etat_defilement(contexte, decalage, retour=None):
    return _etat(_position_au_decalage(contexte, decalage), False, decalage, retour)


# ---------------------------------------------------------------------------
# Une partie : écran, aller à, début, fin
# ---------------------------------------------------------------------------


def aller_a(contexte, position, y=None):
    """État qui montre la position (en entier) ; « y » (repère de lecture) ne sert qu'au défilement."""
    n = len(contexte["positions"])
    position = min(max(int(position), 0), n - 1)
    mode = contexte["mode"]
    if mode["type"] == "defilement":
        return _etat_defilement(contexte, _decalage_vers(contexte, position, y))
    if mode["type"] == "deux_pages" and mode["avance"] == 1 and position == n - 1 and n >= 2:
        # En avançant d'une page, le dernier écran est (n − 2, n − 1) : jamais une page seule à gauche.
        position = n - 2
    return _etat(position)


def etat_debut(contexte):
    return aller_a(contexte, 0)


def etat_fin(contexte):
    """Le dernier écran de la partie (celui où « suivante » arrive au bout)."""
    n = len(contexte["positions"])
    mode = contexte["mode"]
    if mode["type"] == "defilement":
        return _etat_defilement(contexte, contexte["decalage_max"])
    if mode["type"] == "deux_pages":
        return _etat(max(0, n - 2) if mode["avance"] == 1 else 2 * ((n - 1) // 2))
    return _etat(n - 1)


def ecran(contexte, etat):
    """Ce qui est affiché : liste de {"position", "page", "place"} (+ "y" en défilement)."""
    positions = contexte["positions"]
    p = etat["position"]
    mode = contexte["mode"]["type"]
    if mode == "deux_pages":
        resultat = [{"position": p, "page": positions[p], "place": "gauche"}]
        if p + 1 < len(positions):
            resultat.append({"position": p + 1, "page": positions[p + 1], "place": "droite"})
        return resultat
    if mode == "demi_page" and etat["demi"]:
        return [
            {"position": p + 1, "page": positions[p + 1], "place": "haut"},
            {"position": p, "page": positions[p], "place": "bas"},
        ]
    if mode == "defilement":
        resultat = []
        bas_ecran = etat["decalage"] + contexte["hauteur_ecran"]
        for position, (haut, hauteur) in enumerate(zip(contexte["hauts"], contexte["hauteurs"], strict=False)):
            if haut < bas_ecran and haut + hauteur > etat["decalage"]:
                resultat.append(
                    {"position": position, "page": positions[position], "place": "defilement", "y": haut - etat["decalage"]}
                )
        return resultat
    return [{"position": p, "page": positions[p], "place": "entiere"}]


def au_bout(contexte, etat):
    """Vrai si « suivante » ne peut plus avancer dans cette partie."""
    return _suivante(contexte, etat) is None


def au_debut(contexte, etat):
    """Vrai si « précédente » ne peut plus reculer (sans compter un retour de lien)."""
    return _precedente(contexte, etat) is None


def _suivante(contexte, etat):
    """État suivant, ou None au bout."""
    n = len(contexte["positions"])
    p = etat["position"]
    mode = contexte["mode"]
    if mode["type"] == "defilement":
        if etat["decalage"] >= contexte["decalage_max"] - MARGE_BORD_PX:
            return None
        decalage = min(etat["decalage"] + PAS_DEFILEMENT * contexte["hauteur_ecran"], contexte["decalage_max"])
        return _etat_defilement(contexte, decalage)
    if mode["type"] == "deux_pages":
        return _etat(p + mode["avance"]) if p + 2 <= n - 1 else None
    if mode["type"] == "demi_page":
        if etat["demi"]:
            return _etat(p + 1)
        return _etat(p, True) if p < n - 1 else None
    return _etat(p + 1) if p < n - 1 else None


def _precedente(contexte, etat):
    """État précédent (sans retour de lien), ou None au début."""
    p = etat["position"]
    mode = contexte["mode"]
    if mode["type"] == "defilement":
        if etat["decalage"] <= MARGE_BORD_PX:
            return None
        return _etat_defilement(contexte, max(etat["decalage"] - PAS_DEFILEMENT * contexte["hauteur_ecran"], 0.0))
    if mode["type"] == "deux_pages":
        return _etat(max(0, p - mode["avance"])) if p > 0 else None
    if mode["type"] == "demi_page":
        # « Précédente » défait exactement la dernière étape : de la page entière p, on revient à
        # l'écran partagé entre p − 1 et p.
        if etat["demi"]:
            return _etat(p)
        return _etat(p - 1, True) if p > 0 else None
    return _etat(p - 1) if p > 0 else None


def _meme_page(contexte, avant, apres):
    """Même page affichée ? (le bouton « ← retour » reste jusqu'au prochain changement de page)."""
    if contexte["mode"]["type"] == "defilement":
        return avant["position"] == apres["position"]
    return (avant["position"], avant["demi"]) == (apres["position"], apres["demi"])


def cible_lien(contexte, depuis, cible_page):
    """
    Position visée par un lien posé sur la position « depuis » : la première position après elle dont
    la page est cible_page, à défaut la première position de cette page ; None si la page n'est pas
    dans l'ordre de lecture (le lien ne fait alors rien).
    """
    candidates = [index for index, page in enumerate(contexte["positions"]) if page == cible_page]
    if not candidates:
        return None
    apres = [index for index in candidates if index > depuis]
    return apres[0] if apres else candidates[0]


def appliquer(contexte, etat, commande):
    """
    Applique une commande à l'état d'une partie ; renvoie (nouvel état, bord).

    Commandes : {"type": "suivante"}, {"type": "precedente"}, {"type": "retour"},
    {"type": "lien", "depuis": position, "cible_page": page, "cible_y": y},
    {"type": "aller_a", "position": p, "y": y facultatif}.
    """
    nature = commande["type"]
    retour = etat.get("retour")
    if nature == "suivante":
        suivant = _suivante(contexte, etat)
        if suivant is None:
            return etat, "fin"
        suivant["retour"] = retour if _meme_page(contexte, etat, suivant) else None
        return suivant, None
    if nature == "precedente":
        if retour is not None:
            return _sans_retour(retour), None
        precedent = _precedente(contexte, etat)
        if precedent is None:
            return etat, "debut"
        return precedent, None
    if nature == "retour":
        return (_sans_retour(retour), None) if retour is not None else (etat, None)
    if nature == "lien":
        cible = cible_lien(contexte, commande["depuis"], commande["cible_page"])
        if cible is None:
            return etat, None
        nouveau = aller_a(contexte, cible, commande.get("cible_y"))
        nouveau["retour"] = _sans_retour(etat)
        return nouveau, None
    if nature == "aller_a":
        return aller_a(contexte, commande["position"], commande.get("y")), None
    raise ValueError(f"Commande inconnue : {nature}")


def changer_mode(contexte, etat, mode, defilement=None):
    """Nouveau contexte et état quand on change de mode : on garde la position, on perd le retour."""
    nouveau = contexte_partie(contexte["positions"], mode, defilement)
    return nouveau, aller_a(nouveau, etat["position"])


# ---------------------------------------------------------------------------
# Setlist (§12.6) : préparation des éléments, puis un seul flux de pages
# ---------------------------------------------------------------------------

MOTIFS = {
    "partie": "",
    "recue": "",
    "pause": "",
    "texte": "",
    "tacet": "Tacet",
    "sans_partie": "Pas de partie",
    "fichier_manquant": "Partition manquante",
    "corbeille": "À la corbeille",
    "supprimee": "",
    "recue_absente": "Partition reçue sur une autre tablette, pas encore rangée",
}
JOUABLES = ("partie", "recue")
TITRE_PAUSE = "Pause"
TITRE_SUPPRIMEE = "Œuvre supprimée"
NUMEROTES = ("oeuvre", "fichier")


def preparer_setlist(elements, *, oeuvres, ma_partie, parties, recues):
    """
    Setlist.elements (§5.4) -> morceaux prêts pour le lecteur de CETTE tablette.

    oeuvres : {uuid: {"titre", "supprime"}} (une œuvre absente a été purgée) ; ma_partie :
    {uuid œuvre: uuid partie | "tacet" | None} (résultat du §7.2 dans le contexte de la setlist) ;
    parties : {uuid: {"libelle", "nb_pages", "ordre_lecture", "disponible"}} (« disponible » : PDF
    présent et vérifié sur la tablette) ; recues : {uuid import: {"nb_pages"}} (partitions reçues
    sur cette tablette). Les types d'éléments inconnus sont sautés (§6.7).
    """
    connus = [element for element in elements if element.get("type") in ("oeuvre", "fichier", "pause", "texte")]
    total = sum(1 for element in connus if element["type"] in NUMEROTES)
    morceaux = []
    numero = 0
    for element in connus:
        nature = element["type"]
        morceau = {
            "cle": element["cle"],
            "type": nature,
            "etat": None,
            "titre": "",
            "libelle": "",
            "numero": None,
            "total": total,
            "note": element.get("note") or "",
            "enchainer": bool(element.get("enchainer", False)),
            "partie": None,
            "positions": None,
        }
        if nature in NUMEROTES:
            numero += 1
            morceau["numero"] = numero
        if nature == "pause":
            morceau.update(etat="pause", titre=element.get("texte") or TITRE_PAUSE)
        elif nature == "texte":
            morceau.update(etat="texte", titre=element.get("texte") or "")
        elif nature == "fichier":
            morceau["titre"] = element.get("titre") or ""
            recue = recues.get(element.get("import"))
            if recue:
                morceau.update(etat="recue", positions=list(range(int(recue["nb_pages"]))))
            else:
                morceau["etat"] = "recue_absente"
        else:
            oeuvre = oeuvres.get(element.get("oeuvre"))
            if oeuvre is None:
                morceau.update(etat="supprimee", titre=TITRE_SUPPRIMEE)
            else:
                morceau["titre"] = oeuvre["titre"]
                choix = ma_partie.get(element["oeuvre"])
                if oeuvre.get("supprime"):
                    morceau["etat"] = "corbeille"
                elif choix == "tacet":
                    morceau["etat"] = "tacet"
                elif choix is None:
                    morceau["etat"] = "sans_partie"
                else:
                    partie = parties.get(choix) or {}
                    morceau.update(partie=choix, libelle=partie.get("libelle") or "")
                    if partie.get("disponible"):
                        morceau.update(
                            etat="partie", positions=positions_de(int(partie["nb_pages"]), partie.get("ordre_lecture"))
                        )
                    else:
                        morceau["etat"] = "fichier_manquant"
        morceau["motif"] = MOTIFS[morceau["etat"]]
        morceaux.append(morceau)
    return morceaux


def repere_morceau(morceau):
    """« 3/14 » pour un morceau numéroté ; None pour une pause ou un texte."""
    return f"{morceau['numero']}/{morceau['total']}" if morceau.get("numero") else None


def texte_ensuite(morceau):
    """« Ensuite : 5/14 Africa – Trompette en Sib 2 » (bandeau de fin de morceau)."""
    morceaux = ["Ensuite :"]
    repere = repere_morceau(morceau)
    if repere:
        morceaux.append(repere)
    morceaux.append(morceau["titre"])
    texte = " ".join(morceaux)
    complement = morceau["libelle"] if morceau["etat"] == "partie" else morceau["motif"]
    return f"{texte} – {complement}" if complement else texte


class Setlist:
    """
    Flux de pages d'une setlist : les morceaux jouables enchaînés, les autres éléments (pause, texte,
    tacet, partie manquante…) en pages plein écran passées d'une pression.

    État : {"element": cle, "position", "demi", "decalage", "retour"} ; position None sur une page
    plein écran. En défilement, la setlist reçoit la hauteur de l'écran et, pour chaque morceau
    jouable, pages_defilement[cle] (hauteur et bornes de chaque page, geometrie.pages_defilement).
    """

    def __init__(self, morceaux, mode, hauteur_ecran=None, pages_defilement=None):
        self.morceaux = list(morceaux)
        self.mode = mode
        self.hauteur_ecran = hauteur_ecran
        self.pages_defilement = pages_defilement or {}
        self.index = {morceau["cle"]: numero for numero, morceau in enumerate(self.morceaux)}
        self.contextes = {}
        for morceau in self.morceaux:
            if morceau["etat"] in JOUABLES:
                defilement = None
                if mode.get("type") == "defilement":
                    defilement = {"hauteur_ecran": hauteur_ecran, "pages": self.pages_defilement.get(morceau["cle"])}
                self.contextes[morceau["cle"]] = contexte_partie(morceau["positions"], mode, defilement)

    # États ------------------------------------------------------------------

    def _avec_element(self, cle, etat):
        return {"element": cle, **etat}

    def debut_element(self, numero):
        cle = self.morceaux[numero]["cle"]
        if cle in self.contextes:
            return self._avec_element(cle, etat_debut(self.contextes[cle]))
        return self._avec_element(cle, _etat(None))

    def fin_element(self, numero):
        cle = self.morceaux[numero]["cle"]
        if cle in self.contextes:
            return self._avec_element(cle, etat_fin(self.contextes[cle]))
        return self._avec_element(cle, _etat(None))

    def ouvrir(self, cle=None, position=None):
        """Début de la setlist, ou d'un élément (et d'une position) ; None si la setlist est vide."""
        if not self.morceaux:
            return None
        numero = self.index.get(cle, 0) if cle is not None else 0
        etat = self.debut_element(numero)
        if position is not None and etat["element"] in self.contextes:
            etat = self._avec_element(etat["element"], aller_a(self.contextes[etat["element"]], position))
        return etat

    @staticmethod
    def _partie(etat):
        return {cle: etat[cle] for cle in ("position", "demi", "decalage", "retour")}

    # Commandes --------------------------------------------------------------

    def appliquer(self, etat, commande):
        """Renvoie (nouvel état, bord) ; mêmes commandes qu'une partie, plus morceau_suivant,
        morceau_precedent et {"type": "aller_a", "element": cle}."""
        if etat is None:  # setlist vide : rien à afficher, on est à la fois au début et à la fin
            if commande["type"] in ("suivante", "morceau_suivant"):
                return None, "fin"
            return None, "debut" if commande["type"] in ("precedente", "morceau_precedent") else None
        nature = commande["type"]
        numero = self.index[etat["element"]]
        contexte = self.contextes.get(etat["element"])
        dernier = len(self.morceaux) - 1

        if nature in ("suivante", "precedente", "retour", "lien") and contexte is not None:
            nouveau, bord = appliquer(contexte, self._partie(etat), commande)
            if bord == "fin" and numero < dernier:
                return self.debut_element(numero + 1), None
            if bord == "debut" and numero > 0:
                return self.fin_element(numero - 1), None
            return self._avec_element(etat["element"], nouveau), bord
        if nature == "suivante":
            return (self.debut_element(numero + 1), None) if numero < dernier else (etat, "fin")
        if nature == "precedente":
            return (self.fin_element(numero - 1), None) if numero > 0 else (etat, "debut")
        if nature in ("retour", "lien"):
            return etat, None
        if nature == "morceau_suivant":
            return (self.debut_element(numero + 1), None) if numero < dernier else (etat, "fin")
        if nature == "morceau_precedent":
            return (self.debut_element(numero - 1), None) if numero > 0 else (etat, "debut")
        if nature == "aller_a":
            if commande.get("element") not in self.index:
                return etat, None
            return self.ouvrir(commande["element"], commande.get("position")), None
        raise ValueError(f"Commande inconnue : {nature}")

    def changer_mode(self, etat, mode, hauteur_ecran=None, pages_defilement=None):
        """Même élément et même position dans le nouveau mode (le retour de lien est perdu)."""
        position = etat["position"] if etat else None
        self.__init__(self.morceaux, mode, hauteur_ecran, pages_defilement)
        if etat is None:
            return None
        if etat["element"] in self.contextes:
            return self._avec_element(etat["element"], aller_a(self.contextes[etat["element"]], position))
        return self._avec_element(etat["element"], _etat(None))

    # Affichage --------------------------------------------------------------

    def affichage(self, etat):
        """
        {"ecran", "special", "repere", "bandeau"} pour l'état : « ecran » comme pour une partie, ou
        « special » {"titre", "motif"} pour une page plein écran (pause, texte, tacet…).
        """
        if etat is None:
            return {"ecran": [], "special": None, "repere": None, "bandeau": None}
        numero = self.index[etat["element"]]
        morceau = self.morceaux[numero]
        contexte = self.contextes.get(etat["element"])
        if contexte is None:
            contenu, special = [], {"titre": morceau["titre"], "motif": morceau["motif"]}
            fin = True
        else:
            contenu, special = ecran(contexte, self._partie(etat)), None
            fin = au_bout(contexte, self._partie(etat))
        bandeau = None
        if fin and numero < len(self.morceaux) - 1:
            suivant = self.morceaux[numero + 1]
            bandeau = {"texte": texte_ensuite(suivant), "note": suivant["note"] or None, "enchainer": morceau["enchainer"]}
        return {"ecran": contenu, "special": special, "repere": repere_morceau(morceau), "bandeau": bandeau}


# ---------------------------------------------------------------------------
# Tourne-page minuté (T5, §12.7)
# ---------------------------------------------------------------------------

VITESSE_MIN, VITESSE_MAX = 50, 200  # en %, 100 = le rythme du filage


class ErreurMinutage(ValueError):
    """Filage inutilisable. « code » : sequence, debut, horloge, retour_en_arriere, saut, incomplet, interrompu."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _repartir(durees, premiere, derniere, temps):
    """Partage « temps » (ms, entier) à parts égales entre les positions premiere..derniere."""
    nombre = derniere - premiere + 1
    base, reste = divmod(int(temps), nombre)
    for decalage in range(nombre):
        durees[premiere + decalage] = base + (1 if decalage < reste else 0)


def apprendre_minutage(positions, evenements):
    """
    Durées d'un filage. evenements : [{"t": ms, "type": "debut" | "ecran" | "fin" | "interruption",
    "premiere": position, "derniere": position}] — « debut » et « ecran » donnent la première et la
    dernière position affichées. Le temps passé sur un écran est attribué, à parts égales, aux
    positions qui le quittent quand la première position affichée avance ; « fin » partage le temps
    du dernier écran entre ses positions. Renvoie {"positions", "durees_ms"} ; lève ErreurMinutage.
    """
    n = len(positions)
    durees = [0] * n
    courant = derniere = t_courant = t_precedent = None
    for evenement in evenements:
        t, nature = int(evenement["t"]), evenement["type"]
        if t_precedent is not None and t < t_precedent:
            raise ErreurMinutage("horloge", "L'horloge du filage a reculé : recommencez le filage.")
        t_precedent = t
        if nature == "debut":
            if courant is not None:
                raise ErreurMinutage("sequence", "Le filage a été lancé deux fois : recommencez.")
            if evenement["premiere"] != 0:
                raise ErreurMinutage("debut", "Un filage commence à la première page : revenez au début.")
            courant, derniere, t_courant = 0, evenement["derniere"], t
            continue
        if courant is None:
            raise ErreurMinutage("sequence", "Le filage n'a pas été lancé.")
        if nature == "interruption":
            raise ErreurMinutage("interrompu", "Le filage a été interrompu : recommencez-le sans arrêt.")
        if nature == "fin":
            if derniere != n - 1:
                raise ErreurMinutage("incomplet", "Le filage s'est arrêté avant la dernière page : recommencez-le.")
            _repartir(durees, courant, n - 1, t - t_courant)
            return {"positions": list(positions), "durees_ms": durees}
        premiere = evenement["premiere"]
        if premiere < courant:
            raise ErreurMinutage("retour_en_arriere", "Le filage est revenu en arrière : recommencez-le sans arrêt.")
        if premiere > derniere + 1:
            raise ErreurMinutage("saut", "Le filage a sauté des pages : recommencez-le en tournant page par page.")
        if premiere > courant:
            _repartir(durees, courant, premiere - 1, t - t_courant)
            courant, t_courant = premiere, t
        derniere = max(derniere, evenement["derniere"])
    raise ErreurMinutage("incomplet", "Le filage ne s'est pas terminé : recommencez-le jusqu'au bout.")


def minutage_valide(minutage, positions):
    """Le minutage enregistré vaut-il pour cet ordre de lecture ? (ignoré s'il a changé depuis)"""
    if not isinstance(minutage, dict):
        return False
    durees = minutage.get("durees_ms")
    return (
        minutage.get("positions") == list(positions)
        and isinstance(durees, list)
        and len(durees) == len(positions)
        and all(isinstance(d, int) and not isinstance(d, bool) and d >= 0 for d in durees)
    )


def delai_tourne(minutage, contexte, etat, vitesse=100, fraction_coupure=0.5):
    """
    Délai (ms) entre l'arrivée sur l'écran « etat » et la prochaine pression automatique, ou None
    (pas de minutage valable, dernier écran, ou défilement). Vitesse en % (ramenée entre 50 et 200) :
    durée = durée apprise × 100 / vitesse. Demi-page : l'étape vers l'écran partagé arrive à
    fraction_coupure × durée (part de la boîte au-dessus de la coupure), la page entière suivante au
    reste de la durée. Deux pages : la durée des positions qui quittent l'écran.
    """
    positions = contexte["positions"]
    if not minutage_valide(minutage, positions):
        return None
    mode = contexte["mode"]
    if mode["type"] == "defilement" or au_bout(contexte, etat):
        return None
    vitesse = min(max(float(vitesse), VITESSE_MIN), VITESSE_MAX)

    def duree(position):
        return minutage["durees_ms"][position] * 100.0 / vitesse

    p = etat["position"]
    if mode["type"] == "deux_pages":
        return sum(duree(q) for q in range(p, p + mode["avance"]))
    if mode["type"] == "demi_page":
        fraction = min(max(float(fraction_coupure), 0.0), 1.0)
        return (1.0 - fraction) * duree(p) if etat["demi"] else fraction * duree(p)
    return duree(p)


def fraction_coupure(boite_lecture, coupure):
    """
    Part de la boîte (repère de lecture, [x0, y0, x1, y1]) au-dessus de la coupure de la demi-page,
    la coupure étant ramenée dans la boîte : sert à partager la durée d'une page en demi-page.
    """
    y0, y1 = float(boite_lecture[1]), float(boite_lecture[3])
    if y1 <= y0:
        return 0.5
    return (min(max(float(coupure), y0), y1) - y0) / (y1 - y0)


def barre_minutage(ecoule, delai, profil="classique"):
    """Remplissage de la barre (0 à 1) ; e-ink : 10 crans (0, 0,1… 1). None sans délai."""
    if delai is None or delai <= 0:
        return None
    if profil == "eink":
        return min(max(math.floor(float(ecoule) * 10 / float(delai)), 0), 10) / 10
    return min(max(float(ecoule) / float(delai), 0.0), 1.0)


def simuler_minutage(minutage, contexte, depart, evenements, jusqu_a, vitesse=100, fractions=None):
    """
    Déroulé du tourne-page minuté : à t = 0, l'écran « depart » s'affiche. Chaque écran lance son
    délai ; une pression manuelle (évènement {"t", "commande"}) passe toujours avant et recale le
    minutage (le délai repart de la pression, même si l'écran n'a pas changé). Renvoie la liste des
    pressions {"t", "origine": "auto" | "manuel", "position", "demi"} jusqu'à « jusqu_a » compris.
    fractions : par index de page, la part de la boîte au-dessus de la coupure (demi-page ; 0,5 si
    absente ou None).
    """
    fractions = fractions or []
    etat, t_ecran = depart, 0.0
    a_venir = sorted(evenements, key=lambda evenement: evenement["t"])
    pressions = []
    while True:
        page = contexte["positions"][etat["position"]]
        fraction = fractions[page] if page < len(fractions) and fractions[page] is not None else 0.5
        delai = delai_tourne(minutage, contexte, etat, vitesse, fraction)
        t_auto = t_ecran + delai if delai is not None else math.inf
        t_manuel = a_venir[0]["t"] if a_venir else math.inf
        if min(t_auto, t_manuel) > jusqu_a:
            return pressions
        if t_manuel <= t_auto:
            evenement = a_venir.pop(0)
            etat, _ = appliquer(contexte, etat, {"type": evenement["commande"]})
            t_ecran, origine = float(t_manuel), "manuel"
        else:
            etat, _ = appliquer(contexte, etat, {"type": "suivante"})
            t_ecran, origine = t_auto, "auto"
        pressions.append({"t": t_ecran, "origine": origine, "position": etat["position"], "demi": etat["demi"]})


# ---------------------------------------------------------------------------
# Geste de la tête (T4, §12.7)
# ---------------------------------------------------------------------------


class DetecteurGesteTete:
    """
    Machine à états nourrie par la caméra frontale : echantillon(t en ms, angle en degrés ou None si
    aucun visage) renvoie "droite" (page suivante), "gauche" (page précédente) ou None.
    Angle positif = tête tournée vers la droite de la personne (l'adaptateur Android règle le signe).

    États : attente_neutre (au départ, après une pause ou une absence : il faut d'abord revenir
    face à l'écran, |angle| < 10°), repos, tourne (|angle| > 25° depuis « debut »), maintenu (tourné
    depuis au moins 150 ms : on attend le retour sous 10°, au plus 2 s après le début), pause (1 s
    après un geste).
    """

    SEUIL_TOURNE = 25.0
    SEUIL_RETOUR = 10.0
    MAINTIEN_MIN_MS = 150
    MAINTIEN_MAX_MS = 2000
    PAUSE_MS = 1000
    ABSENCE_MAX_MS = 500

    def __init__(self):
        self.etat = "attente_neutre"
        self.direction = 0
        self.debut = None
        self.fin_pause = None
        self.dernier_t = None
        self.dernier_visage = None

    def echantillon(self, t, angle):
        if self.dernier_t is not None and t <= self.dernier_t:
            return None  # image en retard : ignorée
        self.dernier_t = t
        absent = self.dernier_visage is None or t - self.dernier_visage > self.ABSENCE_MAX_MS
        if absent and self.etat in ("repos", "tourne", "maintenu"):
            self.etat = "attente_neutre"
        if angle is None:
            return None
        self.dernier_visage = t
        valeur = abs(float(angle))
        direction = 1 if angle > 0 else -1

        if self.etat == "pause":
            if t < self.fin_pause:
                return None
            self.etat = "attente_neutre"
        if self.etat == "attente_neutre":
            if valeur < self.SEUIL_RETOUR:
                self.etat = "repos"
            return None
        if self.etat == "repos":
            if valeur > self.SEUIL_TOURNE:
                self.etat, self.direction, self.debut = "tourne", direction, t
            return None
        if self.etat == "tourne":
            if valeur > self.SEUIL_TOURNE and direction == self.direction:
                if t - self.debut >= self.MAINTIEN_MIN_MS:
                    self.etat = "maintenu"
            elif valeur > self.SEUIL_TOURNE:
                self.direction, self.debut = direction, t
            else:
                self.etat = "repos"
            return None
        # maintenu
        if t - self.debut > self.MAINTIEN_MAX_MS:
            self.etat = "attente_neutre"  # tête restée tournée : la personne regarde ailleurs
            return None
        if valeur > self.SEUIL_TOURNE and direction != self.direction:
            self.etat, self.direction, self.debut = "tourne", direction, t  # passée de l'autre côté
            return None
        if valeur < self.SEUIL_RETOUR:
            self.etat, self.fin_pause = "pause", t + self.PAUSE_MS
            return "droite" if self.direction > 0 else "gauche"
        return None
