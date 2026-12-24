/*
 * Pages web (architecture §8.1, §8.3) vues dans un vrai navigateur : recherche instantanée,
 * glisser-déposer d'une setlist, livret et feuille A4 fabriqués par le worker, copie d'une setlist,
 * corbeille, petits écrans (375 px).
 */
"use strict";

const fs = require("node:fs");
const { test, expect, connecter } = require("./outils");

async function ouvrirSetlist(page, titre) {
  await page.goto("/setlists/");
  // Titre exact : « Fête de la musique » ne doit pas ouvrir sa copie « Fête de la musique 2027 ».
  await page.locator("a.entree").filter({ has: page.locator(".titre", { hasText: new RegExp(`^\\s*${titre}\\s*$`) }) }).first().click();
  await expect(page.locator("#elements")).toBeVisible();
}

/** Glisse l'élément n° « de » de la setlist jusque sur l'élément n° « vers » (poignée, comme à la souris). */
async function glisser(page, de, vers) {
  const lignes = page.locator("#elements li[data-uuid]");
  const depart = await lignes.nth(de).locator(".poignee").boundingBox();
  const cible = await lignes.nth(vers).boundingBox();
  const x = depart.x + depart.width / 2;
  await page.mouse.move(x, depart.y + depart.height / 2);
  await page.mouse.down();
  for (let pas = 1; pas <= 12; pas += 1) {
    await page.mouse.move(x, depart.y + ((cible.y + cible.height * 0.8 - depart.y) * pas) / 12, { steps: 2 });
  }
  await page.mouse.up();
}

function titresSetlist(page) {
  return page.$$eval("#elements li[data-uuid] .principal > .titre", (liens) => liens.map((lien) => lien.textContent.trim()));
}

