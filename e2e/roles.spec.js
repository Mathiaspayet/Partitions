/*
 * Administrateur et simple utilisateur (architecture §4.7, §8.2), dans un vrai navigateur : l'administrateur
 * crée un compte et choisit ce qu'il voit ; ce compte, sur un iPad, choisit son mot de passe, lit, duplique la
 * setlist d'un autre, crée et supprime sa formation, et ne trouve aucun bouton qui lui serait refusé.
 * Le fichier passe après pages-web.spec.js (ordre alphabétique) : il ajoute un compte à la base commune.
 */
"use strict";

const { test, expect, connecter } = require("./outils");

const IPAD = { viewport: { width: 820, height: 1180 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
const PROVISOIRE = "provisoire-2026-ok";
const DEFINITIF = "un-mot-de-passe-solide-2027";

async function capture(page, nom, options = { fullPage: true }) {
  if (process.env.E2E_CAPTURES) await page.screenshot({ path: `${process.env.E2E_CAPTURES}/roles_${nom}.png`, ...options });
}

/** Les onglets de l'en-tête, sans leur pastille « 2 à vérifier ». */
async function navigation(page) {
  return page.$$eval(".navigation", ([menu]) => [...menu.querySelectorAll("a")].map((lien) => lien.textContent.replace(/\d+/g, "").trim()));
}

async function sansDebordement(page) {
  const largeurs = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  expect(largeurs[0], `${page.url()} déborde en largeur`).toBeLessThanOrEqual(largeurs[1]);
}

/** De part et d'autre de chaque seuil de la feuille de style : l'en-tête tient toujours. */
async function toutesLargeurs(page) {
  const fautes = [];
  for (const largeur of [360, 375, 560, 561, 768, 960, 1023, 1024, 1100, 1101, 1180, 1181, 1240, 1241, 1370, 1371, 1440, 1441, 1600, 1280]) {
    await page.setViewportSize({ width: largeur, height: 860 });
    const [contenu, fenetre] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    if (contenu > fenetre) fautes.push(`${largeur} px : ${contenu - fenetre} px de trop`);
  }
  expect(fautes, `${page.url()} déborde en largeur`).toEqual([]);
}

/** Le bouton « Mode jeu » ou « Administration » : dans l'en-tête ; sur un téléphone, dans la page « Plus » de sa barre. */
async function changerDeMode(page, nom, libelle) {
  if (nom === "telephone") {
    await page.locator(".barre-bas").getByRole("link", { name: "Plus" }).click();
    await page.waitForURL("**/plus/");
  }
  const bouton = page.getByRole("button", { name: libelle, exact: true });
  await expect(bouton).toHaveCount(1);
  if (nom === "telephone") await capture(page, `plus_${libelle.replace(" ", "_")}_${nom}`, {});
  await bouton.click();
}

async function connecterDominique(page) {
  await page.goto("/comptes/connexion/");
  await page.fill("input[name=username]", "dominique");
  await page.fill("input[name=password]", DEFINITIF);
  await page.click("button[type=submit]");
  await page.waitForURL((adresse) => adresse.pathname === "/");
}

/** Tout l'élément est à l'écran, sous les messages qui suivent la page. */
async function seVoit(page, element, quoi) {
  await expect(element, quoi).toBeInViewport({ ratio: 1 });
  const bas = await page.locator("#messages").evaluate((zone) => zone.getBoundingClientRect().bottom);
  const haut = await element.evaluate((e) => e.getBoundingClientRect().top);
  expect(haut, `${quoi} : caché par le message`).toBeGreaterThanOrEqual(bas);
}

/** iPad couché avec la barre de Safari, téléphone, puis le même, clavier ouvert. */
const ECRANS_BAS = { ipad: { width: 1080, height: 720 }, telephone: { width: 390, height: 664 }, clavier: { width: 390, height: 320 } };

/**
 * Chaque fenêtre de la page, ouverte l'une après l'autre : ses boutons sont à l'écran sans rien faire défiler, un trait dit
 * qu'il reste quelque chose dessous, et le champ où l'on écrit n'est jamais caché derrière eux.
 */
async function fenetresTiennent(page, qui, adresse) {
  await page.goto(adresse);
  await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((fenetre) => fenetre.close()));
  const fenetres = await page.$$eval("dialog.dialogue", (toutes) => toutes.filter((f) => f.querySelector(".dialogue-actions")).map((f) => f.id));
  for (const [ecran, taille] of Object.entries(ECRANS_BAS)) {
    await page.setViewportSize(taille);
    for (const id of fenetres) {
      const quoi = `${qui}, ${adresse}, #${id}, ${ecran}`;
      await page.evaluate((i) => document.getElementById(i).showModal(), id);
      const fenetre = page.locator(`[id="${id}"]`);
      for (const bouton of await fenetre.locator(".dialogue-actions button:visible").all()) await expect(bouton, quoi).toBeInViewport({ ratio: 1 });
      const mesurer = () =>
        fenetre.evaluate((f) => ({
          reste: f.scrollHeight - f.clientHeight - f.scrollTop > 1,
          trait: f.classList.contains("reste-a-defiler"),
          fond: getComputedStyle(f.querySelector(".dialogue-actions")).backgroundColor,
          ecart: Math.abs(f.getBoundingClientRect().top - (innerHeight - f.getBoundingClientRect().bottom)),
          boutons: f.querySelector(".dialogue-actions").offsetHeight,
        }));
      await expect.poll(async () => { const { reste, trait } = await mesurer(); return trait === reste; }, quoi).toBe(true);
      const { fond, ecart, boutons } = await mesurer();
      expect(fond, quoi).toMatch(/^rgb\(/); // opaque : ce qui défile dessous ne se devine pas
      expect(ecart, `${quoi} : au milieu de l'écran`).toBeLessThan(3);
      expect(boutons, `${quoi} : les boutons laissent la place au reste`).toBeLessThan(taille.height / 4);
      const champs = fenetre.locator(".dialogue-corps").locator("input:visible, select:visible, textarea:visible");
      if (await champs.count()) {
        await champs.last().focus();
        const [bas, barre] = await fenetre.evaluate((f) => [
          document.activeElement.getBoundingClientRect().bottom, f.querySelector(".dialogue-actions").getBoundingClientRect().top,
        ]);
        expect(bas, `${quoi} : le dernier champ est sous les boutons`).toBeLessThanOrEqual(barre);
      }
      await fenetre.evaluate((f) => f.scrollTo(0, f.scrollHeight));
      await expect.poll(async () => (await mesurer()).trait, quoi).toBe(false);
      await fenetre.evaluate((f) => f.close());
    }
  }
  return fenetres;
}

/** L'adresse de la première page de détail d'une liste (« /formations/ » → « /formations/<uuid>/ »). */
async function premiere(page, liste, texte = "") {
  await page.goto(liste);
  return page.locator(`main a[href^="${liste === "/bibliotheque/" ? "/oeuvres/" : liste}"]`).filter({ hasText: texte }).first().getAttribute("href");
}

/** Le lecteur dessine à l'image suivante (requestAnimationFrame) : lire l'écran avant montrerait encore l'élément précédent. */
async function allerA(page, cle) {
  await page.evaluate((element) => window.lecteurPartitions.commande({ type: "aller_a", element }), cle);
  await expect(page.locator("body")).toHaveAttribute("data-element", cle);
}

/** Le lecteur sur cette setlist, un élément après l'autre : ce que chacun dit quand il n'a pas de partition à montrer. */
async function pagesDuLecteur(page, setlist) {
  await page.goto(`/lecteur${new URL(setlist, "http://x").pathname}`);
  await expect(page.locator("body")).toHaveAttribute("data-element", /./); // le premier est dessiné : les commandes sont prises
  const elements = await page.evaluate(() => window.lecteurPartitions.etat.morceaux.map((morceau) => morceau.cle));
  const textes = [];
  for (const element of elements) {
    await allerA(page, element);
    // Pas d'isVisible() pour choisir : il n'attend rien et répond « non » à la moindre erreur. Une page qui dit pourquoi il n'y
    // a pas de partition, ou une partition dessinée : jamais un écran vide.
    const texte = await page.evaluate(() => {
      const special = document.getElementById("special");
      return special.hidden ? null : special.innerText;
    });
    if (texte === null) await expect(page.locator("#pages canvas").first()).toBeVisible();
    else await expect(page.locator("#special-titre")).toHaveText(/\S/);
    textes.push(texte ?? "partition");
  }
  return textes;
}

/** « Gérer la formation » : sur un iPad debout, dans le menu de la formation. */
async function gerer(page) {
  await page.locator(".choix-formation summary").click();
  await page.locator(".choix-formation").getByRole("link", { name: "Gérer la formation" }).click();
}

/** « Choisir mon instrument » : le premier geste demandé. Le bouton se voit, sur une fenêtre coupée en bas comme sur une grande. */
async function ajouterSeVoit(page, qui, formation) {
  for (const [ecran, taille] of Object.entries(ECRANS_BAS)) {
    await page.setViewportSize(taille);
    await page.goto(`${formation}?pupitre=1`);
    const dialogue = page.locator("#dialogue-pupitre");
    await expect(dialogue.getByRole("button", { name: "Ajouter" }), `${qui}, ${ecran}`).toBeInViewport({ ratio: 1 });
    await expect(dialogue.getByRole("button", { name: "Annuler" }), `${qui}, ${ecran}`).toBeInViewport({ ratio: 1 });
    await capture(page, `fenetre_pupitre_${qui}_${ecran}`, {});
  }
}

test.describe.serial("administrateur et utilisateur", () => {
  // Chaque essai part de ce que les précédents ont créé (le compte de Dominique, ses setlists) : recommencer le groupe sur
  // le même serveur échoue toujours au premier, et cache la vraie raison.
  test.describe.configure({ retries: 0 });

  test("un compte refusé : le message, le champ en rouge et sa raison sont à l'écran", async ({ page }) => {
    await connecter(page);
    for (const [nom, viewport] of Object.entries({ ordinateur: { width: 1280, height: 720 }, ipad: IPAD.viewport, telephone: { width: 390, height: 664 } })) {
      await page.setViewportSize(viewport);
      await page.goto("/comptes/"); // l'adresse n'a pas d'ancre : la rangée « Ajouter un utilisateur » se déplie
      await page.locator("#ajouter > summary").click();
      const formulaire = page.locator("#ajouter form").last();
      await formulaire.getByLabel("Identifiant").fill("dominique");
      await formulaire.getByLabel("Mot de passe provisoire").fill("court");
      await formulaire.locator("label.case").filter({ hasText: "Harmonie" }).first().click();
      await page.getByRole("button", { name: "Créer le compte" }).click();
      const message = page.locator("#messages .message.error");
      await expect(message).toContainText("Le compte n'est pas créé");
      await expect(message).toBeInViewport({ ratio: 1 });
      await seVoit(page, formulaire.locator(".champ.en-erreur"), nom);
      await expect(formulaire.locator(".erreurs-champ")).toContainText("trop court");
      await expect(formulaire.getByLabel("Mot de passe provisoire")).toBeFocused();
      await expect(formulaire.getByLabel("Identifiant")).toHaveValue("dominique");
      await capture(page, `comptes_refus_${nom}`, {});
    }
    // Le mot de passe d'un autre, refusé : la réponse le nomme, et sa carte est là pour recommencer.
    const carte = page.locator(".carte-compte").filter({ has: page.getByRole("heading", { name: "Sacha" }) });
    await carte.locator("summary").click();
    await carte.getByRole("button", { name: "Réinitialiser le mot de passe" }).click();
    await carte.getByLabel("Mot de passe provisoire").fill("court");
    await carte.getByRole("button", { name: "Réinitialiser", exact: true }).click();
    await expect(page.locator("#messages .message.error")).toContainText("Le mot de passe de « sacha » n'est pas changé.");
    await expect(page.locator("#messages .message.error")).toBeInViewport({ ratio: 1 });
    await seVoit(page, carte.locator("summary"), "carte de Sacha");
    await capture(page, "comptes_mot_de_passe_refus_telephone", {});
  });

  test("l'administrateur ajoute un utilisateur et choisit ses groupes visibles", async ({ page }) => {
    await connecter(page);
    await page.goto("/comptes/");
    await page.locator("#ajouter > summary").click();
    const formulaire = page.locator("#ajouter form").last();
    await formulaire.getByLabel("Identifiant").fill("dominique");
    await formulaire.getByLabel("Nom affiché").fill("Dominique");
    await formulaire.getByLabel("Mot de passe provisoire").fill(PROVISOIRE);
    await formulaire.locator("label.case").filter({ hasText: "Harmonie" }).first().click();
    await expect(formulaire.getByLabel("Utilisateur", { exact: true })).toBeChecked();
    await expect(formulaire.getByLabel("Camille (vous)")).not.toBeChecked();
    await capture(page, "comptes_ajouter_ordinateur");
    await page.getByRole("button", { name: "Créer le compte" }).click();
    await expect(page.locator("#messages")).toContainText("Le compte « dominique » est créé. Dominique ne partage ses annotations avec personne.");
    await expect(page).toHaveURL(/#compte-\d+$/);
    await seVoit(page, page.locator(".carte-compte summary").filter({ hasText: "Dominique" }), "le nouveau compte");
    await capture(page, "comptes_cree_ordinateur", {});
    const carte = page.locator(".carte-compte").filter({ has: page.getByRole("heading", { name: "Dominique" }) });
    await expect(carte).toContainText("Utilisateur");
    await expect(carte).toContainText("Harmonie");
    await carte.locator("summary").click();
    await capture(page, "comptes_carte_ordinateur");
  });

  test("la réponse d'une carte de la page Comptes se voit sans défiler, sur ordinateur, iPad et téléphone", async ({ page }) => {
    await connecter(page);
    for (const [nom, viewport] of Object.entries({ ordinateur: { width: 1280, height: 720 }, ipad: IPAD.viewport, telephone: { width: 375, height: 667 } })) {
      await page.setViewportSize(viewport);
      await page.goto("/comptes/");
      const carte = page.locator(".carte-compte").filter({ has: page.getByRole("heading", { name: "Dominique" }) });
      const partage = carte.getByLabel("Camille", { exact: true });
      for (const oui of [true, false]) {
        await carte.locator("summary").click();
        await partage.setChecked(oui);
        await carte.getByRole("button", { name: "Enregistrer" }).click();
        await page.waitForURL(/#compte-/);
        await expect(page.locator("#messages")).toContainText(oui ? "partage ses annotations avec Camille" : "ne partage plus");
        await expect(page.locator("#messages .message").first()).toBeInViewport({ ratio: 1 });
        const bas = await page.locator("#messages").evaluate((zone) => zone.getBoundingClientRect().bottom);
        const titre = await carte.locator("summary").evaluate((tete) => tete.getBoundingClientRect().top);
        expect(titre, `${nom} : le message cache la carte`).toBeGreaterThanOrEqual(bas);
      }
      await capture(page, `comptes_message_${nom}`, {});
    }
    // Désactiver, puis réactiver : le message aussi se lit tout de suite.
    const carte = page.locator(".carte-compte").filter({ has: page.getByRole("heading", { name: "Dominique" }) });
    await carte.locator("summary").click();
    await carte.getByRole("button", { name: "Désactiver le compte" }).click();
    await page.locator("#dialogue-confirmation [data-bouton-oui]").click();
    await expect(page.locator("#messages .message").first()).toContainText("est désactivé");
    await expect(page.locator("#messages .message").first()).toBeInViewport({ ratio: 1 });
    await carte.locator("summary").click();
    await carte.getByRole("button", { name: "Réactiver le compte" }).click();
    await expect(page.locator("#messages .message").first()).toContainText("est réactivé");
    await expect(page.locator("#messages .message").first()).toBeInViewport({ ratio: 1 });
  });

  test("première connexion sur un iPad : mot de passe, accueil court, rien de réservé", async ({ browser, erreursJavascript }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await page.goto("/comptes/connexion/");
    await page.fill("input[name=username]", "dominique");
    await page.fill("input[name=password]", PROVISOIRE);
    await page.click("button[type=submit]");
    await page.waitForURL(/mot-de-passe/);
    await page.fill("input[name=new_password1]", DEFINITIF);
    await page.fill("input[name=new_password2]", DEFINITIF);
    await page.click("button[type=submit]");
    await page.waitForURL((adresse) => adresse.pathname === "/");
    expect(await navigation(page)).toEqual(["Accueil", "Formations", "Morceaux", "Setlists", "Ajouter", "Mon compte"]);
    await expect(page.locator(".bascule-mode")).toHaveCount(0);
    await toutesLargeurs(page);
    await capture(page, "accueil_utilisateur_ordinateur");
    await page.setViewportSize(IPAD.viewport);
    await capture(page, "accueil_utilisateur_ipad");
    for (const adresse of ["/", "/formations/", "/bibliotheque/", "/setlists/", "/import/", "/mon-compte/", "/corbeille/", "/historique/", "/tablettes/"]) {
      const reponse = await page.goto(adresse);
      expect(reponse.status(), adresse).toBe(200);
      await sansDebordement(page);
      await capture(page, `utilisateur_ipad${adresse.replace(/[^a-z]+/g, "_")}`);
    }
    const refus = await page.goto("/etat/");
    expect(refus.status()).toBe(403);
    await expect(page.locator("main")).toContainText("réservée à l'administrateur");
    await capture(page, "refus_ipad");
    await contexte.close();
    expect(erreursJavascript).toEqual([]);
  });

  test("les boutons d'une fenêtre restent à l'écran, administrateur et utilisateur", async ({ page, browser }) => {
    test.setTimeout(240_000);
    await connecter(page);
    const [oeuvre, setlist] = [await premiere(page, "/bibliotheque/"), await premiere(page, "/setlists/", "Concert de printemps")];
    const [formation, recue] = [await premiere(page, "/formations/", "Harmonie"), await premiere(page, "/import/", "Vérifier")];
    await ajouterSeVoit(page, "administrateur", formation);
    let vues = [];
    for (const adresse of ["/bibliotheque/", oeuvre, "/setlists/", setlist, "/formations/", formation, "/comptes/", "/tablettes/", "/etat/sauvegardes/", recue, "/aide/styles/"]) {
      vues = vues.concat(await fenetresTiennent(page, "administrateur", adresse));
    }
    for (const id of ["dialogue-oeuvre", "dialogue-fiche", "dialogue-setlist", "dialogue-dupliquer", "dialogue-formation", "dialogue-pupitre", "dialogue-page", "dialogue-confirmation"]) {
      expect(vues).toContain(id);
    }
    for (const debut of ["dialogue-reinitialiser-", "restaurer-"]) expect(vues.some((id) => id.startsWith(debut)), debut).toBe(true);

    const contexte = await browser.newContext({ hasTouch: true, colorScheme: "dark" });
    const sienne = await contexte.newPage();
    await connecterDominique(sienne);
    await ajouterSeVoit(sienne, "utilisateur", formation);
    for (const adresse of ["/bibliotheque/", oeuvre, "/setlists/", setlist, "/formations/", formation, "/tablettes/"]) {
      await fenetresTiennent(sienne, "utilisateur", adresse);
    }
    await contexte.close();
  });

  test("clavier d'un téléphone : la fenêtre se tient au-dessus, le champ et les boutons à l'écran", async ({ page }) => {
    await connecter(page);
    await page.setViewportSize({ width: 390, height: 664 });
    await page.goto("/setlists/");
    await page.locator("[data-ouvrir-dialogue=dialogue-setlist]").first().click();
    const fenetre = page.locator("#dialogue-setlist");
    const notes = fenetre.locator("textarea[name=notes]");
    await notes.focus();
    // Un clavier qui s'ouvre par-dessus la page (Safari, Chrome) : seule la partie visible change de taille.
    await page.evaluate(() => {
      Object.defineProperty(window.visualViewport, "height", { configurable: true, get: () => 330 });
      window.visualViewport.dispatchEvent(new Event("resize"));
    });
    const bas = (element) => element.evaluate((e) => e.getBoundingClientRect().bottom);
    await expect.poll(() => bas(fenetre)).toBeLessThanOrEqual(330);
    expect(await bas(fenetre.locator(".dialogue-actions"))).toBeLessThanOrEqual(330);
    await expect.poll(() => bas(notes)).toBeLessThanOrEqual(await fenetre.locator(".dialogue-actions").evaluate((e) => e.getBoundingClientRect().top));
    expect(await notes.evaluate((e) => e.getBoundingClientRect().top)).toBeGreaterThanOrEqual(0);
    // Clavier refermé : la fenêtre reprend sa place.
    await page.evaluate(() => {
      delete window.visualViewport.height;
      window.visualViewport.dispatchEvent(new Event("resize"));
    });
    await expect.poll(() => bas(fenetre)).toBeGreaterThan(400);
  });

  test("une fiche refusée se rouvre sur le champ en rouge, boutons à l'écran", async ({ page, erreursJavascript }) => {
    await connecter(page);
    await page.setViewportSize(ECRANS_BAS.telephone);
    await page.goto(await premiere(page, "/bibliotheque/"));
    await page.locator("[data-ouvrir-dialogue=dialogue-fiche]").first().click();
    const fenetre = page.locator("#dialogue-fiche");
    await fenetre.locator("form").evaluate((formulaire) => (formulaire.noValidate = true));
    await fenetre.locator("input[name=annee]").fill("12");
    await fenetre.locator("input[name=duree_secondes]").fill("-5");
    await fenetre.getByRole("button", { name: "Enregistrer" }).click();
    await expect(page.locator("#dialogue-fiche[open]")).toBeVisible();
    await expect(fenetre.locator(".erreurs-formulaire")).toContainText("Rien n'est enregistré");
    const champ = fenetre.locator(".champ.en-erreur").first();
    await expect(champ).toBeInViewport({ ratio: 1 });
    await expect(champ.locator("input:visible")).toBeFocused();
    await expect(fenetre.getByRole("button", { name: "Enregistrer" })).toBeInViewport({ ratio: 1 });
    await capture(page, "fiche_refusee_telephone", {});
    // Le formulaire refusé revient avec le statut 400 (voulu) : le navigateur le note dans la console.
    expect(erreursJavascript.splice(0)).toEqual([expect.stringContaining("status of 400")]);
  });

  test("sans pupitre, la page demande l'instrument une seule fois, puis ouvre la bonne partie", async ({ browser }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await connecterDominique(page);
    await expect(page.locator(".mes-formations")).toContainText("Choisir mon instrument");
    // La setlist aussi : c'est l'instrument qui manque, pas les parties.
    await page.goto("/setlists/");
    await page.locator("a.entree").filter({ hasText: "Concert de printemps" }).first().click();
    await expect(page.locator("#elements")).toContainText("Que jouez-vous dans « Harmonie");
    await expect(page.locator("#elements")).not.toContainText("importez-la");
    await capture(page, "sans_pupitre_setlist_ipad");
    await page.goto("/");
    await page.locator(".mes-formations a").filter({ hasText: "Harmonie" }).click();
    await expect(page.locator("main")).not.toContainText("Pas de partie pour vous");
    await sansDebordement(page);
    await capture(page, "sans_pupitre_ipad", {});
    await page.setViewportSize({ width: 375, height: 812 });
    await sansDebordement(page);
    await capture(page, "sans_pupitre_telephone", {});
    await page.setViewportSize(IPAD.viewport);
    await page.getByRole("button", { name: "Choisir mon instrument" }).click();
    const dialogue = page.locator("#dialogue-pupitre");
    await dialogue.locator("select[name=instrument]").selectOption({ label: "Trompette" });
    await capture(page, "sans_pupitre_dialogue_ipad", {});
    await dialogue.getByRole("button", { name: "Ajouter" }).click();
    await expect(page.locator("#messages .message").first()).toContainText("Partitions ouvre maintenant votre partie");
    await expect(page.locator("#messages .message").first()).toBeInViewport({ ratio: 1 });
    await expect(page.locator('li.morceau a.titre[href^="/lecteur/parties/"]').first()).toBeVisible(); // son morceau ouvre sa partie
    await expect(page.getByRole("button", { name: "Choisir mon instrument" })).toHaveCount(0);
    await capture(page, "apres_pupitre_ipad", {});
    await contexte.close();
  });

  test("mode jeu : la fiche d'un morceau s'arrête à ce qu'on joue, le reste est replié", async ({ browser }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await connecterDominique(page);
    await page.goto("/bibliotheque/");
    await expect(page.locator("h1")).toHaveText("Morceaux");
    await page.locator('main a[href^="/oeuvres/"]').filter({ hasText: "Marche de Radetzky" }).first().click();
    const bloc = page.locator("details#gestion");
    await expect(page.getByRole("link", { name: "Ouvrir ma partie" })).toBeVisible();
    await expect(page.locator(".carte-partie").first()).toBeHidden();
    await expect(page.locator("#choix")).toBeHidden();
    await sansDebordement(page);
    await capture(page, "fiche_mode_jeu_ipad");
    await bloc.locator("> summary").click();
    await expect(page.locator("#choix")).toBeVisible();
    await capture(page, "fiche_mode_jeu_ouverte_ipad");
    // Un enregistrement ramène au même endroit : le bloc se rouvre, et le message se voit.
    await page.locator("#choix").getByRole("button", { name: "Enregistrer" }).first().click();
    await page.waitForURL(/#choix$/);
    await expect(page.locator("#titre-choix")).toBeInViewport();
    await expect(page.locator("#messages .message").first()).toBeInViewport({ ratio: 1 });
    await capture(page, "fiche_mode_jeu_apres_ipad", {});
    await contexte.close();
  });

  test("la setlist d'un autre se lit et se duplique, sans se changer", async ({ browser }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await connecterDominique(page);
    await page.goto("/setlists/");
    await page.locator("a.entree").filter({ hasText: "Concert de printemps" }).first().click();
    await expect(page.locator("#elements")).toBeVisible();
    await expect(page.locator(".poignee")).toHaveCount(0);
    await expect(page.locator("main")).toContainText("Setlist de Camille : pour la changer, dupliquez-la.");
    await capture(page, "setlist_d_un_autre_ipad");
    const lecteur = page.locator('a[href^="/lecteur/setlists/"]').first();
    await expect(lecteur).toBeVisible();
    await page.getByRole("button", { name: "Dupliquer" }).first().click();
    const dialogue = page.locator("#dialogue-dupliquer");
    await dialogue.locator("input[name=titre]").fill("Concert de Dominique");
    await dialogue.locator("button[type=submit]").click();
    await expect(page.locator("h1")).toContainText("Concert de Dominique");
    await expect(page.locator(".poignee").first()).toBeVisible();
    await capture(page, "setlist_a_lui_ipad");
    await contexte.close();
  });

  test("il crée sa formation et la supprime ; celle d'un autre n'a pas ces boutons", async ({ browser }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await connecterDominique(page);
    await page.goto("/formations/");
    await capture(page, "formations_ipad");
    await page.getByRole("button", { name: "Nouvelle formation" }).first().click();
    await page.fill("dialog[open] input[name=nom]", "Trio de Dominique");
    await page.getByRole("button", { name: "Créer la formation" }).click();
    await expect(page.locator("h1")).toContainText("Trio de Dominique");
    await gerer(page);
    const supprimer = page.getByRole("button", { name: /corbeille/i });
    await expect(supprimer).toHaveCount(1);
    await capture(page, "formation_a_lui_ipad");
    await supprimer.click();
    await page.locator("#dialogue-confirmation [data-bouton-oui]").click();
    await expect(page.locator(".messages, .message").first()).toContainText("mise à la corbeille");
    await page.goto("/corbeille/");
    await expect(page.locator("main")).toContainText("Trio de Dominique");
    await capture(page, "corbeille_ipad");
    await page.setViewportSize({ width: 375, height: 667 });
    await sansDebordement(page);
    await expect(page.getByRole("button", { name: /^Restaurer/ }).first()).toBeInViewport({ ratio: 1 });
    await capture(page, "corbeille_telephone");
    await page.setViewportSize(IPAD.viewport);

    await page.goto("/formations/");
    await page.locator('main a[href^="/formations/"]').filter({ hasText: "Harmonie" }).first().click();
    await gerer(page);
    await expect(page.locator("#gestion-repertoire")).toBeVisible();
    await expect(page.getByRole("button", { name: /corbeille|^Archiver la formation/i })).toHaveCount(0);
    await expect(page.getByText("Qui voit cette formation ?")).toHaveCount(0);
    await capture(page, "formation_d_un_autre_ipad");
    await contexte.close();
  });

  test("l'administrateur passe en mode jeu et en revient, sur iPad et sur téléphone", async ({ browser }) => {
    for (const [nom, options] of Object.entries({ ipad: IPAD, telephone: { ...IPAD, viewport: { width: 375, height: 812 } }, ordinateur: {} })) {
      const contexte = await browser.newContext(options);
      const page = await contexte.newPage();
      await connecter(page);
      expect(await navigation(page)).toContain("Réglages");
      await capture(page, `administration_${nom}`);
      if (nom === "ordinateur") await toutesLargeurs(page);
      await changerDeMode(page, nom, "Mode jeu");
      await expect.poll(() => navigation(page)).toEqual(["Accueil", "Formations", "Morceaux", "Setlists", "Ajouter", "Mon compte"]);
      await sansDebordement(page);
      if (nom === "ordinateur") await toutesLargeurs(page);
      await capture(page, `mode_jeu_${nom}`);
      await page.goto("/mon-compte/");
      await sansDebordement(page);
      await capture(page, `mon_compte_admin_${nom}`);
      await changerDeMode(page, nom, "Administration");
      await expect.poll(() => navigation(page)).toContain("Réglages");
      await contexte.close();
    }
  });

  test("iPad : le bouton du mode garde un texte et se touche du doigt", async ({ browser }) => {
    const contexte = await browser.newContext({ ...IPAD, viewport: { width: 1180, height: 820 } });
    const page = await contexte.newPage();
    await connecter(page);
    for (const [libelle, court] of [["Mode jeu", "Jeu"], ["Administration", "Admin"]]) {
      const bouton = page.locator(".outils-entete > .bascule-mode button");
      for (const largeur of [820, 834, 1023, 1024, 1080, 1133, 1180, 1194, 1200, 1201, 1366]) {
        await page.setViewportSize({ width: largeur, height: 820 });
        await sansDebordement(page);
        const texte = bouton.getByText(largeur > 1023 ? libelle : court, { exact: true });
        expect((await texte.boundingBox()).width, `${libelle} à ${largeur} px`).toBeGreaterThan(20);
        expect((await bouton.boundingBox()).height).toBeGreaterThanOrEqual(44);
        await expect(page.getByRole("button", { name: libelle, exact: true })).toHaveCount(1); // le nom lu reste entier
      }
      await page.setViewportSize({ width: 1180, height: 820 });
      await capture(page, `ipad_couche_${court}`, {});
      await bouton.click();
      await page.waitForLoadState();
    }
    await contexte.close();
  });

  test("« Qui voit cette formation ? » : retirer un accès avant un concert demande confirmation", async ({ page }) => {
    await connecter(page);
    await page.goto("/formations/");
    await page.locator('main a[href^="/formations/"]').filter({ hasText: "Harmonie" }).first().click();
    await page.locator(".gerer-formation").click();
    await page.getByRole("link", { name: "Qui voit cette formation ?" }).click();
    const dominique = page.locator("label.entree").filter({ hasText: "Dominique" }).locator("input");
    await expect(dominique).toBeChecked();
    await capture(page, "acces_ordinateur");
    await dominique.uncheck();
    await page.getByRole("button", { name: "Enregistrer" }).click();
    await expect(page.locator("main")).toContainText("Dominique");
    await capture(page, "confirmer_ordinateur");
    await page.getByRole("link", { name: "Annuler" }).click();
    await expect(dominique).toBeChecked(); // revenu à la page, rien n'a changé
    await page.setViewportSize({ width: 375, height: 812 });
    for (const adresse of ["/comptes/", page.url()]) {
      await page.goto(adresse);
      await sansDebordement(page);
      await capture(page, `telephone${new URL(page.url()).pathname.replace(/[^a-z]+/g, "_")}`);
    }
  });

  test("annuler un ajout qui ferait perdre un morceau à quelqu'un : la question, puis « Retirer » le retire vraiment", async ({ page, browser }) => {
    // Camille met un morceau du big band dans le concert de l'harmonie ; Dominique, qui le voit ainsi, le reprend.
    const contexte = await browser.newContext(IPAD);
    const iPad = await contexte.newPage();
    const bandeau = page.locator(".bandeau");
    const concert = (qui) => qui.getByRole("dialog", { name: "Ajouter à une setlist" }).getByRole("button", { name: /Concert de printemps/ });
    await connecter(page);
    await page.goto("/formations/");
    await page.locator(".carte-formation", { hasText: "Big band du jeudi" }).first().click();
    const formation = page.url();
    const menu = page.locator("li.morceau", { hasText: "Maple Leaf Rag" }).locator(".points");
    const fiche = await menu.getAttribute("href");
    for (const depuis of [formation, fiche]) {
      await page.goto(depuis);
      if (depuis === formation) await menu.click();
      await page.locator("[data-choisir-setlist]").click();
      await concert(page).click();
      await expect(bandeau).toContainText("Ajouté à « Concert de printemps ».");
      await bandeau.hover(); // il reste tant que la souris est dessus
      if (depuis === formation) {
        await connecterDominique(iPad);
        await iPad.goto(fiche.split("?")[0]);
        await iPad.locator("[data-choisir-setlist]").tap();
        const fenetre = iPad.getByRole("dialog", { name: "Ajouter à une setlist" });
        await expect(fenetre).toBeVisible();
        if (!(await fenetre.getByLabel("Titre").isVisible())) await fenetre.locator("summary", { hasText: "Nouvelle setlist" }).tap();
        await fenetre.getByLabel("Titre").fill("Audition de Dominique");
        await fenetre.getByLabel("Date").fill("2099-02-01");
        await fenetre.getByRole("button", { name: "Créer et ajouter" }).tap();
        await expect(iPad.locator(".bandeau")).toContainText("Ajouté à « Audition de Dominique ».");
      }
      await bandeau.getByRole("button", { name: "Annuler" }).click();
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Retirer ce morceau avant un autre concert ?");
      await expect(page.locator("main")).toContainText("Audition de Dominique");
      await page.getByRole("button", { name: "Retirer de la setlist" }).click();
      await expect(page.getByRole("heading", { level: 1 })).toContainText("Maple Leaf Rag");
      await expect(page.locator(".messages")).toContainText("Retiré de « Concert de printemps ».");
      expect((await iPad.goto(fiche.split("?")[0])).status()).toBe(404);
    }
    await contexte.close();
  });

  test("un groupe retiré quitte le site de l'utilisateur, puis revient tel quel", async ({ page, browser }) => {
    const contexte = await browser.newContext(IPAD);
    const iPad = await contexte.newPage();
    await connecterDominique(iPad);
    await iPad.goto("/formations/");
    await expect(iPad.locator(".carte-formation")).toHaveCount(1); // l'harmonie, sans le big band ni le groupe pop
    const harmonie = await iPad.locator(".carte-formation a, a.carte-formation").first().getAttribute("href");
    await iPad.goto("/bibliotheque/");
    const morceau = await iPad.locator('main a[href^="/oeuvres/"]').filter({ hasText: "Marche de Radetzky" }).first().getAttribute("href");
    await expect(iPad.locator("main")).not.toContainText("Maple Leaf Rag");

    // Camille retire l'harmonie à Dominique, confirme, puis la lui rend : « donner » coche ou décoche sa case.
    await connecter(page);
    const donner = async (oui) => {
      await page.goto(harmonie);
      await page.locator(".gerer-formation").click();
      await page.getByRole("link", { name: "Qui voit cette formation ?" }).click();
      await page.locator("label.entree").filter({ hasText: "Dominique" }).locator("input").setChecked(oui);
      await page.getByRole("button", { name: "Enregistrer" }).click();
      if (!oui) await page.getByRole("button", { name: "Retirer l'accès" }).click();
      await expect(page.locator(".messages, .message").first()).toContainText("Dominique");
    };
    await donner(false);
    for (const adresse of [harmonie, morceau]) expect((await iPad.goto(adresse)).status(), adresse).toBe(404);
    await capture(iPad, "groupe_retire_404_ipad");
    for (const adresse of ["/", "/formations/", "/bibliotheque/"]) {
      await iPad.goto(adresse);
      await expect(iPad.locator("main")).not.toContainText(/Harmonie de démonstration|Marche de Radetzky/);
      await sansDebordement(iPad);
      await capture(iPad, `groupe_retire${adresse.replace(/[^a-z]+/g, "_")}ipad`);
    }
    // Sa copie de la setlist lui reste, sans les titres qu'il ne voit plus.
    await iPad.goto("/setlists/");
    await expect(iPad.locator("main")).not.toContainText("Concert de printemps");
    await iPad.locator("a.entree").filter({ hasText: "Concert de Dominique" }).first().click();
    await expect(iPad.locator("#elements")).toContainText("Pas dans vos groupes");
    await expect(iPad.locator("#elements")).not.toContainText("Marche de Radetzky");
    await capture(iPad, "groupe_retire_setlist_ipad");
    const setlist = iPad.url();
    await iPad.setViewportSize({ width: 375, height: 812 });
    await sansDebordement(iPad);
    await capture(iPad, "groupe_retire_setlist_telephone");
    await iPad.setViewportSize(IPAD.viewport);
    // Tous ses morceaux sont cachés : « Jouer » les passe un par un, et chaque page le dit (jamais une page blanche).
    await expect(iPad.locator("#lire-setlist a")).toBeVisible();
    const caches = await pagesDuLecteur(iPad, setlist);
    expect(caches.filter((texte) => texte.includes("Pas dans vos groupes")).length).toBeGreaterThan(2);
    expect(caches).not.toContain("partition");
    expect(caches.join()).not.toContain("Radetzky");
    await allerA(iPad, await iPad.evaluate(() => window.lecteurPartitions.etat.morceaux[0].cle));
    await capture(iPad, "groupe_retire_lecteur_ipad", {});

    await donner(true);
    await iPad.goto(setlist);
    await expect(iPad.locator("#elements")).toContainText("Marche de Radetzky");
    await expect(iPad.locator("#elements")).not.toContainText("Pas dans vos groupes");
    expect((await iPad.goto(morceau)).status()).toBe(200);

    // Le morceau part à la corbeille : la setlist le dit à sa place, et l'ancienne adresse de la partie explique.
    const partie = await iPad.locator('a[href^="/lecteur/parties/"]').first().getAttribute("href");
    await page.goto(morceau);
    await page.getByRole("button", { name: "Mettre à la corbeille" }).click();
    await page.click("#dialogue-confirmation [data-bouton-oui]");
    await expect(page.locator("main")).toContainText("Concert de printemps"); // à venir : la page le dit d'abord
    await page.getByRole("button", { name: "Mettre à la corbeille", exact: true }).click();
    await expect(page.locator(".messages")).toContainText("est à la corbeille");
    expect((await pagesDuLecteur(iPad, setlist)).join()).toContain("À la corbeille");
    expect((await iPad.goto(partie)).status()).toBe(404);
    await expect(iPad.locator("main")).toContainText("Si elle est à la corbeille, vous pouvez la restaurer");
    await page.goto("/corbeille/");
    await page.locator("button", { hasText: "Restaurer" }).first().click();
    await expect(page.locator(".messages")).toContainText("est de retour");
    await contexte.close();
  });

  test("retirer un morceau dit d'abord qui le perdrait dans une setlist à venir", async ({ page, browser }) => {
    const TITRE = "The Liberty Bell";
    const contexte = await browser.newContext(IPAD);
    const iPad = await contexte.newPage();
    await connecterDominique(iPad);
    await iPad.goto("/setlists/");
    await iPad.locator("a.entree").filter({ hasText: "Concert de Dominique" }).first().click();
    await iPad.getByRole("button", { name: "Dupliquer" }).first().click();
    const dialogue = iPad.locator("#dialogue-dupliquer");
    await dialogue.locator("input[name=titre]").fill("Répétition de Dominique");
    await dialogue.locator("input[name=date]").fill(new Date(Date.now() + 5 * 86400e3).toISOString().slice(0, 10));
    await dialogue.locator("button[type=submit]").click();
    const propose = iPad.locator(`#liste-oeuvres option[value^="${TITRE}"]`).first();
    await iPad.locator("#choix-oeuvre").fill(await propose.getAttribute("value"));
    await iPad.getByRole("button", { name: "Ajouter le morceau" }).click();
    await expect(iPad.locator("#elements")).toContainText(TITRE);

    await connecter(page);
    await page.goto("/formations/");
    await page.locator('main a[href^="/formations/"]').filter({ hasText: "Harmonie" }).first().click();
    const formation = page.url();
    const statut = page.getByLabel(`Statut de ${TITRE}`);
    const retirer = async () => {
      await page.goto(formation);
      await page.locator("#gestion").evaluate((bloc) => bloc.querySelectorAll("details").forEach((d) => (d.open = true)) || (bloc.open = true));
      await statut.selectOption("retirer");
    };
    await retirer();
    await expect(page.locator("h1")).toHaveText("Retirer ce morceau avant un concert ?");
    await expect(page.locator("main")).toContainText("Répétition de Dominique");
    await expect(page.locator("main")).toContainText(`« ${TITRE} » ne sera plus visible pour Dominique.`);
    await expect(page.locator("main")).not.toContainText("Concert de printemps"); // rien n'y change
    await capture(page, "retirer_morceau_ordinateur");
    await page.setViewportSize({ width: 375, height: 812 });
    await sansDebordement(page);
    await capture(page, "retirer_morceau_telephone");
    await page.setViewportSize({ width: 1280, height: 860 });
    await page.getByRole("link", { name: "Annuler" }).click();
    await expect(statut).toHaveCount(1); // toujours au répertoire
    await retirer();
    await page.getByRole("button", { name: "Retirer du répertoire" }).click();
    await expect(page.locator(".messages, .message").first()).toContainText("retirée du répertoire");
    await iPad.reload();
    await expect(iPad.locator("#elements")).not.toContainText(TITRE);
    await contexte.close();
  });

  test("retirer un morceau d'une setlist, ou la jeter : la question seulement s'il en troue une autre à venir", async ({ page, browser }) => {
    // The Liberty Bell n'est plus à aucun répertoire : « Répétition de Dominique », à venir, l'a perdu.
    const TITRE = "The Liberty Bell";
    await connecter(page);
    await page.goto("/setlists/");
    await page.locator("a.entree").filter({ hasText: "Concert de printemps" }).first().click();
    await page.getByRole("button", { name: "Dupliquer" }).first().click();
    const dialogue = page.locator("#dialogue-dupliquer");
    await dialogue.locator("input[name=titre]").fill("Vieux concert");
    await dialogue.locator("input[name=date]").fill(new Date(Date.now() - 40 * 86400e3).toISOString().slice(0, 10));
    await dialogue.locator("button[type=submit]").click();
    await expect(page.locator("h1")).toContainText("Vieux concert");
    const vieux = page.url();
    const lignes = page.locator("#elements li[data-uuid]");
    const nombre = await lignes.count();
    const propose = page.locator(`#liste-oeuvres option[value^="${TITRE}"]`).first();
    await page.locator("#choix-oeuvre").fill(await propose.getAttribute("value"));
    await page.getByRole("button", { name: "Ajouter le morceau" }).click();
    await expect(lignes).toHaveCount(nombre + 1);
    const contexte = await browser.newContext(IPAD);
    const iPad = await contexte.newPage();
    await connecterDominique(iPad);
    await iPad.goto("/setlists/");
    await iPad.locator("a.entree").filter({ hasText: "Répétition de Dominique" }).first().click();
    await expect(iPad.locator("#elements")).toContainText(TITRE); // la setlist de Camille le lui rouvre

    // Un morceau que rien d'autre ne perd : retiré tout de suite, sans quitter la page.
    await page.evaluate(() => (window.memePage = true));
    await lignes.first().getByTitle("Retirer de la setlist").click();
    await expect(lignes).toHaveCount(nombre);
    expect(await page.evaluate(() => window.memePage)).toBe(true);

    for (const [ecran, taille] of [["telephone", { width: 375, height: 812 }], ["ordinateur", { width: 1280, height: 860 }]]) {
      await page.setViewportSize(taille);
      const ligne = lignes.filter({ hasText: TITRE });
      await ligne.scrollIntoViewIfNeeded();
      // Au téléphone, une ligne ne montre qu'un crayon : il ouvre monter, descendre et retirer.
      if (ecran === "telephone") await ligne.getByTitle("Modifier").click();
      await ligne.getByTitle("Retirer de la setlist").click();
      await expect(page.locator("h1")).toHaveText("Retirer ce morceau avant un autre concert ?");
      await expect(page.locator("h1")).toBeInViewport(); // le haut de la question, d'où que l'on vienne
      await expect(page.locator("main")).toHaveCount(1);
      await expect(page.locator("main")).toContainText("Répétition de Dominique");
      await expect(page.locator("main")).toContainText(`« ${TITRE} » ne sera plus visible pour Dominique.`);
      await expect(page.locator("main")).not.toContainText("Concert de printemps");
      await sansDebordement(page);
      await capture(page, `retirer_de_la_setlist_${ecran}`);
      await page.getByRole("link", { name: "Annuler" }).click();
      await expect(lignes).toHaveCount(nombre);
      await expect(ligne).toBeInViewport({ ratio: 0.99 }); // au même endroit
      await capture(page, `retirer_de_la_setlist_annule_${ecran}`, {});
    }

    // Jeter la setlist pose la même question ; puis le morceau est retiré pour de bon.
    await page.getByRole("button", { name: "Mettre à la corbeille", exact: true }).click();
    await page.click("#dialogue-confirmation [data-bouton-oui]");
    await expect(page.locator("h1")).toHaveText("Mettre cette setlist à la corbeille avant un autre concert ?");
    await capture(page, "jeter_la_setlist_ordinateur");
    await page.getByRole("link", { name: "Annuler" }).click();
    await expect(page.locator("h1")).toContainText("Vieux concert");
    await lignes.filter({ hasText: TITRE }).getByTitle("Retirer de la setlist").click();
    await expect(page.locator("h1")).toHaveText("Retirer ce morceau avant un autre concert ?");
    await page.getByRole("button", { name: "Retirer de la setlist" }).click();
    await expect(page.locator(".messages, .message").first()).toContainText("retiré de la setlist");
    expect(new URL(page.url()).pathname).toBe(new URL(vieux).pathname);
    await expect(lignes).toHaveCount(nombre - 1);
    await iPad.reload();
    await expect(iPad.locator("#elements")).not.toContainText(TITRE);

    // Plus rien à perdre : elle part à la corbeille sans question.
    await page.getByRole("button", { name: "Mettre à la corbeille", exact: true }).click();
    await page.click("#dialogue-confirmation [data-bouton-oui]");
    await expect(page.locator(".messages")).toContainText("« Vieux concert » mise à la corbeille");
    await contexte.close();
  });
});
