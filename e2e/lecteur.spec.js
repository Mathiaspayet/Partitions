// Lecteur web sur ordinateur (cahier des charges W5, architecture §8.4) : affichage pdf.js, modes,
// thèmes, clavier et pédale, liens, setlist enchaînée, annotations et leur envoi, hors ligne.
const fs = require("node:fs");
const path = require("node:path");
const { test, expect } = require("@playwright/test");
const {
  RACINE,
  annotationsServeur,
  attendreRendu,
  boiteAnnotation,
  capture,
  centreAnnotation,
  choisirDansMenu,
  connecter,
  donnees,
  etat,
  ouvrirPartie,
  ouvrirSetlist,
  opaciteDeCouleur,
  pixelsDeCouleur,
  rechargerPartie,
  rendu,
  touche,
} = require("./lecteur-outils");

test.describe("accès", () => {
  test("sans session : la page redirige vers la connexion, l'API répond 401 en JSON", async ({ page }) => {
    await page.goto(`/lecteur/parties/${donnees.partie_essai}/`);
    await expect(page).toHaveURL(/\/comptes\/connexion\/\?next=/);
    const api = await page.request.get(`/lecteur/api/annotations?partie=${donnees.partie_essai}`);
    expect(api.status()).toBe(401);
    expect((await api.json()).erreur).toBe("session_expiree");
    const pdf = await page.request.get("/fichiers/" + "a".repeat(64) + ".pdf");
    expect(pdf.status()).toBe(401);
  });
});