test.describe("pages web", () => {
  test.beforeEach(async ({ page }) => {
    await connecter(page);
  });

  test("la recherche de la bibliothèque filtre sans recharger la page", async ({ page }) => {
    await page.goto("/bibliotheque/");
    const oeuvres = page.locator(".grille-miniatures > li");
    expect(await oeuvres.count()).toBeGreaterThanOrEqual(10);
    await page.evaluate(() => {
      window.pasRecharge = true;
    });
    await page.fill("#recherche-q", "danube");
    await expect(oeuvres).toHaveCount(1);
    expect(await page.evaluate(() => window.pasRecharge), "la page ne doit pas être rechargée").toBe(true);
    await expect(page).toHaveURL(/q=danube/);
    await expect(page.locator(".legende-titre").first()).toContainText("Danube");
    await expect(page.locator("#bilan-recherche")).toHaveText("1 morceau trouvé");
    // Les filtres sont repliés derrière leur bouton ; leur nombre s'y voit, et chacun se retire d'un toucher.
    await expect(page.locator("input[name=mes_parties]")).toBeHidden();
    await page.getByRole("button", { name: "Filtres" }).click();
    const reponse = page.waitForResponse((r) => r.url().includes("mes_parties=1"));
    await page.check("input[name=mes_parties]");
    await reponse;
    await expect(page.getByRole("button", { name: "Filtres 1 en place" })).toBeVisible();
    await page.getByRole("button", { name: "Filtres 1 en place" }).click();
    await page.getByRole("link", { name: "Retirer le filtre Où j'ai une partie" }).click();
    await expect(page).toHaveURL(/\/bibliotheque\/\?q=danube$/);
    await expect(page.locator("#recherche-q")).toHaveValue("danube");
    await expect(page.locator(".filtres-poses")).toHaveCount(0);
  });

  test("bibliothèque : « / » mène à la recherche, une apostrophe de moins ne gêne pas", async ({ page }) => {
    await page.goto("/bibliotheque/");
    await page.keyboard.press("/");
    await expect(page.locator("#recherche-q")).toBeFocused();
    await expect(page.locator("#recherche-q")).toHaveValue("");
    await page.keyboard.type("larlesienne");
    await expect(page.locator(".grille-miniatures > li")).toHaveCount(1);
    await expect(page.locator(".legende-titre").first()).toHaveText("L'Arlésienne, farandole");
  });

  test("bibliothèque : lien avec filtres, « Retour » et « Suivant » du navigateur gardent les filtres et les champs", async ({ page }) => {
    const oeuvres = page.locator(".grille-miniatures > li");
    const champ = page.locator("#recherche-q");
    await page.goto("/bibliotheque/?favoris=1&tri=duree&q=");
    await expect(page.locator("select[name=tri]")).toHaveValue("duree");
    await expect(page.locator("input[name=favoris]")).toBeChecked();
    await page.goto("/bibliotheque/");
    const toutes = await oeuvres.count();
    await champ.fill("danube");
    await expect(oeuvres).toHaveCount(1);
    await champ.fill("greensleeves");
    await expect(page.locator(".legende-titre").first()).toHaveText("Greensleeves");
    await page.getByRole("button", { name: "Filtres" }).click();
    let reponse = page.waitForResponse((r) => r.url().includes("tri=compositeur"));
    await page.selectOption("select[name=tri]", "compositeur");
    await reponse;
    await expect(page.locator("#bilan-recherche")).toHaveText("1 morceau trouvé · par compositeur");

    await page.goBack();
    await expect(page.locator("select[name=tri]")).toHaveValue("titre");
    await expect(champ).toHaveValue("greensleeves");
    await page.goBack();
    await expect(page.locator(".legende-titre").first()).toContainText("Danube");
    await expect(champ).toHaveValue("danube");
    await expect(page.locator("#bilan-recherche")).toHaveText("1 morceau trouvé");
    await page.goForward();
    await expect(page.locator(".legende-titre").first()).toHaveText("Greensleeves");
    await expect(champ).toHaveValue("greensleeves");
    await page.goBack();
    await page.goBack();
    await expect(oeuvres).toHaveCount(toutes);
    await expect(champ).toHaveValue("");

    // Une page que htmx n'a plus en mémoire est redemandée : elle revient entière, pas les résultats seuls.
    await champ.fill("danube");
    await expect(page).toHaveURL(/q=danube/);
    await page.evaluate(() => sessionStorage.removeItem("htmx-history-cache"));
    await page.goBack();
    await expect(oeuvres).toHaveCount(toutes);
    await expect(page.locator(".entete-site")).toHaveCount(1);
    await expect(page.locator("#panneau-filtres")).toHaveCount(1);

    // De même en revenant de la fiche d'un morceau.
    await champ.fill("danube");
    await expect(oeuvres).toHaveCount(1);
    await expect(page).toHaveURL(/q=danube/);
    await page.click(".miniature");
    await expect(page.locator("h1")).toContainText("Danube");
    await page.goBack();
    await expect(page.locator(".entete-site")).toHaveCount(1);
    await expect(champ).toHaveValue("danube");
    await expect(oeuvres).toHaveCount(1);
  });

  test("glisser-déposer : le nouvel ordre de la setlist est enregistré", async ({ page }) => {
    await ouvrirSetlist(page, "Concert de printemps");
    const avant = await titresSetlist(page);
    expect(avant.length).toBeGreaterThanOrEqual(3);
    const lignes = page.locator("#elements li[data-uuid]");
    const depart = await lignes.nth(0).locator(".poignee").boundingBox();
    const cible = await lignes.nth(2).boundingBox();
    const x = depart.x + depart.width / 2;
    await page.mouse.move(x, depart.y + depart.height / 2);
    await page.mouse.down();
    for (let pas = 1; pas <= 12; pas += 1) {
      await page.mouse.move(x, depart.y + ((cible.y + cible.height * 0.8 - depart.y) * pas) / 12, { steps: 2 });
    }
    const enregistrement = page.waitForResponse((r) => r.request().method() === "POST" && r.status() === 200);
    await page.mouse.up();
    await enregistrement;
    await page.reload();
    await expect(page.locator("#elements")).toBeVisible();
    const apres = await titresSetlist(page);
    expect(apres, "l'ordre doit avoir changé").not.toEqual(avant);
    expect(apres.indexOf(avant[0]), `${avant[0]} doit avoir descendu`).toBeGreaterThan(0);
    expect([...apres].sort(), "aucun élément perdu").toEqual([...avant].sort());
  });

  test("glisser-déposer après un ajout fait ailleurs : refusé avec une phrase claire, rien n'est perdu", async ({ page, context, erreursJavascript }) => {
    await ouvrirSetlist(page, "Répétition du jeudi");
    const avant = await titresSetlist(page);
    expect(avant.length).toBeGreaterThanOrEqual(3);
    // Pendant que la page est ouverte, un autre onglet (ou une tablette) ajoute une pause.
    const autre = await context.newPage();
    await autre.goto(page.url());
    await autre.fill("input[placeholder=Entracte]", "Pause café");
    await autre.click("button:has-text('Pause')");
    await expect(autre.locator("#elements li[data-uuid]")).toHaveCount(avant.length + 1);
    await autre.close();
    const refus = page.waitForResponse((r) => r.request().method() === "POST" && r.status() === 400);
    await glisser(page, 0, 2);
    await refus;
    const message = page.locator(".messages .message.error");
    await expect(message).toContainText("Pendant que la page était ouverte, cette setlist a changé ailleurs");
    await expect(message).toContainText("La liste à jour est maintenant affichée : refaites le déplacement");
    // La liste du NAS (avec la pause ajoutée ailleurs) revient à l'écran sans recharger.
    await expect(page.locator("#elements li[data-uuid]")).toHaveCount(avant.length + 1);
    await page.reload();
    const apres = await titresSetlist(page);
    expect(apres.slice(0, avant.length), "l'ordre n'a pas bougé").toEqual(avant);
    expect(apres[apres.length - 1], "la pause ajoutée ailleurs est gardée").toBe("Pause café");
    // Le refus (statut 400, voulu) est noté dans la console par le navigateur et par htmx : rien d'autre.
    const attendues = erreursJavascript.filter((texte) => /status of 400|Response Status Error Code 400/.test(texte));
    expect(attendues.length).toBeGreaterThanOrEqual(1);
    erreursJavascript.splice(0, erreursJavascript.length, ...erreursJavascript.filter((texte) => !attendues.includes(texte)));
  });

  test("glisser-déposer après un déplacement fait ailleurs : refusé, la liste du NAS revient à l'écran", async ({ page, context, erreursJavascript }) => {
    await ouvrirSetlist(page, "Concert de printemps");
    const avant = await titresSetlist(page);
    expect(avant.length).toBeGreaterThanOrEqual(3);
    // Pendant que la page est ouverte, un autre onglet (ou une tablette) déplace un morceau, sans rien
    // ajouter ni retirer : même nombre de lignes, autre ordre.
    const autre = await context.newPage();
    await autre.goto(page.url());
    const enregistre = autre.waitForResponse((r) => r.request().method() === "POST" && r.status() === 200);
    await glisser(autre, 0, 2);
    await enregistre;
    const ordreAilleurs = await titresSetlist(autre);
    expect(ordreAilleurs).not.toEqual(avant);
    await autre.close();
    // La page restée ouverte montre encore l'ancien ordre ; on y déplace une autre ligne.
    const refus = page.waitForResponse((r) => r.request().method() === "POST" && r.status() === 400);
    await glisser(page, 1, 2);
    await refus;
    const message = page.locator(".messages .message.error");
    await expect(message).toContainText("Pendant que la page était ouverte, cette setlist a changé ailleurs");
    // Sans recharger, la liste affichée redevient celle du NAS (le déplacement de l'autre onglet).
    await expect.poll(() => titresSetlist(page)).toEqual(ordreAilleurs);
    await page.reload();
    expect(await titresSetlist(page), "l'ordre fait ailleurs est gardé").toEqual(ordreAilleurs);
    const attendues = erreursJavascript.filter((texte) => /status of 400|Response Status Error Code 400/.test(texte));
    expect(attendues.length).toBeGreaterThanOrEqual(1);
    erreursJavascript.splice(0, erreursJavascript.length, ...erreursJavascript.filter((texte) => !attendues.includes(texte)));
  });

  test("ajouter une pause puis la retirer, sans recharger la page (htmx)", async ({ page }) => {
    await ouvrirSetlist(page, "Fête de la musique");
    const lignes = page.locator("#elements li[data-uuid]");
    const nombre = await lignes.count();
    await page.fill("input[placeholder=Entracte]", "Pause buvette");
    await page.click("button:has-text('Pause')");
    await expect(lignes).toHaveCount(nombre + 1);
    await expect(lignes.last()).toContainText("Pause buvette");
    await lignes.last().locator("button[title='Retirer de la setlist']").click();
    await expect(lignes).toHaveCount(nombre);
  });

  test("livret : le worker fabrique le PDF, qui se télécharge", async ({ page }) => {
    await ouvrirSetlist(page, "Concert de printemps");
    await page.click("a:has-text('Livret de Camille')");
    await page.click("button:has-text('Fabriquer le PDF')");
    await expect(page.locator("#bouton-fabriquer")).toBeDisabled();
    const lien = page.locator("#taches-export a.entree", { hasText: "Camille.pdf" }).first();
    await expect(lien).toBeVisible({ timeout: 30_000 });
    // Le PDF est prêt : le bouton redevient « Fabriquer le PDF » sans recharger la page.
    await expect(page.locator("#bouton-fabriquer")).toBeEnabled();
    await expect(page.locator("#bouton-fabriquer")).toHaveText(/Fabriquer le PDF/);
    const [telechargement] = await Promise.all([page.waitForEvent("download"), lien.click()]);
    expect(telechargement.suggestedFilename()).toMatch(/Concert de printemps - Camille\.pdf$/);
    const debut = fs.readFileSync(await telechargement.path()).subarray(0, 5).toString();
    expect(debut).toBe("%PDF-");
  });

  test("dupliquer une setlist, puis ranger sa feuille A4 sur le NAS", async ({ page }) => {
    await ouvrirSetlist(page, "Fête de la musique");
    const avant = await titresSetlist(page);
    await page.click("[data-ouvrir-dialogue=dialogue-dupliquer]");
    await expect(page.locator("#dialogue-dupliquer[open]")).toBeVisible();
    await expect(page.locator("#copie-titre")).toHaveValue("Fête de la musique (copie)");
    await page.fill("#copie-titre", "Fête de la musique 2027");
    await page.click("#dialogue-dupliquer button[type=submit]");
    await expect(page.locator(".messages")).toContainText("créée à partir de « Fête de la musique »");
    await expect(page.locator("h1")).toHaveText("Fête de la musique 2027");
    expect(await titresSetlist(page), "mêmes éléments, dans le même ordre").toEqual(avant);

    // « Feuille A4 » ouvre la feuille dans un nouvel onglet et en fait ranger une copie par le worker.
    const onglet = page.waitForEvent("popup");
    await page.click("button:has-text('Feuille A4')");
    await (await onglet).close();
    const lien = page.locator("a[href*='/exports/']", { hasText: "Dernière feuille" });
    await expect(async () => {
      await page.reload();
      await expect(lien).toBeVisible({ timeout: 1_000 });
    }).toPass({ timeout: 30_000 });
    await expect(lien).toHaveAttribute("title", /^Exports\/Feuilles\/.*Fête de la musique 2027\.pdf$/);
    const [telechargement] = await Promise.all([page.waitForEvent("download"), lien.click()]);
    expect(telechargement.suggestedFilename()).toMatch(/Fête de la musique 2027\.pdf$/);
    expect(fs.readFileSync(await telechargement.path()).subarray(0, 5).toString()).toBe("%PDF-");
  });

  test("setlist : « Ajouter un morceau » distingue deux œuvres de même titre, et un second clic n'ajoute rien", async ({ page }) => {
    // Un second arrangement d'« Amazing Grace » (même titre, même compositeur).
    await page.goto("/bibliotheque/");
    await page.click("summary:has-text('Gérer')");
    await page.click("button:has-text('Nouveau morceau')");
    await expect(page.locator(".gerer")).not.toHaveAttribute("open"); // le menu s'est replié derrière la fenêtre
    await page.fill("#dialogue-oeuvre input[name=titre]", "Amazing Grace");
    await page.fill("#dialogue-oeuvre input[name=compositeur]", "John Newton");
    await page.click("#dialogue-oeuvre button:has-text(\"Créer le morceau\")");
    await expect(page).toHaveURL(/\/oeuvres\/[0-9a-f-]{36}\/$/);
    const nouvelle = page.url().match(/oeuvres\/([0-9a-f-]{36})/)[1];
    // Cet arrangement-là est celui du big band.
    await page.click("button:has-text('Modifier la fiche')");
    await page.fill("#dialogue-fiche input[name=arrangeur]", "Big band");
    await Promise.all([page.waitForNavigation(), page.click("#dialogue-fiche button[type=submit]")]);

    await ouvrirSetlist(page, "Fête de la musique");
    const options = await page.$$eval("#liste-oeuvres option", (liste) => liste.map((o) => ({ valeur: o.value, uuid: o.dataset.uuid })));
    const homonymes = options.filter((o) => o.valeur.startsWith("Amazing Grace"));
    expect(homonymes).toHaveLength(2);
    expect(new Set(options.map((o) => o.valeur)).size, "chaque proposition se distingue des autres").toBe(options.length);
    const choisie = homonymes.find((o) => o.uuid === nouvelle);
    const lignes = page.locator("#elements li[data-uuid]");
    const nombre = await lignes.count();
    await page.fill("#choix-oeuvre", choisie.valeur);
    await page.click("button:has-text(\"Ajouter le morceau\")");
    await expect(lignes).toHaveCount(nombre + 1);
    await expect(lignes.last().locator("a.titre")).toHaveAttribute("href", `/oeuvres/${nouvelle}/`);
    // Le champ est vide : un second clic ne rajoute pas l'œuvre précédente.
    await expect(page.locator("#choix-oeuvre")).toHaveValue("");
    await expect(page.locator("[data-uuid-oeuvre]")).toHaveValue("");
    await page.click("button:has-text(\"Ajouter le morceau\")");
    await expect(page.locator("#choix-oeuvre:invalid")).toHaveCount(1);
    expect(await page.$eval("#choix-oeuvre", (champ) => champ.validationMessage)).toBe(
      "Tapez le titre d'un morceau, puis choisissez-le dans la liste.",
    );
    await page.waitForTimeout(500);
    await expect(lignes).toHaveCount(nombre + 1);
    // Un texte qui ne désigne aucune proposition n'est pas envoyé non plus.
    await page.fill("#choix-oeuvre", "Amazing");
    await page.click("button:has-text(\"Ajouter le morceau\")");
    expect(await page.$eval("#choix-oeuvre", (champ) => champ.validationMessage)).toBe(
      "Choisissez un morceau parmi ceux proposés sous le champ.",
    );
    await page.waitForTimeout(500);
    await expect(lignes).toHaveCount(nombre + 1);
    // La liste montre l'arrangeur : deux arrangements d'un même morceau se distinguent aussi dans la setlist.
    await expect(lignes.last().locator(".meta")).toContainText("arr. Big band");
  });

  test("setlist : une modification refusée rouvre le dialogue avec l'erreur et la saisie", async ({ page, erreursJavascript }) => {
    await ouvrirSetlist(page, "Concert de printemps");
    await page.click("button:has-text('Modifier')");
    const dialogue = page.locator("#dialogue-fiche");
    await expect(dialogue).toBeVisible();
    await dialogue.locator("textarea[name=notes]").fill("Tenue noire");
    // Cas réel : l'autre compte vient de mettre cette formation à la corbeille.
    await page.evaluate(() => {
      const choix = document.querySelector("#dialogue-fiche select[name=ensemble]");
      choix.add(new Option("Formation partie à la corbeille", "00000000-0000-4000-8000-000000000000"));
      choix.value = "00000000-0000-4000-8000-000000000000";
    });
    await dialogue.locator("button[type=submit]:has-text('Enregistrer')").click();
    await expect(page.locator("#dialogue-fiche[open]")).toBeVisible();
    await expect(dialogue.locator(".erreurs-champ")).toContainText("Cette formation n'est plus proposée");
    await expect(dialogue.locator("textarea[name=notes]")).toHaveValue("Tenue noire");
    // Le formulaire refusé revient avec le statut 400 (voulu) : le navigateur le note dans la console.
    const attendue = erreursJavascript.findIndex((texte) => texte.includes("status of 400"));
    expect(attendue).toBeGreaterThanOrEqual(0);
    erreursJavascript.splice(attendue, 1);
  });

  test("bibliothèque : le filtre « Statut au répertoire » s'active dès qu'on choisit une formation", async ({ page }) => {
    await page.goto("/bibliotheque/");
    await page.getByRole("button", { name: "Filtres" }).click();
    const statut = page.locator("select[name=statut]");
    await expect(statut).toBeDisabled();
    const premierChoix = statut.locator("option").first();
    await expect(premierChoix).toHaveText("Par formation"); // écrit dans le filtre grisé, pas dans une bulle
    const resultats = page.locator(".grille-miniatures > li");
    let reponse = page.waitForResponse((r) => r.url().includes("formation="));
    await page.selectOption("select[name=formation]", { label: "Harmonie de démonstration" });
    await reponse;
    await expect(statut).toBeEnabled();
    await expect(premierChoix).toHaveText("Tous");
    const toutes = await resultats.count();
    reponse = page.waitForResponse((r) => r.url().includes("statut=a_travailler"));
    await statut.selectOption("a_travailler");
    await reponse;
    await expect(resultats).not.toHaveCount(toutes);
    expect(await resultats.count()).toBeGreaterThanOrEqual(1);
    await expect(resultats.first()).toContainText("The Liberty Bell");
    // Plus de formation : le statut est remis à « Tous » et désactivé (il n'est plus envoyé).
    reponse = page.waitForResponse((r) => r.url().includes("/bibliotheque/") && !r.url().includes("statut=a_travailler"));
    await page.selectOption("select[name=formation]", "");
    await reponse;
    await expect(statut).toBeDisabled();
    await expect(premierChoix).toHaveText("Par formation");
    await expect(statut).toHaveValue("");
    await expect(resultats).not.toHaveCount(1);
    // « Précédent » rend le filtre avec sa formation : il se choisit de nouveau.
    await page.goBack();
    await expect(statut).toBeEnabled();
    await expect(premierChoix).toHaveText("Tous");
  });

  test("corbeille : mettre une œuvre à la corbeille (avec confirmation) puis la restaurer", async ({ page }) => {
    await page.goto("/bibliotheque/?q=greensleeves");
    await page.click(".miniature");
    await page.click("#titre-fiche ~ * button:has-text(\"Mettre à la corbeille\")");
    await expect(page.locator("#dialogue-confirmation[open]")).toBeVisible();
    await page.click("#dialogue-confirmation [data-bouton-oui]");
    // Il est dans une setlist à venir : la page dit laquelle avant de le jeter.
    await expect(page.locator("h1")).toHaveText("Mettre ce morceau à la corbeille avant un concert ?");
    await expect(page.locator("main")).toContainText("« Greensleeves » ne sera plus visible pour");
    if (process.env.E2E_CAPTURES) await page.screenshot({ path: `${process.env.E2E_CAPTURES}/pages_jeter_le_morceau.png`, fullPage: true });
    await page.getByRole("button", { name: "Mettre à la corbeille", exact: true }).click();
    await expect(page.locator(".messages")).toContainText("est à la corbeille");
    await page.goto("/corbeille/");
    await expect(page.locator(".liste")).toContainText("Greensleeves");
    await page.locator("button", { hasText: "Restaurer" }).first().click();
    await expect(page.locator(".messages")).toContainText("est de retour");
    await page.goto("/bibliotheque/?q=greensleeves");
    await expect(page.locator(".grille-miniatures > li")).toHaveCount(1);
  });

  test("fiche d'œuvre restée ouverte : ce que l'autre compte a changé entre-temps n'est pas écrasé", async ({ page, browser }) => {
    await page.goto("/bibliotheque/?q=scarborough");
    await page.click(".miniature");
    await expect(page.locator("h1")).toContainText("Scarborough Fair");
    const adresse = page.url();
    // Sacha, sur son ordinateur, change le genre et les notes pendant que la fiche de Camille est ouverte.
    const autre = await browser.newContext({ locale: "fr-FR" });
    const sacha = await autre.newPage();
    await connecter(sacha, "sacha");
    await sacha.goto(adresse);
    await sacha.click("[data-ouvrir-dialogue=dialogue-fiche]");
    await sacha.fill("#dialogue-fiche [name=genre]", "Ballade (Sacha)");
    await sacha.fill("#dialogue-fiche [name=notes]", "Notes écrites par Sacha");
    await Promise.all([sacha.waitForURL(adresse), sacha.click("#dialogue-fiche button[type=submit]")]);
    await expect(sacha.locator(".messages")).toContainText("Fiche enregistrée.");
    await autre.close();
    // Camille, sur la page ouverte avant, ne change que le genre : sa saisie gagne, les notes de Sacha restent.
    await page.click("[data-ouvrir-dialogue=dialogue-fiche]");
    await page.fill("#dialogue-fiche [name=genre]", "Folk (Camille)");
    await page.click("#dialogue-fiche button[type=submit]");
    const message = page.locator(".messages .message");
    await expect(message).toContainText("Fiche enregistrée. Pendant que la page était ouverte, « Genre » avait aussi été changé ailleurs");
    await expect(message).toContainText("l'ancienne valeur est notée dans l'Historique");
    await page.click("[data-ouvrir-dialogue=dialogue-fiche]");
    await expect(page.locator("#dialogue-fiche [name=genre]")).toHaveValue("Folk (Camille)");
    await expect(page.locator("#dialogue-fiche [name=notes]")).toHaveValue("Notes écrites par Sacha");
    await page.goto("/historique/?q=Conflit");
    await expect(page.locator(".liste").first()).toContainText("genre « Ballade (Sacha) »");
  });
});

