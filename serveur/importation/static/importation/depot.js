/*
 * Page « Déposer des partitions » (architecture §8.2).
 *
 * - Chaque fichier part dans sa propre requête (POST import/deposer/, champ « fichier »), au plus
 *   3 à la fois, avec une barre de progression ; un envoi raté peut être relancé.
 * - Case « Ces photos forment une seule partition » : POST import/groupe/ donne un uuid, chaque photo
 *   part avec groupe=<uuid>, puis POST import/groupe/<uuid>/terminer lance l'analyse.
 * - Plusieurs photos choisies sans cocher la case : la page demande d'abord si elles forment une
 *   seule partition (une partie photographiée page par page est le cas le plus courant).
 * - Ensuite, l'état de chaque import est suivi (analyse, puis « À vérifier ») toutes les 3 s.
 */
(function () {
  "use strict";

  const formulaire = document.querySelector("[data-depot]");
  if (!formulaire) return;

  const champ = formulaire.querySelector('input[type="file"]');
  const caseGroupe = formulaire.querySelector("#case-groupe");
  const question = formulaire.querySelector("[data-question-groupe]");
  const zoneEnvois = formulaire.querySelector("[data-envois]");
  const listeEnvois = formulaire.querySelector("[data-liste-envois]");
  const resumeEnvois = formulaire.querySelector("[data-resume-envois]");
  const finEnvois = formulaire.querySelector("[data-fin-envois]");
  const tailleMax = parseInt(formulaire.dataset.tailleMax || "0", 10);
  const ENVOIS_SIMULTANES = 3;
  const IMAGES = /\.(jpe?g|png|heic|heif)$/i;
  const ACCEPTES = /\.(pdf|jpe?g|png|heic|heif)$/i;

  const file = []; // envois en attente
  let enCours = 0;
  const suivis = new Map(); // uuid -> ligne (suivi de l'analyse)
  let minuteurSuivi = null;
  let enAttenteDeReponse = null;

  // Le formulaire classique ne part jamais quand le JavaScript fonctionne.
  formulaire.addEventListener("submit", function (evenement) {
    evenement.preventDefault();
  });

  champ.addEventListener("change", function () {
    const choisis = Array.from(champ.files || []);
    champ.value = "";
    const resume = formulaire.querySelector(".fichiers-choisis");
    if (resume) resume.textContent = "";
    if (choisis.length) traiterChoix(choisis);
  });

  function estImage(fichier) {
    return IMAGES.test(fichier.name) || (fichier.type || "").startsWith("image/");
  }

  function traiterChoix(choisis) {
    const photos = choisis.filter(estImage);
    const autres = choisis.filter(function (fichier) {
      return !estImage(fichier);
    });
    if (photos.length >= 2 && !caseGroupe.checked) {
      // On demande avant d'envoyer : c'est le cas le plus courant d'erreur.
      enAttenteDeReponse = { photos: photos, autres: autres };
      question.querySelector("[data-question-texte]").textContent =
        "Ces " + photos.length + " photos forment-elles une seule partition ?";
      question.hidden = false;
      question.querySelector('[data-reponse="groupe"]').focus();
      return;
    }
    lancer(photos, autres, caseGroupe.checked && photos.length >= 2);
  }

  question.addEventListener("click", function (evenement) {
    const bouton = evenement.target.closest("[data-reponse]");
    if (!bouton || !enAttenteDeReponse) return;
    const choix = enAttenteDeReponse;
    enAttenteDeReponse = null;
    question.hidden = true;
    lancer(choix.photos, choix.autres, bouton.dataset.reponse === "groupe");
  });

  function lancer(photos, autres, enGroupe) {
    zoneEnvois.hidden = false;
    finEnvois.hidden = true;
    autres.forEach(function (fichier) {
      ajouterEnvoi(fichier, null);
    });
    if (enGroupe) {
      envoyerGroupe(photos);
    } else {
      photos.forEach(function (fichier) {
        ajouterEnvoi(fichier, null);
      });
    }
    avancer();
  }

  /* --- Lignes de la liste des envois ---------------------------------------------------------- */

  function tailleLisible(octets) {
    if (octets < 1024) return octets + " octets";
    const unites = ["Ko", "Mo", "Go"];
    let valeur = octets / 1024;
    let rang = 0;
    while (valeur >= 1024 && rang < unites.length - 1) {
      valeur /= 1024;
      rang += 1;
    }
    return valeur.toFixed(valeur < 10 ? 1 : 0).replace(".", ",") + " " + unites[rang];
  }

  function creerLigne(titre, sousTitre) {
    const ligne = document.createElement("li");
    ligne.className = "envoi";
    ligne.innerHTML =
      '<div class="principal">' +
      '<span class="titre"></span>' +
      '<span class="meta"></span>' +
      '<progress max="100" value="0"></progress>' +
      "</div>" +
      '<span class="etat-envoi badge"></span>';
    ligne.querySelector(".titre").textContent = titre;
    ligne.querySelector(".meta").textContent = sousTitre;
    listeEnvois.appendChild(ligne);
    return ligne;
  }

  function etat(ligne, texte, genre, lien) {
    const badge = ligne.querySelector(".etat-envoi");
    badge.className = "etat-envoi badge point" + (genre ? " " + genre : "");
    badge.textContent = texte;
    const ancien = ligne.querySelector(".action-envoi");
    if (ancien) ancien.remove();
    if (lien) {
      const a = document.createElement("a");
      a.className = "bouton secondaire action-envoi";
      a.href = lien.url;
      a.textContent = lien.texte;
      ligne.appendChild(a);
    }
    mettreAJourResume();
  }

  function erreur(ligne, texte, relancer) {
    ligne.classList.add("en-erreur");
    ligne.querySelector("progress").hidden = true;
    ligne.querySelector(".meta").textContent = texte;
    etat(ligne, "Pas envoyé", "danger");
    if (relancer) {
      const bouton = document.createElement("button");
      bouton.type = "button";
      bouton.className = "bouton secondaire action-envoi";
      bouton.textContent = "Réessayer";
      bouton.addEventListener("click", function () {
        bouton.remove();
        ligne.classList.remove("en-erreur");
        relancer();
      });
      ligne.appendChild(bouton);
    }
  }

  function mettreAJourResume() {
    const lignes = listeEnvois.querySelectorAll(".envoi");
    const finies = listeEnvois.querySelectorAll(".envoi.recu").length;
    const ratees = listeEnvois.querySelectorAll(".envoi.en-erreur").length;
    resumeEnvois.textContent =
      finies + " sur " + lignes.length + " reçu" + (finies > 1 ? "s" : "") + (ratees ? " · " + ratees + " en erreur" : "");
    finEnvois.hidden = !(lignes.length && finies === lignes.length && enCours === 0 && file.length === 0);
  }

  /* --- Envoi d'un fichier ------------------------------------------------------------------------ */

  function ajouterEnvoi(fichier, groupe, ligneExistante) {
    const ligne = ligneExistante || creerLigne(fichier.name, tailleLisible(fichier.size));
    if (!ACCEPTES.test(fichier.name) && !estImage(fichier)) {
      erreur(
        ligne,
        "Ce n'est ni un PDF ni une photo : enregistrez-le en PDF, puis déposez-le de nouveau.",
        null
      );
      return null;
    }
    if (tailleMax && fichier.size > tailleMax) {
      erreur(
        ligne,
        "Trop gros (plus de " + Math.round(tailleMax / 1048576) + " Mo) : découpez-le en plusieurs fichiers.",
        null
      );
      return null;
    }
    etat(ligne, "En attente", "");
    return new Promise(function (resoudre) {
      file.push({ fichier: fichier, groupe: groupe, ligne: ligne, resoudre: resoudre });
      avancer();
    });
  }

  function avancer() {
    while (enCours < ENVOIS_SIMULTANES && file.length) {
      const envoi = file.shift();
      enCours += 1;
      envoyer(envoi).finally(function () {
        enCours -= 1;
        avancer();
        mettreAJourResume();
      });
    }
    mettreAJourResume();
  }

  function envoyer(envoi) {
    return new Promise(function (fin) {
      const ligne = envoi.ligne;
      const barre = ligne.querySelector("progress");
      barre.hidden = false;
      barre.value = 0;
      etat(ligne, "Envoi…", "accent");
      const donnees = new FormData();
      donnees.append("fichier", envoi.fichier, envoi.fichier.name);
      donnees.append("date", String(envoi.fichier.lastModified || "")); // pour choisir entre deux versions
      if (envoi.groupe) donnees.append("groupe", envoi.groupe);
      const requete = new XMLHttpRequest();
      requete.open("POST", formulaire.action);
      requete.setRequestHeader("X-CSRFToken", window.Partitions.jetonCsrf());
      requete.setRequestHeader("Accept", "application/json");
      requete.upload.addEventListener("progress", function (evenement) {
        if (evenement.lengthComputable) barre.value = Math.round((evenement.loaded / evenement.total) * 100);
      });
      requete.addEventListener("load", function () {
        let reponse = null;
        try {
          reponse = JSON.parse(requete.responseText);
        } catch (e) {
          reponse = null;
        }
        if (requete.status >= 200 && requete.status < 300 && reponse && reponse.import) {
          barre.value = 100;
          barre.hidden = true;
          ligne.classList.add("recu");
          if (envoi.groupe) {
            etat(ligne, "Reçue", "succes");
          } else {
            const imp = reponse.import;
            ligne.querySelector(".meta").textContent = imp.deja_recu
              ? "Déjà reçu : rien n'a été envoyé une seconde fois."
              : tailleLisible(envoi.fichier.size) + " · analyse en attente";
            etat(ligne, "Reçu", "succes");
            suivre(imp.uuid, ligne);
          }
          envoi.resoudre(reponse);
        } else {
          let message;
          if (requete.status === 401) {
            message = "Votre session a expiré : rechargez la page et reconnectez-vous, puis recommencez.";
          } else if (requete.status === 403) {
            message = "La page a expiré : rechargez-la, puis recommencez.";
          } else {
            message =
              (reponse && reponse.message) ||
              "Le serveur a refusé le fichier (erreur " + requete.status + "). Réessayez dans un instant.";
          }
          const relancable = requete.status === 0 || requete.status >= 500 || requete.status === 409 || requete.status === 429;
          erreur(ligne, message, relancable ? function () { relancer(envoi); } : null);
          envoi.resoudre(null);
        }
        fin();
      });
      requete.addEventListener("error", function () {
        erreur(ligne, "Le serveur ne répond pas. Vérifiez la connexion au réseau.", function () {
          relancer(envoi);
        });
        envoi.resoudre(null);
        fin();
      });
      requete.send(donnees);
    });
  }

  function relancer(envoi) {
    const promesse = new Promise(function (resoudre) {
      envoi.resoudre = resoudre;
    });
    file.push(envoi);
    avancer();
    return promesse;
  }

  /* --- Photos réunies en une seule partition --------------------------------------------------- */

  async function envoyerGroupe(photos) {
    photos.sort(function (a, b) {
      return a.name.localeCompare(b.name, "fr", { numeric: true, sensitivity: "base" });
    });
    const resumeLigne = creerLigne(
      "Une partition de " + photos.length + " photos",
      photos[0].name + " … " + photos[photos.length - 1].name
    );
    resumeLigne.classList.add("envoi-groupe");
    etat(resumeLigne, "Préparation…", "accent");
    let groupe;
    try {
      const reponse = await window.Partitions.requete(formulaire.dataset.urlGroupe, { methode: "POST" });
      groupe = reponse.groupe;
    } catch (e) {
      erreur(resumeLigne, e.message, function () {
        resumeLigne.remove();
        envoyerGroupe(photos);
      });
      return;
    }
    const resultats = await Promise.all(
      photos.map(function (photo) {
        return ajouterEnvoi(photo, groupe);
      })
    );
    if (resultats.some(function (resultat) { return !resultat; })) {
      erreur(
        resumeLigne,
        "Des photos n'ont pas été reçues : relancez-les, ou déposez de nouveau toutes les photos.",
        function () {
          terminerGroupe(groupe, resumeLigne);
        }
      );
      return;
    }
    terminerGroupe(groupe, resumeLigne);
  }

  async function terminerGroupe(groupe, ligne) {
    etat(ligne, "Assemblage…", "accent");
    try {
      const adresse = formulaire.dataset.urlTerminer.replace("00000000-0000-0000-0000-000000000000", groupe);
      const reponse = await window.Partitions.requete(adresse, { methode: "POST" });
      ligne.querySelector("progress").hidden = true;
      ligne.classList.add("recu");
      ligne.querySelector(".meta").textContent = "Photos réunies dans un seul PDF · analyse en attente";
      etat(ligne, "Reçue", "succes");
      suivre(reponse.import.uuid, ligne);
    } catch (e) {
      erreur(ligne, e.message, function () {
        terminerGroupe(groupe, ligne);
      });
    }
  }

  /* --- Suivi de l'analyse ----------------------------------------------------------------------- */

  function suivre(uuid, ligne) {
    suivis.set(uuid, ligne);
    if (!minuteurSuivi) minuteurSuivi = window.setInterval(actualiserSuivis, 3000);
  }

  async function actualiserSuivis() {
    if (!suivis.size) {
      window.clearInterval(minuteurSuivi);
      minuteurSuivi = null;
      return;
    }
    const parametres = new URLSearchParams();
    suivis.forEach(function (_ligne, uuid) {
      parametres.append("uuid", uuid);
    });
    let reponse;
    try {
      reponse = await window.Partitions.requete(formulaire.dataset.urlEtats + "?" + parametres.toString());
    } catch (e) {
      return; // nouvel essai au prochain tour
    }
    (reponse.imports || []).forEach(function (imp) {
      const ligne = suivis.get(imp.uuid);
      if (!ligne) return;
      const meta = ligne.querySelector(".meta");
      if (imp.etat === "a_verifier") {
        meta.textContent = (imp.nb_pages || 0) + " page" + (imp.nb_pages > 1 ? "s" : "") + " · prêt à vérifier";
        etat(ligne, "À vérifier", "attention", { url: imp.url, texte: "Vérifier" });
        suivis.delete(imp.uuid);
      } else if (imp.etat === "erreur" || imp.etat === "ecarte") {
        meta.textContent = imp.message || (imp.etat === "erreur" ? "L'analyse n'a pas pu se faire." : "Écarté.");
        etat(ligne, imp.etat_libelle, imp.etat === "erreur" ? "danger" : "");
        suivis.delete(imp.uuid);
      } else if (imp.progression && imp.progression.etape === "analyse" && imp.progression.total) {
        meta.textContent = "Analyse des pages : " + imp.progression.fait + " sur " + imp.progression.total;
        etat(ligne, "Analyse", "accent");
      } else {
        etat(ligne, "Reçu", "succes");
      }
    });
  }
})();