test.describe("lecture d'une partie", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.clear());
    await connecter(page);
  });

  test("pdf.js affiche la partie rognée, avec les annotations de l'autre compte", async ({ page }, testInfo) => {
    const erreurs = [];
    page.on("pageerror", (erreur) => erreurs.push(erreur.message));
    await ouvrirPartie(page);
    const e = await etat(page);
    expect(e.position).toBe("0");
    expect(e.pages).toBe("0");
    // La page est rendue (encre noire) et le trait bleu de Sacha est dessiné par-dessus, pâle (§5.5 :
    // opacité × 0,45 pour l'autre compte, comme sur la tablette ; constat WL-04).
    const encre = await page.evaluate(() => {
      const canevas = document.querySelector(".page-rendue");
      const d = canevas.getContext("2d").getImageData(0, 0, canevas.width, canevas.height).data;
      let n = 0;
      for (let i = 0; i < d.length; i += 4) if (d[i] < 60 && d[i + 1] < 60 && d[i + 2] < 60) n += 1;
      return { n, largeur: canevas.width, hauteur: canevas.height };
    });
    expect(encre.n).toBeGreaterThan(5000);
    const autre = donnees.annotations_autre;
    const traitSacha = await opaciteDeCouleur(page, "#calque-annotations", [0x15, 0x65, 0xc0], 40, await boiteAnnotation(page, autre.trait));
    expect(traitSacha.pixels).toBeGreaterThan(200);
    expect(traitSacha.alphaMax).toBeLessThanOrEqual(120);
    expect(traitSacha.alphaMax).toBeGreaterThan(90);
    const texteSacha = await opaciteDeCouleur(page, "#calque-annotations", [0xc6, 0x28, 0x28], 60, await boiteAnnotation(page, autre.texte)); // « rit. »
    expect(texteSacha.pixels).toBeGreaterThan(20);
    expect(texteSacha.alphaMax).toBeLessThanOrEqual(120);
    // Règle 4 (§5.3) : la boîte rognée est centrée horizontalement et alignée en haut.
    const cadre = await page.locator(".cadre-page").first().boundingBox();
    expect(cadre.y).toBeLessThan(1);
    expect(Math.abs(cadre.x + cadre.width / 2 - 640)).toBeLessThan(2);
    await capture(page, testInfo, "partie-une-page");
    expect(erreurs).toEqual([]);
  });

  test("clavier et pédale : flèches, Page suivante/précédente, espace", async ({ page }) => {
    await ouvrirPartie(page);
    await touche(page, "ArrowRight");
    expect((await etat(page)).position).toBe("1");
    await touche(page, "PageDown");
    expect((await etat(page)).position).toBe("2");
    // Au bout : on reste sur la dernière page, avec une annonce discrète.
    await page.keyboard.press("PageDown");
    await expect(page.locator("#annonce")).toHaveText("Dernière page");
    expect((await etat(page)).position).toBe("2");
    await touche(page, "PageUp");
    expect((await etat(page)).position).toBe("1");
    await touche(page, " ");
    expect((await etat(page)).position).toBe("2");
    await touche(page, "Shift+ ");
    expect((await etat(page)).position).toBe("1");
    await touche(page, "ArrowLeft");
    expect((await etat(page)).position).toBe("0");
  });

  test("une touche qui rebondit (pédale) ne tourne qu'une page", async ({ page }) => {
    await ouvrirPartie(page);
    await page.keyboard.press("PageDown");
    await page.keyboard.press("PageDown"); // 2e appui en moins de 250 ms : ignoré
    await page.waitForTimeout(400);
    expect((await etat(page)).position).toBe("1");
  });

  test("pédale après un choix de thème à la souris : la page tourne, le thème reste", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    // Geste réaliste : clic sur la liste « Papier », flèche, Entrée (le focus reste sur la liste).
    await page.click("#choix-theme");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await expect(page.locator("body")).toHaveAttribute("data-theme", "sepia");
    await page.waitForTimeout(300);
    await touche(page, "PageDown");
    expect((await etat(page)).position).toBe("1");
    await expect(page.locator("body")).toHaveAttribute("data-theme", "sepia");
    await touche(page, "ArrowRight");
    expect((await etat(page)).position).toBe("2");
    await expect(page.locator("body")).toHaveAttribute("data-theme", "sepia");
  });

  test("liste ouverte à la souris puis refermée sans changer : la pédale en flèches tourne la page (WG-03)", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    // On regarde les choix, puis on reprend le même : la liste garde le focus, sans événement « change ».
    await page.click("#choix-mode");
    await page.keyboard.press("Enter");
    await expect(page.locator("#choix-mode")).toBeFocused();
    await page.waitForTimeout(300);
    await touche(page, "ArrowDown");
    expect(await etat(page)).toMatchObject({ mode: "une_page", position: "1" });
    await expect(page.locator("#choix-mode")).toHaveValue("une_page");
    // Même chose avec l'autre liste et une pédale réglée sur les flèches de côté.
    await page.click("#choix-theme");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(300);
    await touche(page, "ArrowRight");
    expect((await etat(page)).position).toBe("2");
    await expect(page.locator("body")).toHaveAttribute("data-theme", "original");
  });

  test("Échap ferme le menu même quand le focus est sur une liste", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.focus("#choix-mode");
    await page.keyboard.press("Escape");
    await expect(page.locator("#barre")).toBeHidden();
  });

  test("au clavier (Tab), les flèches changent encore la liste : accessibilité gardée", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.focus("#choix-theme");
    await page.keyboard.press("Shift+Tab"); // arrivée au clavier sur la liste « Affichage »
    await expect(page.locator("#choix-mode")).toBeFocused();
    const avant = await rendu(page);
    await page.keyboard.press("ArrowDown");
    await attendreRendu(page, avant);
    expect((await etat(page)).mode).toBe("deux_pages");
    expect((await etat(page)).position).toBe("0");
  });

  test("modes : deux pages, demi-page avec sa coupure, défilement", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    await choisirDansMenu(page, "#choix-mode", "deux_pages:2");
    expect((await etat(page)).pages).toBe("0,1");
    await capture(page, testInfo, "mode-deux-pages");
    await touche(page, "ArrowRight");
    expect((await etat(page)).pages).toBe("2");

    await choisirDansMenu(page, "#choix-mode", "demi_page");
    await touche(page, "Home");
    expect((await etat(page)).position).toBe("0");
    await touche(page, "ArrowRight");
    let e = await etat(page);
    expect(e.demi).toBe("1");
    expect(e.pages).toBe("1,0"); // haut de la page 2 au-dessus du bas de la page 1
    await expect(page.locator("#coupure")).toBeVisible();
    await capture(page, testInfo, "mode-demi-page");
    await touche(page, "ArrowRight");
    e = await etat(page);
    expect([e.position, e.demi]).toEqual(["1", "0"]);

    await choisirDansMenu(page, "#choix-mode", "defilement");
    const avant = await rendu(page);
    await page.mouse.move(640, 430);
    await page.mouse.wheel(0, 2500);
    await attendreRendu(page, avant);
    await capture(page, testInfo, "mode-defilement");
    // On a défilé : on n'est plus en haut de la page 2.
    const decalage = await page.evaluate(() => window.lecteurPartitions.etat.e.decalage);
    expect(decalage).toBeGreaterThan(1000);

    await choisirDansMenu(page, "#choix-mode", "une_page");
    // Le mode choisi est retenu par l'appareil.
    expect(await page.evaluate(() => JSON.parse(localStorage.getItem("partitions-lecteur:preferences")).mode)).toBe("une_page");
  });

  test("thèmes : chaque thème change le papier et l'encre", async ({ page }, testInfo) => {
    await ouvrirPartie(page);
    const fonds = {};
    for (const theme of ["sepia", "gris_clair", "anthracite", "noir", "contraste", "original"]) {
      await choisirDansMenu(page, "#choix-theme", theme);
      await capture(page, testInfo, `theme-${theme}`);
      fonds[theme] = await page.evaluate(() => {
        const canevas = document.querySelector(".page-rendue");
        const [r, g, b] = canevas.getContext("2d").getImageData(5, canevas.height - 5, 1, 1).data;
        return [r, g, b];
      });
    }
    expect(fonds.original).toEqual([255, 255, 255]);
    expect(fonds.noir).toEqual([0, 0, 0]);
    expect(fonds.sepia).toEqual([244, 236, 216]);
    expect(fonds.gris_clair).toEqual([218, 218, 218]);
    expect(fonds.anthracite).toEqual([43, 45, 48]);
    expect(fonds.contraste).toEqual([255, 255, 255]);
  });

  test("lien de saut puis « Retour »", async ({ page }) => {
    await ouvrirPartie(page);
    const centre = await centreAnnotation(page, donnees.annotations_autre.lien);
    expect(centre).not.toBeNull();
    const avant = await rendu(page);
    await page.mouse.click(centre[0], centre[1]);
    await attendreRendu(page, avant);
    expect((await etat(page)).position).toBe("2");
    await expect(page.locator("#bouton-retour")).toBeVisible();
    const apres = await rendu(page);
    await page.click("#bouton-retour");
    await attendreRendu(page, apres);
    expect((await etat(page)).position).toBe("0");
    await expect(page.locator("#bouton-retour")).toBeHidden();
  });

  test("zones de la souris : tiers gauche = page précédente, reste = page suivante", async ({ page }) => {
    await ouvrirPartie(page);
    let avant = await rendu(page);
    await page.mouse.click(1000, 500);
    await attendreRendu(page, avant);
    expect((await etat(page)).position).toBe("1");
    avant = await rendu(page);
    await page.mouse.click(150, 500);
    await attendreRendu(page, avant);
    expect((await etat(page)).position).toBe("0");
  });

  test("tourner une page : la rotation est enregistrée sur le serveur", async ({ page }) => {
    await ouvrirPartie(page, donnees.partie_reperes);
    await page.click("#bouton-menu");
    const reponse = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro") && r.request().method() === "POST");
    await page.click("#bouton-rotation");
    const corps = await (await reponse).json();
    expect(corps.resultats[0].statut).toBe("applique");
    expect(corps.resultats[0].objet.donnees.pages[0].rotation).toBe(90);
    await rechargerPartie(page);
    expect(await page.evaluate(() => window.lecteurPartitions.config.partie.pages[0].rotation)).toBe(90);
  });
});