test.describe("session terminée pendant qu'une page est ouverte", () => {
  test("déconnecté dans un autre onglet : l'action htmx mène à la page de connexion", async ({ page, context }) => {
    await connecter(page);
    await ouvrirSetlist(page, "Fête de la musique");
    const adresse = new URL(page.url()).pathname;
    const autre = await context.newPage();
    await autre.goto("/");
    await autre.click("summary.compte-resume");
    await autre.click("button:has-text('Se déconnecter')");
    await autre.waitForURL(/\/comptes\/connexion\//);
    await autre.close();
    await page.fill("input[placeholder=Entracte]", "Pause boissons");
    await page.click("button:has-text('Pause')");
    await page.waitForURL((url) => url.pathname === "/comptes/connexion/" && url.searchParams.get("next") === adresse);
    await expect(page.locator("#elements")).toHaveCount(0);
  });

  test("l'autre compte s'est reconnecté entre-temps : le message dit de recharger la page", async ({ browser }) => {
    // Un contexte à part : la réponse 403 attendue s'écrit dans la console du navigateur.
    const contexte = await browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "fr-FR" });
    const page = await contexte.newPage();
    await connecter(page);
    await ouvrirSetlist(page, "Fête de la musique");
    const autre = await contexte.newPage();
    await autre.goto("/");
    await autre.click("summary.compte-resume");
    await autre.click("button:has-text('Se déconnecter')");
    await autre.waitForURL(/\/comptes\/connexion\//);
    await connecter(autre, "sacha");
    await autre.close();
    await page.fill("input[placeholder=Entracte]", "Pause boissons");
    await page.click("button:has-text('Pause')");
    await expect(page.locator(".messages .message.error")).toContainText("La page a expiré : rechargez-la, puis recommencez.");
    await contexte.close();
  });
});

