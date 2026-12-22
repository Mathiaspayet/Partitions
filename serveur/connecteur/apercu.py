"""
Ce que ferait la validation de plusieurs imports à la suite, montré à la personne avant son accord
(outil valider_imports, architecture §10.1).

Pris un par un (lectures.ce_que_ferait), trois fichiers du même dossier annoncent chacun « crée l'œuvre »,
alors que le premier rangé la crée et que les autres la rejoignent (importation/actualisation.py). Cet aperçu
suit donc l'ordre du rangement, sans rien écrire : ce qu'un fichier de la liste crée compte pour les suivants.
"""
from importation import actualisation, services
from importation import proposition as rapprochement
from importation.models import Import

from . import lectures


def du_lot(imports):
    """{"imports": [ce que fera chacun], "en_tout": {œuvres créées, œuvres existantes complétées, parties}}."""
    lot = _Lot()
    return {"imports": [lot.ajouter(imp) for imp in imports], "en_tout": lot.totaux()}


class _Lot:
    def __init__(self):
        self.creees = []  # œuvres créées par les fichiers précédents : fiche, import et « numéro »
        self.completees = set()  # uuid des œuvres déjà dans la bibliothèque
        self.rangees = []  # (œuvre, segment, nom du fichier) de chaque partie rangée avant
        self.remplacees = set()  # uuid des parties qui auront une nouvelle version
        self.parties = 0

    def totaux(self):
        return {
            "oeuvres_creees": len(self.creees),
            "oeuvres_existantes_completees": len(self.completees),
            "parties": self.parties,
        }

    def ajouter(self, imp):
        resume = lectures.ce_que_ferait(imp)
        proposition = actualisation.actualiser(imp, imp.proposition)
        segments = [segment for segment in proposition["segments"] if not segment.get("ecarte")]
        oeuvres = {oeuvre["cle"]: oeuvre for oeuvre in proposition["oeuvres"]}
        cibles, nouvelles = {}, []
        for ligne in resume["oeuvres"]:
            oeuvre = oeuvres[ligne["cle"]]
            if oeuvre.get("existante"):
                cibles[ligne["cle"]] = str(oeuvre["existante"])
                continue
            creee = self._deja_creee(imp, oeuvre)
            if creee is None:
                creee = {"numero": len(self.creees) + len(nouvelles), "imp": imp, "fiche": dict(oeuvre)}
                nouvelles.append(creee)
            else:
                ligne["action"] = f"complète l'œuvre créée par « {services.nom_affiche(creee['imp'])} »"
            cibles[ligne["cle"]] = creee["numero"]
        a_choisir = actualisation.a_choisir(imp.proposition, proposition) or self._meme_partie(segments, cibles)
        if a_choisir:
            # Le worker s'arrêtera et demandera : rien de ce fichier ne compte pour les suivants.
            resume["a_choisir"] = a_choisir
            return resume
        self.creees += nouvelles
        self.completees |= {cible for cible in cibles.values() if isinstance(cible, str)}
        self.parties += len(segments)
        for segment in segments:
            self.rangees.append((cibles[segment["oeuvre"]], segment, services.nom_affiche(imp)))
            if segment.get("remplace"):
                self.remplacees.add(str(segment["remplace"]))
        return resume

    def _deja_creee(self, imp, oeuvre):
        """L'œuvre d'un fichier précédent que celle-ci rejoindra : même règle que actualisation._rejoindre()."""
        dossier = (imp.nom_origine or "").rpartition("/")[0]
        if imp.source != Import.Source.CLAUDE or not dossier or oeuvre.get(actualisation.MARQUE_OEUVRE):
            return None
        memes = [
            creee for creee in self.creees
            if creee["imp"].source == Import.Source.CLAUDE and creee["imp"].nom_origine.startswith(f"{dossier}/")
            and actualisation.meme_oeuvre(oeuvre, creee["fiche"])
        ]  # fmt: skip
        return memes[0] if len(memes) == 1 else None

    def _meme_partie(self, segments, cibles):
        """Un message si un fichier précédent de la liste range la même partie de la même œuvre, ou None."""
        for segment in segments:
            cible = cibles[segment["oeuvre"]]
            fichiers = [nom for oeuvre, rangee, nom in self.rangees if oeuvre == cible and _pareils(segment, rangee)]
            if not fichiers:
                continue
            if segment.get("remplace"):
                a_demander = str(segment["remplace"]) in self.remplacees
            else:
                a_demander = not segment.get(actualisation.MARQUE_PARTIE) and len(fichiers) + self._deja_la(cible, segment) == 1
            if a_demander:
                return (
                    f"« {lectures.libelle_segment(segment)} » est aussi dans « {fichiers[-1]} », rangé avant : ce fichier-ci "
                    "attendra. Une fois l'autre rangé, relire voir_import et demander à la personne si c'est une nouvelle "
                    "version ou une partie de plus."
                )
        return None

    def _deja_la(self, cible, segment):
        """Combien de parties pareilles l'œuvre a déjà dans la bibliothèque, sans celles que la liste remplacera."""
        if not isinstance(cible, str):
            return 0
        return len(set(rapprochement.parties_pareilles(cible, segment)) - self.remplacees)


def _pareils(segment, rangee):
    """La même partie qu'un segment rangé avant : mêmes règles que proposition.parties_pareilles()."""
    memes = all((segment.get(champ) or "") == (rangee.get(champ) or "") for champ in ("type", "instrument", "transposition", "pupitre"))
    return (
        memes
        and rapprochement.meme_cle(segment, rangee.get("cle"))
        and rapprochement.porte_ce_nom(segment, lectures.libelle_segment(rangee))
    )