test.describe("annotations", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.clear());
    await connecter(page);
  });

  async function dessinerTrait(page, depart, arrivee) {
    await page.mouse.move(depart[0], depart[1]);
    await page.mouse.down();
    for (let i = 1; i <= 12; i += 1) {
      await page.mouse.move(depart[0] + ((arrivee[0] - depart[0]) * i) / 12, depart[1] + ((arrivee[1] - depart[1]) * i) / 12 + (i % 2 ? 6 : -6));
    }
    await page.mouse.up();
  }

  test("stylo : le trait est enregistré, puis relu après rechargement", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    await expect(page.locator("#palette")).toBeVisible();
    await page.click('.couleur[title="Vert"]');
    const reponse = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro"));
    await dessinerTrait(page, [450, 560], [700, 560]);
    const corps = await (await reponse).json();
    expect(corps.resultats).toHaveLength(1);
    expect(corps.resultats[0].statut).toBe("applique");
    await expect(page.locator("body")).toHaveAttribute("data-en-attente", "0");
    const objet = corps.resultats[0].objet;
    expect(objet.donnees.type).toBe("trait");
    expect(objet.donnees.donnees.couleur).toBe("#2F6B3F");
    expect(objet.donnees.page).toBe(0);
    // Points dans le repère de la page (0..1), simplifiés.
    for (const [x, y, p] of objet.donnees.donnees.points) {
      expect(x).toBeGreaterThan(0);
      expect(x).toBeLessThan(1);
      expect(y).toBeGreaterThan(0.5);
      expect(y).toBeLessThan(0.8);
      expect(p).toBe(1);
    }
    await rechargerPartie(page);
    await expect.poll(() => pixelsDeCouleur(page, "#calque-annotations", [0x2f, 0x6b, 0x3f])).toBeGreaterThan(100);
  });

  test("texte : saisi au clavier, enregistré avec la police des annotations", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    await page.click('[data-outil="texte"]');
    await page.mouse.click(500, 420);
    const zone = page.locator(".saisie-texte");
    await expect(zone).toBeFocused();
    const reponse = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro"));
    await zone.fill("cresc.");
    await zone.press("Enter");
    const corps = await (await reponse).json();
    expect(corps.resultats[0].statut).toBe("applique");
    expect(corps.resultats[0].objet.donnees.donnees).toMatchObject({ texte: "cresc.", taille: 0.025 });
    const textes = (await annotationsServeur(page)).filter((a) => a.donnees.type === "texte").map((a) => a.donnees.donnees.texte);
    expect(textes).toContain("cresc.");
  });

  test("texte : Échap annule la saisie ; toucher ailleurs garde le premier texte et en ouvre un second", async ({ page }) => {
    const erreurs = [];
    page.on("pageerror", (erreur) => erreurs.push(erreur.message));
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    await page.click('[data-outil="texte"]');
    await page.mouse.click(500, 420);
    const zone = page.locator(".saisie-texte");
    await expect(zone).toBeFocused();
    await zone.fill("texte-A");
    // Toucher ailleurs : « texte-A » est enregistré et une nouvelle zone s'ouvre à l'endroit touché.
    const reponse = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro"));
    await page.mouse.click(700, 600);
    expect((await (await reponse).json()).resultats[0].objet.donnees.donnees.texte).toBe("texte-A");
    await expect(zone).toHaveCount(1);
    await expect(zone).toBeFocused();
    const boite = await zone.boundingBox();
    expect(Math.abs(boite.x - 700)).toBeLessThan(3);
    // Échap : la saisie est abandonnée, rien n'est envoyé.
    await zone.fill("texte-B");
    await zone.press("Escape");
    await expect(zone).toHaveCount(0);
    await page.waitForTimeout(800);
    expect(await page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(0);
    const textes = (await annotationsServeur(page)).filter((a) => a.donnees.type === "texte").map((a) => a.donnees.donnees.texte);
    expect(textes).toContain("texte-A");
    expect(textes).not.toContain("texte-B");
    // Échap n'a pas fermé l'outil (la touche est restée dans la zone de saisie).
    await expect(page.locator("#palette")).toBeVisible();
    expect(erreurs).toEqual([]);
  });

  test("Fermer avec une modification pas encore envoyée : on prévient, puis elle part depuis les autres pages", async ({ page }, testInfo) => {
    // Le proxy de DSM répond 502 pendant la mise à jour du conteneur.
    await page.route("**/lecteur/api/synchro", (route) => route.fulfill({ status: 502, contentType: "text/html", body: "<html>502 Bad Gateway</html>" }));
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    await dessinerTrait(page, [450, 380], [650, 380]);
    await expect(page.locator("#etat-envoi")).toContainText("1 modification pas encore enregistrée");
    const uuid = await page.evaluate(async () => (await window.lecteurPartitions.file.lister(window.lecteurPartitions.config.moi.uuid))[0].changement.uuid);
    const adresse = page.url();

    await page.click("#bouton-menu");
    await page.click("#lien-fermer");
    const dialogue = page.locator("#confirmation-fermer");
    await expect(dialogue).toBeVisible();
    await expect(dialogue).toContainText("1 modification n'est pas encore enregistrée sur le serveur");
    await capture(page, testInfo, "fermer-avec-modification");
    await page.click("#confirmation-fermer [value=rester]");
    await expect(dialogue).toBeHidden();
    expect(page.url()).toBe(adresse);

    // Le menu est resté ouvert : « Fermer » est toujours là.
    await page.click("#lien-fermer");
    await expect(dialogue).toBeVisible();
    await Promise.all([page.waitForURL(new RegExp(`/oeuvres/${donnees.oeuvre_essai}/`)), page.click("#confirmation-fermer [value=fermer]")]);

    // Le serveur répond de nouveau : la page de l'œuvre (et toute page du site) envoie la file.
    await page.unroute("**/lecteur/api/synchro");
    await page.goto("/bibliotheque/");
    await expect.poll(async () => (await annotationsServeur(page)).map((a) => a.uuid), { timeout: 20_000 }).toContain(uuid);
    // Le serveur l'a déjà quand la page reçoit sa réponse : la file se vide juste après.
    const restants = () =>
      page.evaluate(
        () =>
          new Promise((resoudre) => {
            const requete = indexedDB.open("partitions-lecteur");
            requete.onsuccess = () => {
              const compte = requete.result.transaction("changements").objectStore("changements").count();
              compte.onsuccess = () => resoudre(compte.result);
            };
          }),
      );
    await expect.poll(restants).toBe(0);
  });

  test("une modification refusée pour de bon pendant l'envoi depuis une autre page : on le dit, la file se vide", async ({ page }) => {
    // Une seule interception pour tout le test (WG-04) : le bandeau paraît AVANT le premier envoi, et la
    // retirer entre-temps laissait parfois cet envoi atteindre le vrai serveur, qui l'acceptait. Le
    // lecteur reçoit toujours 502 (il réessaie toutes les 5 s, même pendant le changement de page) ; la
    // partie a été mise à la corbeille entre-temps : une autre page du site reçoit le refus.
    const message = "L'élément auquel cette modification se rattache a été mis à la corbeille.";
    await page.route("**/lecteur/api/synchro", (route) => {
      if (new URL(route.request().headers().referer).pathname.startsWith("/lecteur/")) {
        return route.fulfill({ status: 502, contentType: "text/html", body: "<html>502</html>" });
      }
      const resultats = route.request().postDataJSON().changements.map((c) =>
        c.type === "annotation"
          ? { uuid: c.uuid, id_changement: c.id_changement, statut: "refuse", erreur: "parent_efface", message }
          : { uuid: c.uuid, id_changement: c.id_changement, statut: "applique" },
      );
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ resultats }) });
    });
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    const premierEnvoi = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro") && r.status() === 502);
    await dessinerTrait(page, [450, 420], [650, 420]);
    await expect(page.locator("#etat-envoi")).toContainText("1 modification pas encore enregistrée");
    await premierEnvoi;
    await page.goto("/setlists/");
    await expect(page.locator(".messages .message.error")).toContainText(
      `Une modification faite dans le lecteur n'a pas pu être enregistrée : ${message}`,
    );
    await expect(page.locator(".messages")).not.toContainText("maintenant enregistrée");
    const restants = await page.evaluate(
      () =>
        new Promise((resoudre) => {
          const requete = indexedDB.open("partitions-lecteur");
          requete.onsuccess = () => {
            const compte = requete.result.transaction("changements").objectStore("changements").count();
            compte.onsuccess = () => resoudre(compte.result);
          };
        }),
    );
    expect(restants).toBe(0);
  });

  test("une partie mise à la corbeille pendant la lecture : la rotation est gardée avec elle, et on le dit", async ({ page, context }) => {
    await ouvrirPartie(page, donnees.partie_corbeille);
    const revisionAvant = await page.evaluate((uuid) => window.lecteurPartitions.etat.parties.get(uuid).revision, donnees.partie_corbeille);
    // Ailleurs (une autre page, l'autre compte…), la partie part à la corbeille.
    const jeton = (await context.cookies()).find((c) => c.name === "partitions_csrftoken").value;
    const corbeille = await page.request.post(`/oeuvres/${donnees.oeuvre_corbeille}/`, {
      form: { action: "corbeille_partie", partie: donnees.partie_corbeille },
      headers: { "X-CSRFToken": jeton },
      maxRedirects: 0,
    });
    expect(corbeille.status()).toBe(302);
    await page.click("#bouton-menu");
    const reponse = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro") && r.request().method() === "POST");
    await page.click("#bouton-rotation");
    const resultat = (await (await reponse).json()).resultats[0];
    expect(resultat.objet.supprime).toBe(true);
    await expect(page.locator("#annonce")).toContainText("Cette partie a été mise à la corbeille");
    // Sa révision n'est pas reprise : elle ne sert de base à rien.
    const apres = await page.evaluate((uuid) => {
      const info = window.lecteurPartitions.etat.parties.get(uuid);
      return [info.revision, info.serveur.revision];
    }, donnees.partie_corbeille);
    expect(apres).toEqual([revisionAvant, revisionAvant]);
    expect(await page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(0);
  });

  test("gomme : efface mes annotations, jamais celles de l'autre compte", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    let reponse = page.waitForResponse((r) => r.url().includes("/lecteur/api/synchro"));
    await dessinerTrait(page, [450, 700], [650, 700]);
    const cree = (await (await reponse).json()).resultats[0].objet.uuid;

    await page.click('[data-outil="gomme"]');
    // Gommer sur le trait de Sacha : rien ne part, et le lecteur dit pourquoi (sans fenêtre).
    const trait = await centreAnnotation(page, donnees.annotations_autre.trait);
    await page.mouse.move(trait[0] - 60, trait[1]);
    await page.mouse.down();
    await page.mouse.move(trait[0] + 60, trait[1] + 20, { steps: 8 });
    await page.mouse.up();
    await expect(page.locator("#annonce")).toHaveText("Cette annotation est celle de Sacha : vous ne pouvez gommer que les vôtres.");
    // Gommer sur mon trait. Un trait laissé par un essai précédent a pu partir juste avant, avec celui de Sacha : on
    // attend la réponse qui parle du mien.
    reponse = page.waitForResponse(async (r) => r.url().includes("/lecteur/api/synchro") && (await r.text()).includes(cree));
    await page.mouse.move(550, 670);
    await page.mouse.down();
    await page.mouse.move(550, 730, { steps: 8 });
    await page.mouse.up();
    const corps = await (await reponse).json();
    const resultat = corps.resultats.find((r) => r.uuid === cree);
    expect(resultat).toMatchObject({ uuid: cree, statut: "applique" });
    expect(resultat.objet.supprime).toBe(true);
    const restants = (await annotationsServeur(page)).map((a) => a.uuid);
    expect(restants).not.toContain(cree);
    expect(restants).toContain(donnees.annotations_autre.trait);
  });

  test("réseau coupé pendant l'envoi : la modification attend dans IndexedDB, puis part", async ({ page }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    await page.route("**/lecteur/api/synchro", (route) => route.abort("internetdisconnected"));
    await dessinerTrait(page, [450, 250], [600, 300]);
    await expect(page.locator("#etat-envoi")).toContainText("1 modification pas encore enregistrée");
    await expect(page.locator("#etat-envoi")).toContainText("Hors ligne : les pages déjà affichées restent lisibles, les autres reviendront avec le réseau.");
    await expect(page.locator("#bouton-annoter")).toBeDisabled();
    // Rechargée sans réseau vers le serveur : la modification est toujours là (IndexedDB).
    await rechargerPartie(page);
    expect(await page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(1);
    await expect(page.locator("#etat-envoi")).toContainText("1 modification pas encore enregistrée");
    const uuid = await page.evaluate(async () => (await window.lecteurPartitions.file.lister(window.lecteurPartitions.config.moi.uuid))[0].changement.uuid);
    // Le réseau revient : l'envoi repart et la file se vide.
    await page.unroute("**/lecteur/api/synchro");
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await expect(page.locator("body")).toHaveAttribute("data-en-attente", "0");
    await expect(page.locator("#etat-envoi")).toBeHidden();
    expect((await annotationsServeur(page)).map((a) => a.uuid)).toContain(uuid);
  });

  test("hors ligne : lecture seule, la lecture continue", async ({ page, context }) => {
    await ouvrirPartie(page);
    await context.setOffline(true);
    await expect(page.locator("#etat-envoi")).toHaveText(/Hors ligne : les pages déjà affichées restent lisibles/);
    await page.click("#bouton-menu");
    await expect(page.locator("#bouton-annoter")).toBeDisabled();
    await page.click("#bouton-fermer-barre");
    await touche(page, "ArrowRight");
    expect((await etat(page)).position).toBe("1");
    await context.setOffline(false);
    await expect(page.locator("#etat-envoi")).toBeHidden();
    await page.click("#bouton-menu");
    await expect(page.locator("#bouton-annoter")).toBeEnabled();
  });

  test("session expirée : bandeau « Reconnectez-vous », rien n'est perdu", async ({ page, context }) => {
    await ouvrirPartie(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-annoter");
    await context.clearCookies({ name: "partitions_session" });
    await dessinerTrait(page, [450, 330], [600, 330]);
    await expect(page.locator("#etat-envoi")).toContainText("Votre session a expiré.");
    await expect(page.locator("#etat-envoi-lien")).toBeVisible();
    expect(await page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(1);
    // Reconnexion dans le même navigateur, retour au lecteur : la modification part.
    await connecter(page);
    await ouvrirPartie(page);
    await expect(page.locator("body")).toHaveAttribute("data-en-attente", "0");
  });
});

test.describe("jamais une page blanche", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.clear());
    await connecter(page);
  });

  /** Ouvre le lecteur avec une configuration changée, comme si le serveur l'avait envoyée. */
  async function ouvrirAvec(page, adresse, changer) {
    await page.route(`**${adresse}`, async (route) => {
      const reponse = await route.fetch();
      const texte = await reponse.text();
      const change = changer(texte);
      expect(change).not.toBe(texte);
      await route.fulfill({ response: reponse, body: change });
    });
    await page.goto(adresse);
  }

  test("setlist vide : pas de « Jouer », et le lecteur ouvert quand même le dit, avec « Fermer »", async ({ page }, testInfo) => {
    const erreurs = [];
    page.on("pageerror", (erreur) => erreurs.push(String(erreur)));
    await page.goto("/setlists/");
    await page.locator("[data-ouvrir-dialogue=dialogue-setlist]").first().click();
    await page.fill("#dialogue-setlist input[name=titre]", `Setlist vide (${testInfo.project.name})`);
    await page.click("#dialogue-setlist button[type=submit]");
    await expect(page.locator("h1")).toContainText("Setlist vide");
    const lire = page.locator(".entete-page").getByRole("link", { name: "Jouer" });
    await expect(lire).toHaveCount(0);
    const adresse = new URL(page.url()).pathname;

    await page.goto(`/lecteur${adresse}`);
    const avis = page.locator("#special");
    await expect(avis).toContainText("Cette setlist est vide");
    await expect(avis).toContainText("ajoutez-y des morceaux");
    await capture(page, testInfo, "setlist-vide");
    // Rien à lire : ni touche, ni geste, ni taille d'écran ne doit faire tomber le lecteur.
    for (const nom of ["PageDown", "Home", "n", "r"]) {
      await page.keyboard.press(nom);
      await page.waitForTimeout(260);
    }
    const taille = page.viewportSize();
    await page.setViewportSize({ width: taille.height, height: taille.width });
    await page.waitForTimeout(300);
    await expect(avis).toBeVisible();
    await page.click("#bouton-menu");
    await expect(page.locator("#lien-fermer")).toBeVisible();
    await expect(page.locator("#bouton-sommaire")).toBeHidden();
    await expect(page.locator("#bouton-annoter")).toBeHidden();
    await page.click("#bouton-fermer-barre");
    await page.setViewportSize(taille);
    await avis.getByRole("link", { name: "Fermer" }).click();
    await page.waitForURL(`**${adresse}`);

    // Le bouton « Jouer » suit la liste sans recharger la page : il revient avec le premier élément, repart avec le dernier.
    await page.fill("input[name=texte][maxlength='1000']", "Discours");
    await page.click("button:has-text('Texte')");
    await expect(lire).toBeVisible();
    await page.click("button[title='Retirer de la setlist']");
    await expect(lire).toHaveCount(0);
    expect(erreurs).toEqual([]);
  });

  test("un texte sans rien dedans garde un titre", async ({ page }) => {
    await ouvrirAvec(page, `/lecteur/setlists/${donnees.setlist}/`, (html) => html.replace(/("type": "texte", "texte": )"[^"]*"/, '$1" "'));
    await attendreRendu(page, 0);
    await page.evaluate(() => window.lecteurPartitions.commande({ type: "aller_a", element: "e4" }));
    await expect(page.locator("#special-titre")).toHaveText("Texte vide");
  });

  test("partition longue à arriver : « Préparation… » et « Fermer » en attendant", async ({ page }, testInfo) => {
    let liberer;
    const attente = new Promise((resoudre) => (liberer = resoudre));
    await page.route("**/fichiers/**", async (route) => {
      await attente;
      await route.continue();
    });
    await page.goto(`/lecteur/parties/${donnees.partie_essai}/`);
    const preparation = page.locator("#chargement");
    await expect(preparation).toBeVisible();
    await expect(preparation).toContainText("Préparation de la partition…");
    await expect(preparation.getByRole("link", { name: "Fermer" })).toBeVisible();
    await capture(page, testInfo, "preparation");
    liberer();
    await attendreRendu(page, 0);
    await expect(preparation).toBeHidden();
  });

  test("lecteur qui ne démarre pas : le message reste, avec « Fermer »", async ({ page }) => {
    await ouvrirAvec(page, `/lecteur/setlists/${donnees.setlist}/`, (html) => html.replace(/"preparation": \{/, '"preparation": null, "perdue": {'));
    const avis = page.locator("#special");
    await expect(avis).toContainText("Le lecteur n'a pas pu démarrer");
    await expect(avis).toContainText("Rechargez la page");
    await expect(avis.getByRole("link", { name: "Fermer" })).toBeVisible();
    await expect(page.locator("#chargement")).toBeHidden();
  });
});