/** Largeur de la page et éléments qui la dépassent (pour un message d'échec utile). */
async function debordement(page, largeur) {
  return page.evaluate((limite) => {
    const trop = [];
    for (const element of document.querySelectorAll("body *")) {
      const boite = element.getBoundingClientRect();
      if (boite.right > limite + 0.5 && boite.width > 0) trop.push(`${element.tagName}.${element.className} → ${Math.round(boite.right)}`);
    }
    return { largeur: document.documentElement.scrollWidth, trop: trop.slice(0, 5) };
  }, largeur);
}

async function adressesAVisiter(page) {
  const adresses = ["/", "/bibliotheque/", "/formations/", "/setlists/", "/il-me-manque/", "/reglages/", "/corbeille/", "/historique/", "/aide/", "/etat/", "/etat/sauvegardes/", "/tablettes/", "/tablettes/ajouter/", "/tablettes/installer/", "/import/", "/plus/", "/aide/styles/"];
  // Toutes les pages d'aide, lues sur /aide/ : une adresse d'exemple trop longue (« http://… ») ne
  // doit faire déborder aucune d'elles sur un téléphone.
  await page.goto("/aide/");
  adresses.push(...(await page.locator("a.carte-aide").evaluateAll((liens) => liens.map((lien) => lien.getAttribute("href")))));
  await page.goto("/bibliotheque/");
  adresses.push(await page.getAttribute(".miniature", "href"));
  await page.goto("/setlists/");
  adresses.push(await page.locator('main a[href^="/setlists/"]').evaluateAll((liens) => liens.map((lien) => lien.getAttribute("href")).find((adresse) => /^\/setlists\/[0-9a-f-]{36}\/$/.test(adresse))));
  await page.goto("/formations/");
  adresses.push(await page.getAttribute(".carte-formation", "href"));
  return adresses;
}

