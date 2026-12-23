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

/** Les rubriques du menu, sans leur pastille « 2 à vérifier » (la page en a deux copies : barre d'ordinateur et menu replié). */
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

/** Le bouton « Mode jeu » ou « Administration » : dans l'en-tête, ou dans le menu sur un téléphone. */
async function changerDeMode(page, nom, libelle) {
  if (nom === "telephone") await page.locator(".menu-mobile > summary").click();
  const bouton = page.getByRole("button", { name: libelle, exact: true });
  await expect(bouton).toHaveCount(1);
  if (nom === "telephone") await capture(page, `menu_${libelle.replace(" ", "_")}_${nom}`, {});
  await bouton.click();
}

async function connecterDominique(page) {
  await page.goto("/comptes/connexion/");
  await page.fill("input[name=username]", "dominique");
  await page.fill("input[name=password]", DEFINITIF);
  await page.click("button[type=submit]");
  await page.waitForURL((adresse) => adresse.pathname === "/");
}

test.describe.serial("administrateur et utilisateur", () => {
  test("l'administrateur ajoute un utilisateur et choisit ses groupes visibles", async ({ page }) => {
    await connecter(page);
    await page.goto("/comptes/");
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
        const titre = await carte.locator(".tete-compte").evaluate((tete) => tete.getBoundingClientRect().top);
        expect(titre, `${nom} : le message cache la carte`).toBeGreaterThanOrEqual(bas);
      }
      await capture(page, `comptes_message_${nom}`, {});
    }
    // Désactiver, puis réactiver : le message aussi se lit tout de suite.
    const carte = page.locator(".carte-compte").filter({ has: page.getByRole("heading", { name: "Dominique" }) });
    await carte.getByRole("button", { name: "Désactiver le compte" }).click();
    await page.locator("#dialogue-confirmation [data-bouton-oui]").click();
    await expect(page.locator("#messages .message").first()).toContainText("est désactivé");
    await expect(page.locator("#messages .message").first()).toBeInViewport({ ratio: 1 });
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

  test("sans pupitre, la page demande l'instrument une seule fois, puis ouvre la bonne partie", async ({ browser }) => {
    const contexte = await browser.newContext(IPAD);
    const page = await contexte.newPage();
    await connecterDominique(page);
    await expect(page.locator(".formations-jeu")).toContainText("Choisir mon instrument");
    // La setlist aussi : c'est l'instrument qui manque, pas les parties.
    await page.goto("/setlists/");
    await page.locator("a.titre").filter({ hasText: "Concert de printemps" }).first().click();
    await expect(page.locator("#elements")).toContainText("Dites ce que vous jouez dans « Harmonie");
    await expect(page.locator("#elements")).not.toContainText("importez-la");
    await capture(page, "sans_pupitre_setlist_ipad");
    await page.goto("/");
    await page.locator(".formations-jeu a").filter({ hasText: "Harmonie" }).click();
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
    await expect(page.locator(".boutons-parties .mienne").first()).toBeVisible();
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
    await expect(page.getByRole("link", { name: "Lire ma partie" })).toBeVisible();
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
    await page.locator("a.titre").filter({ hasText: "Concert de printemps" }).first().click();
    await expect(page.locator("#elements")).toBeVisible();
    await expect(page.locator(".poignee")).toHaveCount(0);
    await expect(page.locator("main")).toContainText("Cette setlist est celle de Camille");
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
    await page.getByRole("link", { name: "Gérer la formation" }).click();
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
    await page.getByRole("link", { name: "Gérer la formation" }).click();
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

  test("iPad couché : le bouton du mode garde un texte et se touche du doigt", async ({ browser }) => {
    const contexte = await browser.newContext({ ...IPAD, viewport: { width: 1180, height: 820 } });
    const page = await contexte.newPage();
    await connecter(page);
    for (const [libelle, court] of [["Mode jeu", "Jeu"], ["Administration", "Admin"]]) {
      const bouton = page.locator(".outils-entete > .bascule-mode button");
      for (const largeur of [1024, 1080, 1133, 1180, 1181, 1194, 1240, 1241, 1366, 1370, 1371]) {
        await page.setViewportSize({ width: largeur, height: 820 });
        await sansDebordement(page);
        const texte = bouton.getByText(largeur > 1370 ? libelle : court, { exact: true });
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
    await page.getByRole("link", { name: "Qui voit cette formation ?" }).click();
    const dominique = page.locator("label.case").filter({ hasText: "Dominique" }).locator("input");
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
      await page.getByRole("link", { name: "Qui voit cette formation ?" }).click();
      await page.locator("label.case").filter({ hasText: "Dominique" }).locator("input").setChecked(oui);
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
    await iPad.locator("a.titre").filter({ hasText: "Concert de Dominique" }).first().click();
    await expect(iPad.locator("#elements")).toContainText("Pas dans vos groupes");
    await expect(iPad.locator("#elements")).not.toContainText("Marche de Radetzky");
    await capture(iPad, "groupe_retire_setlist_ipad");
    const setlist = iPad.url();
    await iPad.setViewportSize({ width: 375, height: 812 });
    await sansDebordement(iPad);
    await capture(iPad, "groupe_retire_setlist_telephone");
    await iPad.setViewportSize(IPAD.viewport);

    await donner(true);
    await iPad.goto(setlist);
    await expect(iPad.locator("#elements")).toContainText("Marche de Radetzky");
    await expect(iPad.locator("#elements")).not.toContainText("Pas dans vos groupes");
    expect((await iPad.goto(morceau)).status()).toBe(200);
    await contexte.close();
  });

  test("retirer un morceau dit d'abord qui le perdrait dans une setlist à venir", async ({ page, browser }) => {
    const TITRE = "The Liberty Bell";
    const contexte = await browser.newContext(IPAD);
    const iPad = await contexte.newPage();
    await connecterDominique(iPad);
    await iPad.goto("/setlists/");
    await iPad.locator("a.titre").filter({ hasText: "Concert de Dominique" }).first().click();
    await iPad.getByRole("button", { name: "Dupliquer" }).first().click();
    const dialogue = iPad.locator("#dialogue-dupliquer");
    await dialogue.locator("input[name=titre]").fill("Répétition de Dominique");
    await dialogue.locator("input[name=date]").fill(new Date(Date.now() + 5 * 86400e3).toISOString().slice(0, 10));
    await dialogue.locator("button[type=submit]").click();
    const propose = iPad.locator(`#liste-oeuvres option[value^="${TITRE}"]`).first();
    await iPad.locator("#choix-oeuvre").fill(await propose.getAttribute("value"));
    await iPad.getByRole("button", { name: "Ajouter l'œuvre" }).click();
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
});
