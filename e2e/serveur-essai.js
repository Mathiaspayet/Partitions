#!/usr/bin/env node
/*
 * Serveur Partitions jetable pour les essais de l'interface (lancé par playwright.config.js).
 *
 * 1. crée des dossiers temporaires (base, bibliothèque, sauvegardes) : jamais serveur/.local, jamais
 *    un vrai NAS ;
 * 2. applique les migrations et crée les données de démonstration (donnees_demo --forcer) ;
 * 3. démarre le serveur web (port E2E_PORT, 8622 par défaut) et le worker, qui fabrique les livrets ;
 * 4. quand Playwright a fini, il reçoit SIGTERM : il arrête ses deux programmes et efface ses dossiers
 *    (sauf si E2E_GARDER=1, pour lire les journaux après un échec).
 */
"use strict";

const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const SERVEUR = path.resolve(__dirname, "..", "serveur");
const PORT = Number(process.env.E2E_PORT || 8622);
const PYTHON = process.env.E2E_PYTHON || "python3";

const temporaire = fs.mkdtempSync(path.join(os.tmpdir(), "partitions-e2e-"));
const environnement = {
  ...process.env,
  PARTITIONS_DONNEES: path.join(temporaire, "donnees"),
  PARTITIONS_BIBLIOTHEQUE: path.join(temporaire, "bibliotheque"),
  PARTITIONS_SAUVEGARDES: path.join(temporaire, "sauvegardes"),
  DJANGO_SECRET_KEY: `essai-e2e-${Date.now()}`,
  PARTITIONS_DEBUG: "1",
  PYTHONUNBUFFERED: "1",
};
for (const cle of ["PARTITIONS_DONNEES", "PARTITIONS_BIBLIOTHEQUE", "PARTITIONS_SAUVEGARDES"]) {
  fs.mkdirSync(environnement[cle], { recursive: true });
}

const programmes = [];
let arretEnCours = false;

function enMarche(programme) {
  return programme.exitCode === null && programme.signalCode === null;
}

function finDuJournal(nom) {
  try {
    return fs.readFileSync(path.join(temporaire, `${nom}.log`), "utf8").split("\n").slice(-30).join("\n");
  } catch (erreur) {
    return "";
  }
}

async function arreter(code) {
  if (arretEnCours) return;
  arretEnCours = true;
  for (const programme of programmes) if (enMarche(programme)) programme.kill("SIGTERM");
  const fins = programmes.filter(enMarche).map((programme) => new Promise((resoudre) => programme.once("exit", resoudre)));
  await Promise.race([Promise.all(fins), new Promise((resoudre) => setTimeout(resoudre, 5000))]);
  for (const programme of programmes) if (enMarche(programme)) programme.kill("SIGKILL");
  if (process.env.E2E_GARDER) console.error(`Données et journaux de l'essai gardés dans ${temporaire}`);
  else fs.rmSync(temporaire, { recursive: true, force: true });
  process.exit(code);
}

process.on("SIGTERM", () => arreter(0));
process.on("SIGINT", () => arreter(0));

function commande(...arguments_) {
  const resultat = spawnSync(PYTHON, ["manage.py", ...arguments_], { cwd: SERVEUR, env: environnement, encoding: "utf8" });
  if (resultat.status !== 0) {
    console.error(`manage.py ${arguments_.join(" ")} a échoué :\n${resultat.stdout || ""}\n${resultat.stderr || resultat.error || ""}`);
    arreter(1);
    return false;
  }
  return true;
}

function demarrer(nom, arguments_) {
  // Les journaux vont dans un fichier : Playwright n'affiche que nos propres messages d'erreur.
  const journal = fs.openSync(path.join(temporaire, `${nom}.log`), "a");
  const programme = spawn(PYTHON, ["manage.py", ...arguments_], { cwd: SERVEUR, env: environnement, stdio: ["ignore", journal, journal] });
  programme.on("exit", (code, signal) => {
    if (!arretEnCours) {
      console.error(`Le programme « ${nom} » s'est arrêté (${code ?? signal}) :\n${finDuJournal(nom)}`);
      arreter(1);
    }
  });
  programmes.push(programme);
}

function portLibre() {
  // Un port que le système dit libre, pour le serveur interne du worker (jamais exposé).
  return new Promise((resoudre, refuser) => {
    const serveur = net.createServer();
    serveur.once("error", refuser);
    serveur.listen(0, "127.0.0.1", () => {
      const { port } = serveur.address();
      serveur.close(() => resoudre(port));
    });
  });
}

async function principal() {
  if (!commande("migrate", "-v0") || !commande("donnees_demo", "--forcer")) return;
  demarrer("web", ["runserver", `127.0.0.1:${PORT}`, "--noreload"]);
  demarrer("worker", ["worker", "--port-interne", String(process.env.E2E_PORT_INTERNE || (await portLibre()))]);
  console.error(`Serveur d'essai sur http://127.0.0.1:${PORT}/ (dossier ${temporaire})`);
}

principal().catch((erreur) => {
  console.error(erreur);
  arreter(1);
});