for (const [largeur, hauteur] of [[1024, 768], [1080, 810]]) {
  test.describe(`iPad en paysage (${largeur} px)`, () => {
    test.use({ viewport: { width: largeur, height: hauteur } });

    test(`à ${largeur} px, aucune page ne déborde et le menu du compte reste dans l'écran`, async ({ page }) => {
      await connecter(page);
      for (const adresse of await adressesAVisiter(page)) {
        const reponse = await page.goto(adresse);
        expect(reponse.status(), adresse).toBe(200);
        const mesure = await debordement(page, largeur);
        expect(mesure.largeur, `${adresse} déborde : ${mesure.trop.join(", ")}`).toBeLessThanOrEqual(largeur);
      }
      await page.goto("/setlists/");
      await page.click("summary.compte-resume");
      await expect(page.locator(".menu-compte .deroulant-panneau")).toBeVisible();
      expect(await page.evaluate(() => window.scrollX)).toBe(0);
      const panneau = await page.locator(".menu-compte .deroulant-panneau").boundingBox();
      expect(panneau.x + panneau.width).toBeLessThanOrEqual(largeur);
      if (process.env.E2E_CAPTURES) await page.screenshot({ path: `${process.env.E2E_CAPTURES}/${largeur}_menu_compte.png` });
    });
  });
}