test.describe("setlist enchaînée", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.clear());
    await connecter(page);
  });

  test("morceaux, tacet, pause, texte et bandeau « Ensuite »", async ({ page }, testInfo) => {
    await ouvrirSetlist(page);
    let e = await etat(page);
    expect([e.element, e.position]).toEqual(["e1", "0"]);
    await expect(page.locator("#repere")).toHaveAttribute("data-complet", "1/3 · Marche d'essai – Clarinette en Sib 1 · p. 1/3");
    // Le titre s'efface après quelques secondes ; le repère court reste affiché (§12.6).
    await expect(page.locator("#repere")).toHaveText("1/3 · p. 1/3", { timeout: 10_000 });
    await expect(page.locator("#repere")).toBeVisible();
    await touche(page, "PageDown");
    await touche(page, "PageDown");
    // Dernière page du morceau : annonce du suivant, avec « → enchaîner ».
    await expect(page.locator("#ensuite")).toBeVisible();
    await expect(page.locator("#ensuite-texte")).toHaveText("Ensuite : 2/3 Pièce en tacet – Tacet");
    await expect(page.locator("#ensuite-enchainer")).toBeVisible();
    await capture(page, testInfo, "setlist-ensuite");
    await touche(page, "PageDown");
    await expect(page.locator("#special-titre")).toHaveText("Pièce en tacet");
    await expect(page.locator("#special-motif")).toHaveText("Tacet");
    await capture(page, testInfo, "setlist-tacet");
    await touche(page, "PageDown");
    await expect(page.locator("#special-titre")).toHaveText("Entracte");
    await touche(page, "PageDown");
    await expect(page.locator("#special-titre")).toHaveText("Présentation des musiciens");
    await expect(page.locator("#ensuite-texte")).toHaveText("Ensuite : 3/3 Tailles mélangées – Clarinette en Sib 1");
    await expect(page.locator("#ensuite-note")).toHaveText("Reprise au signe");
    await touche(page, "PageDown");
    e = await etat(page);
    expect([e.element, e.position]).toEqual(["e5", "0"]);
    await expect(page.locator("#special")).toBeHidden();
    // « Précédente » au début d'un morceau revient à la fin de l'élément d'avant.
    await touche(page, "PageUp");
    await expect(page.locator("#special-titre")).toHaveText("Présentation des musiciens");
    // N et P : morceau suivant et précédent.
    await touche(page, "p");
    await expect(page.locator("#special-titre")).toHaveText("Entracte");
    await touche(page, "n");
    await touche(page, "n");
    expect((await etat(page)).element).toBe("e5");
  });

  test("fenêtres du lecteur sur un téléphone couché : leurs boutons restent à l'écran", async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 664, height: 260 });
    await ouvrirSetlist(page, donnees.setlist_longue);
    await page.click("#bouton-menu");
    await page.click("#bouton-sommaire");
    const sommaire = page.locator("#sommaire");
    await sommaire.locator("li").last().scrollIntoViewIfNeeded();
    await expect(sommaire.locator("li").last()).toBeInViewport({ ratio: 1 });
    await expect(sommaire.getByTitle("Fermer")).toBeInViewport({ ratio: 1 });
    await capture(page, testInfo, "sommaire-bas");
    await sommaire.getByTitle("Fermer").click();
    await page.evaluate(() => {
      document.querySelector("#confirmation-fermer-texte").textContent = "3 modifications sont encore sur cet appareil. ".repeat(12);
      document.querySelector("#confirmation-fermer").showModal();
    });
    for (const nom of ["Rester ici", "Fermer quand même"]) await expect(page.getByRole("button", { name: nom })).toBeInViewport({ ratio: 1 });
  });

  test("sommaire : aller directement à un morceau", async ({ page }, testInfo) => {
    await ouvrirSetlist(page);
    await page.click("#bouton-menu");
    await page.click("#bouton-sommaire");
    await expect(page.locator("#sommaire")).toBeVisible();
    await capture(page, testInfo, "setlist-sommaire");
    const avant = await rendu(page);
    await page.locator("#sommaire-liste button", { hasText: "Tailles mélangées" }).click();
    await attendreRendu(page, avant);
    expect((await etat(page)).element).toBe("e5");
    // Page 3 de « Tailles mélangées » : tournée de 90° à l'affichage (réglage de la partie).
    await touche(page, "PageDown");
    await touche(page, "PageDown");
    await capture(page, testInfo, "setlist-page-tournee");
    expect((await etat(page)).position).toBe("2");
  });
});