test.describe("apparence : claire, sombre ou comme l'appareil", () => {
  const TABLE = { jour: "rgb(238, 239, 241)", nuit: "rgb(17, 18, 20)" };
  const table = (page) => expect.poll(() => page.evaluate(() => getComputedStyle(document.body).backgroundColor));
  const choisir = async (page, libelle) => {
    await page.goto("/mon-compte/");
    const rangee = page.locator("#apparence");
    await rangee.locator("summary").click();
    await rangee.getByRole("button", { name: libelle, exact: true }).click();
    // De retour sur la page, la rangée est ouverte et dit le nouveau choix.
    await expect(rangee.locator(".valeur")).toHaveText(libelle);
    await expect(rangee.getByRole("button", { name: libelle, exact: true })).toHaveAttribute("aria-pressed", "true");
    await expect(rangee.getByRole("button", { name: libelle, exact: true })).toBeVisible();
  };

  test("le choix passe avant l'appareil, reste au rechargement, vaut dans le lecteur, jamais sur le papier", async ({ page }) => {
    await connecter(page);
    await page.emulateMedia({ colorScheme: "light" });
    await choisir(page, "Sombre");
    await page.goto("/");
    await table(page).toBe(TABLE.nuit);
    await page.reload();
    await table(page).toBe(TABLE.nuit);
    await page.emulateMedia({ media: "print" });
    await table(page).toBe("rgb(255, 255, 255)");
    await page.emulateMedia({ media: "screen" });

    // Le lecteur : ses barres sont de nuit, la page de la partition reste blanche.
    const fiche = await page.goto("/bibliotheque/").then(() => page.locator("main a[href^='/oeuvres/']").first().getAttribute("href"));
    await page.goto(fiche);
    await page.goto(await page.locator("main a[href^='/lecteur/parties/']").first().getAttribute("href"));
    await expect(page.locator("canvas.page-rendue").first()).toBeVisible();
    const couleurs = () => page.evaluate(() => {
      const style = getComputedStyle(document.body);
      return [style.getPropertyValue("--surface"), style.getPropertyValue("--fond-lecture")].map((v) => v.trim().toLowerCase());
    });
    expect(await couleurs()).toEqual(["#1c1e21", "rgb(255, 255, 255)"]);

    // « Retour » vers une page gardée en mémoire dans les couleurs d'avant (Safari) : elle se recharge.
    await page.goto("/formations/");
    await page.evaluate(() => {
      window.ancienne = true;
      sessionStorage.setItem("apparence", "light");
      window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
    });
    await expect.poll(() => page.evaluate(() => window.ancienne).catch(() => true)).toBeUndefined();
    await table(page).toBe(TABLE.nuit);

    // L'inverse : un appareil en sombre, le site en clair ; puis de nouveau comme l'appareil.
    await page.emulateMedia({ colorScheme: "dark" });
    await choisir(page, "Claire");
    await table(page).toBe(TABLE.jour);
    await choisir(page, "Comme l'appareil");
    await table(page).toBe(TABLE.nuit);
    await page.emulateMedia({ colorScheme: "light" });
    await table(page).toBe(TABLE.jour);
  });
});