test.describe("autres parties et partition reçue", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.clear());
    await connecter(page);
  });

  test("hors setlist : « Autres parties » ouvre la grille du morceau", async ({ page }, testInfo) => {
    await ouvrirPartie(page, donnees.partie_mixte);
    await page.click("#bouton-menu");
    await page.click("#bouton-parties");
    await expect(page.locator("#parties")).toBeVisible();
    await expect(page.locator("#parties-oeuvre")).toHaveText("Tailles mélangées");
    await expect(page.locator("#parties-liste button[aria-current=true]")).toHaveText("Clarinette en Sib 1");
    await capture(page, testInfo, "autres-parties");
    await Promise.all([
      page.waitForURL(`**/lecteur/parties/${donnees.partie_grille}/`),
      page.locator("#parties-liste button", { hasText: "Grille" }).click(),
    ]);
    await attendreRendu(page, 0);
    expect(await page.evaluate(() => window.lecteurPartitions.config.partie.libelle)).toBe("Grille");
    // Une partie seule dans son œuvre : pas de menu « Autres parties ».
    await ouvrirPartie(page, donnees.partie_essai);
    await page.click("#bouton-menu");
    await expect(page.locator("#bouton-parties")).toBeHidden();
  });

  test("setlist : autre partie pour ce morceau, puis la partition reçue, en lecture seule", async ({ page }, testInfo) => {
    await ouvrirSetlist(page, donnees.setlist_recue);
    await expect(page.locator("#repere")).toHaveAttribute("data-complet", "1/2 · Tailles mélangées – Clarinette en Sib 1 · p. 1/4");
    await page.click("#bouton-menu");
    await page.click("#bouton-parties");
    const avant = await rendu(page);
    await page.locator("#parties-liste button", { hasText: "Grille" }).click();
    await attendreRendu(page, avant);
    await expect(page.locator("#repere")).toHaveAttribute("data-complet", "1/2 · Tailles mélangées – Grille · p. 1/2");
    await expect(page.locator("#annonce")).toContainText("Grille : affichée pour ce morceau.");
    await page.waitForTimeout(260);
    // Une page plus loin dans le même morceau : l'annonce reste.
    await touche(page, "ArrowRight");
    expect((await etat(page)).position).toBe("1");
    await expect(page.locator("#annonce")).toBeVisible();
    // Élément « fichier » : la partition reçue (pas encore rangée) s'affiche, sans menu « Autres parties ».
    await touche(page, "n");
    const e = await etat(page);
    expect([e.element, e.position, e.pages]).toEqual(["r2", "0", "0"]);
    // L'annonce du morceau précédent s'efface tout de suite (K4), bien avant ses 3,5 s.
    await expect(page.locator("#annonce")).toBeHidden({ timeout: 300 });
    await expect(page.locator("#special")).toBeHidden();
    await expect(page.locator("#repere")).toHaveAttribute("data-complet", /^2\/2 · Scan du concert – Partition reçue · p\. 1\//);
    await capture(page, testInfo, "setlist-partition-recue");
    await page.click("#bouton-menu");
    await expect(page.locator("#bouton-parties")).toBeHidden();
    // Lecture seule : un trait au stylet n'écrit rien.
    await page.click("#bouton-annoter");
    const boite = await page.locator("#scene").boundingBox();
    await page.mouse.move(boite.x + boite.width * 0.4, boite.y + boite.height * 0.5);
    await page.mouse.down();
    await page.mouse.move(boite.x + boite.width * 0.6, boite.y + boite.height * 0.55, { steps: 5 });
    await page.mouse.up();
    await expect(page.locator("#annonce")).toContainText("lecture seule");
    expect(await page.evaluate(() => window.lecteurPartitions.enAttente())).toBe(0);
    // Retour au premier morceau : la grille choisie reste affichée pendant la visite.
    await page.click("#bouton-terminer");
    await touche(page, "p");
    await expect(page.locator("#repere")).toHaveAttribute("data-complet", "1/2 · Tailles mélangées – Grille · p. 1/2");
  });

  test("PDF d'une partition reçue : session obligatoire", async ({ page }) => {
    const adresse = `/fichiers/imports/${donnees.import_recu}.pdf`;
    expect((await page.request.get(adresse)).status()).toBe(200);
    await page.context().clearCookies();
    expect((await page.request.get(adresse)).status()).toBe(401);
  });
});

test("repère des annotations : pdf.js lit reperes.pdf comme PDFium (§5.5, §12.12)", async ({ page }) => {
  await connecter(page);
  await ouvrirPartie(page, donnees.partie_reperes);
  const reperes = JSON.parse(fs.readFileSync(path.join(RACINE, "contrats", "reperes.json"), "utf8"));
  const sha = await page.evaluate(() => window.lecteurPartitions.config.partie.sha256);
  const mesures = await page.evaluate(
    async ({ sha, pages }) => {
      const { config } = window.lecteurPartitions;
      const pdfjs = await import(config.pdfjs.module);
      const donnees = new Uint8Array(await (await fetch(`/fichiers/${sha}.pdf`)).arrayBuffer());
      const doc = await pdfjs.getDocument({ data: donnees, standardFontDataUrl: config.pdfjs.polices, isEvalSupported: false }).promise;
      const resultats = [];
      for (const attendu of pages) {
        const page = await doc.getPage(attendu.index + 1);
        const vue = page.getViewport({ scale: 1 });
        const echelle = 2;
        const grande = page.getViewport({ scale: echelle });
        const canevas = document.createElement("canvas");
        canevas.width = Math.round(grande.width);
        canevas.height = Math.round(grande.height);
        const ctx = canevas.getContext("2d", { willReadFrequently: true });
        await page.render({ canvasContext: ctx, canvas: canevas, viewport: grande, background: "#ffffff" }).promise;
        const d = ctx.getImageData(0, 0, canevas.width, canevas.height).data;
        let x0 = Infinity;
        let y0 = Infinity;
        let x1 = -Infinity;
        let y1 = -Infinity;
        for (let y = 0; y < canevas.height; y += 1) {
          for (let x = 0; x < canevas.width; x += 1) {
            const i = (y * canevas.width + x) * 4;
            // « Plus sombre que 50 % de gris » (contrats/reperes.json).
            if (0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2] < 127.5) {
              x0 = Math.min(x0, x);
              y0 = Math.min(y0, y);
              x1 = Math.max(x1, x + 1);
              y1 = Math.max(y1, y + 1);
            }
          }
        }
        resultats.push({ taille: [vue.width, vue.height], image: [canevas.width, canevas.height], carre: [x0, y0, x1, y1] });
      }
      return resultats;
    },
    { sha, pages: reperes.pages },
  );
  reperes.pages.forEach((attendu, i) => {
    const mesure = mesures[i];
    expect(Math.abs(mesure.taille[0] - attendu.taille_repere[0]), `page ${i} largeur`).toBeLessThanOrEqual(reperes.tolerance_points);
    expect(Math.abs(mesure.taille[1] - attendu.taille_repere[1]), `page ${i} hauteur`).toBeLessThanOrEqual(reperes.tolerance_points);
    const [l, h] = mesure.image;
    const attenduPx = [attendu.carre_repere[0] * l, attendu.carre_repere[1] * h, attendu.carre_repere[2] * l, attendu.carre_repere[3] * h];
    mesure.carre.forEach((valeur, k) => {
      expect(Math.abs(valeur - attenduPx[k]), `page ${i} coin ${k}`).toBeLessThanOrEqual(reperes.tolerance_pixels);
    });
  });
});