test.describe("petits écrans", () => {
  test.use({ viewport: { width: 375, height: 800 } });

  test("à 375 px, aucune page ne déborde en largeur", async ({ page }) => {
    await connecter(page);
    // Au moins une sauvegarde, pour que sa page montre sa liste (le worker n'en fait une au
    // démarrage qu'après 8 h 45).
    await page.goto("/etat/sauvegardes/");
    if (!(await page.locator("[data-ouvrir-dialogue^=restaurer]").count())) {
      await page.click("button:has-text('Sauvegarder maintenant')");
      await expect
        .poll(async () => (await page.goto("/etat/sauvegardes/")) && page.locator("[data-ouvrir-dialogue^=restaurer]").count(), { timeout: 60_000 })
        .toBeGreaterThan(0);
    }
    for (const adresse of await adressesAVisiter(page)) {
      const reponse = await page.goto(adresse);
      expect(reponse.status(), adresse).toBe(200);
      // Les parties repliées aussi (« Modifier cette partie » et son bouton « Mettre cette partie à la
      // corbeille », le détail d'une tablette ou d'un compte) : on les ouvre comme sur le téléphone.
      await page.evaluate(() => document.querySelectorAll("details.aide-repliable, details.depliable").forEach((d) => (d.open = true)));
      const mesure = await debordement(page, 375);
      expect(mesure.largeur, `${adresse} déborde : ${mesure.trop.join(", ")}`).toBeLessThanOrEqual(375);
      if (process.env.E2E_CAPTURES) {
        await page.screenshot({ path: `${process.env.E2E_CAPTURES}/375${adresse.replace(/[^a-z0-9]+/gi, "_")}.png`, fullPage: true });
      }
    }
  });

  test("téléphone : le texte des champs de recherche et les titres de la prochaine setlist se lisent en entier", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 740 });
    await connecter(page);
    await page.goto("/formations/");
    const formation = await page.locator('main a[href^="/formations/"]').first().getAttribute("href");
    for (const adresse of ["/bibliotheque/", formation]) {
      await page.goto(adresse);
      const champ = page.locator("input[type=search]").first();
      await expect(champ).toBeVisible();
      await page.evaluate(() => document.fonts.ready.then(() => true));
      const manque = await champ.evaluate((e) => {
        const style = getComputedStyle(e);
        const mesure = document.createElement("canvas").getContext("2d");
        mesure.font = style.font;
        const place = e.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        return mesure.measureText(e.placeholder).width - place;
      });
      expect(manque, `texte coupé dans le champ de ${adresse}`).toBeLessThanOrEqual(0);
    }
    await page.goto("/");
    const titres = page.locator(".bande-pages .legende-titre");
    await expect(titres.first()).toBeVisible();
    // Les titres d'essai tiennent sur deux lignes : aucun ne doit finir par « … ».
    const coupes = await titres.evaluateAll((l) => l.filter((e) => e.scrollHeight > e.clientHeight + 1).map((e) => e.textContent.trim()));
    expect(coupes).toEqual([]);
  });

  test("en-tête du site : une ligne basse ; iPad debout en mode jeu, toutes les rubriques sans détour", async ({ page, context, baseURL }) => {
    await connecter(page);
    const hauteur = () => page.locator(".entete-site").evaluate((entete) => entete.offsetHeight);
    const debut = () => page.locator(".bande-page").evaluate((bande) => bande.getBoundingClientRect().top);
    for (const [largeur, attendue] of [[1440, 64], [820, 64], [390, 0]]) { // sur un téléphone, la page commence en haut
      await page.setViewportSize({ width: largeur, height: 800 });
      await page.goto("/bibliotheque/");
      expect(await hauteur(), `à ${largeur} px`).toBeLessThanOrEqual(attendue);
      expect(await debut(), `à ${largeur} px : la bande touche l'en-tête`).toBeLessThanOrEqual(attendue);
    }
    // Il reste à l'écran, opaque, sauf si la page a sa propre bande collée : jamais deux.
    await page.setViewportSize({ width: 1440, height: 700 });
    for (const [adresse, reste] of [["/aide/styles/", true], ["/bibliotheque/", false]]) {
      await page.goto(adresse);
      await page.evaluate(() => window.scrollTo(0, 600));
      const entete = page.locator(".entete-site");
      if (reste) await expect(entete).toBeInViewport({ ratio: 1 });
      else await expect(entete).not.toBeInViewport();
      expect(await entete.evaluate((e) => getComputedStyle(e).backgroundColor)).not.toBe("rgba(0, 0, 0, 0)");
    }
    await context.addCookies([{ name: "mode", value: "jeu", url: baseURL }]);
    await page.setViewportSize({ width: 820, height: 1100 });
    await page.goto("/bibliotheque/");
    const liens = page.locator(".navigation-principale .navigation a:visible");
    await expect(liens).toHaveText([/Formations/, /Morceaux/, /Setlists/, /Ajouter/]);
    await expect(page.locator(".barre-bas")).toBeHidden();
    const [navigation, outils] = [await page.locator(".navigation-principale").boundingBox(), await page.locator(".outils-entete").boundingBox()];
    expect(outils.x - (navigation.x + navigation.width), "marge entre les rubriques et les boutons").toBeGreaterThanOrEqual(40);
    // Accueil et Mon compte restent à un toucher : la marque et le menu du compte.
    await expect(page.locator(".entete-site .marque")).toHaveAttribute("href", "/");
    await page.locator(".compte-resume").click();
    await expect(page.getByRole("link", { name: "Mon compte" }).filter({ visible: true })).toHaveCount(1);
  });

  test("téléphone : la barre du bas mène partout et ne couvre rien", async ({ page, context, baseURL }) => {
    await connecter(page);
    const barre = page.locator(".barre-bas");
    const haut = async () => (await barre.boundingBox()).y;
    for (const mode of ["administration", "jeu"]) {
      await context.addCookies([{ name: "mode", value: mode, url: baseURL }]);
      for (const [nom, adresse] of [["Accueil", "/"], ["Formations", "/formations/"], ["Setlists", "/setlists/"], ["Morceaux", "/bibliotheque/"], ["Plus", "/plus/"]]) {
        await barre.getByRole("link", { name: nom }).click();
        await page.waitForURL((url) => url.pathname === adresse);
        await expect(barre.locator("[aria-current=page]")).toContainText(nom);
        await expect(page.locator(".entete-site")).toBeHidden();
        const cibles = await barre.locator("a").evaluateAll((liens) => liens.map((lien) => [lien.offsetWidth, lien.offsetHeight]));
        for (const cible of cibles) expect(Math.min(...cible)).toBeGreaterThanOrEqual(44);
        // Tout en bas, ce que la page a de dernier s'arrête au-dessus d'elle.
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
        const dernier = await page.evaluate(() => Math.max(...[...document.querySelectorAll("main, .pied-site")].map((e) => e.getBoundingClientRect().bottom)));
        expect(dernier, adresse).toBeLessThanOrEqual(await haut());
      }
    }
    // Petit écran : les cinq mots tiennent. Téléphone couché : elle est plus basse. Ordinateur, impression : pas de barre.
    for (const taille of [{ width: 320, height: 568 }, { width: 667, height: 375 }]) {
      await page.setViewportSize(taille);
      const boites = await barre.locator("a").evaluateAll((liens) => liens.map((lien) => [lien.scrollWidth - lien.clientWidth, lien.offsetHeight]));
      for (const [trop, hauteur] of boites) {
        expect(trop, `${taille.width} px`).toBeLessThanOrEqual(0);
        expect(hauteur, `${taille.width} px`).toBeGreaterThanOrEqual(44);
      }
    }
    await page.setViewportSize({ width: 375, height: 800 });
    await page.emulateMedia({ media: "print" });
    await expect(barre).toBeHidden();
    await page.emulateMedia({ media: "screen" });
    await page.setViewportSize({ width: 700, height: 800 });
    await expect(barre).toBeHidden();
    await expect(page.locator(".entete-site")).toBeVisible();
  });

  test("téléphone : pas de barre sur la connexion, ni par-dessus la validation d'un import", async ({ page }) => {
    await page.goto("/comptes/connexion/");
    await expect(page.locator(".barre-bas")).toHaveCount(0);
    await connecter(page);
    await page.goto("/import/");
    await page.goto(await page.locator('main a[href^="/import/"]', { hasText: "Vérifier" }).first().getAttribute("href"));
    await expect(page.locator(".barre-validation")).toBeInViewport({ ratio: 1 });
    await expect(page.locator(".barre-bas")).toBeHidden();
    await page.locator(".fil").getByRole("link", { name: "Import" }).click(); // le chemin du retour
    await page.waitForURL("**/import/");
    await expect(page.locator(".barre-bas")).toBeVisible();
  });

  test("bibliothèque sur téléphone : les premiers morceaux se voient sans défiler, tout se touche du doigt", async ({ page }) => {
    await connecter(page);
    for (const [largeur, hauteur] of [[320, 568], [360, 640], [375, 667], [390, 844]]) {
      await page.setViewportSize({ width: largeur, height: hauteur });
      await page.goto("/bibliotheque/?mes_parties=1&favoris=&tri=recent");
      const mesure = await debordement(page, largeur);
      expect(mesure.largeur, `à ${largeur} px : ${mesure.trop.join(", ")}`).toBeLessThanOrEqual(largeur);
      const entiers = await page.$$eval(".miniature", (liens) => {
        const bas = document.querySelector(".barre-bas").getBoundingClientRect().top; // la barre flotte par-dessus la page
        return liens.filter((lien) => lien.getBoundingClientRect().bottom <= bas).length;
      });
      expect(entiers, `morceaux entiers à l'écran, ${largeur} x ${hauteur}`).toBeGreaterThanOrEqual(6);
      const petits = await page.$$eval(".bande-page summary, .bande-page button:not(.deroulant button), .bande-page input, .filtres-poses a", (cibles) =>
        cibles.map((cible) => [cible.textContent.trim(), cible.offsetHeight, cible.offsetWidth]).filter(([, h, l]) => h < 44 || l < 44));
      expect(petits, `cibles trop petites à ${largeur} px`).toEqual([]);
    }
    // En descendant, le titre s'en va et la recherche reste ; « Filtres » ramène le panneau à l'écran.
    await page.evaluate(() => window.scrollTo(0, 900));
    await expect(page.locator("#recherche-q")).toBeInViewport({ ratio: 1 });
    await expect(page.locator("h1")).not.toBeInViewport();
    await page.getByRole("button", { name: /^Filtres/ }).click();
    await expect(page.locator("select[name=formation]")).toBeInViewport({ ratio: 1 });
    const [bas, haut] = await page.evaluate(() => [
      document.querySelector(".bande-page").getBoundingClientRect().bottom, document.querySelector("label.filtre").getBoundingClientRect().top,
    ]);
    expect(haut, "le premier filtre n'est pas sous la bande").toBeGreaterThanOrEqual(bas);
    if (process.env.E2E_CAPTURES) await page.screenshot({ path: `${process.env.E2E_CAPTURES}/390_bibliotheque_filtres.png` });
  });

  test("ajouter un téléphone hors de la maison : un QR code, deux cadres, et la page dit quand il est relié", async ({ page, request }) => {
    await connecter(page);
    await page.goto("/tablettes/ajouter/");
    await page.click("button:has-text('Afficher un code')");
    await expect(page.locator(".qr-dessin")).toHaveCount(1);
    const mesure = await debordement(page, 375);
    expect(mesure.largeur, `La page déborde : ${mesure.trop.join(", ")}`).toBeLessThanOrEqual(375);
    // Chaque adresse avec le code qui va avec ; les deux moitiés du code long restent entières.
    const ailleurs = page.locator("#saisie-ailleurs");
    await expect(ailleurs).toContainText("https://partitions.un-domaine-assez-long.exemple.fr");
    await expect(page.locator("#saisie-maison")).toContainText("http://192.168.100.200:8050");
    const codeLong = (await ailleurs.locator(".code-long").innerText()).replace(/\s/g, "");
    expect(codeLong).toMatch(/^[0-9A-Z]{4}(-[0-9A-Z]{4}){3}$/);
    if (process.env.E2E_CAPTURES) await page.screenshot({ path: `${process.env.E2E_CAPTURES}/375_ajouter_code.png`, fullPage: true });

    // Le téléphone, en 4G : d'abord sans https (refusé, le code sert toujours), puis par le proxy du NAS.
    const envoyer = (headers) => request.post("/api/v1/appairage", { data: { code: codeLong, nom: "Téléphone d'essai" }, headers });
    const refus = await envoyer({});
    expect(refus.status()).toBe(403);
    expect((await refus.json()).erreur).toBe("appairage_sans_https");
    const accord = await envoyer({ "X-Forwarded-Proto": "https", "X-Real-IP": "203.0.113.7" });
    expect(accord.status()).toBe(201);
    await expect(page.locator("#etat-appairage")).toContainText("« Téléphone d'essai » est relié au NAS");
  });
});
