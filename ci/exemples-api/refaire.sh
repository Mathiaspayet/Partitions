#!/usr/bin/env bash
# Refait les exemples de ce dossier avec les vrais outils d'Android (javac, R8) :
#
#     ANDROID_HOME=/opt/android-sdk bash ci/exemples-api/refaire.sh
#
# recent.dex            une petite appli d'essai compactée par R8 (recent.mapping.txt), avec des fonctions trop
#                       récentes pour Android 9 : gardées par la version d'Android, non gardées, intégrées par R8
#                       dans une autre fonction, remplacées par R8, ou appelées par une bibliothèque ;
# sain.dex              la même sans les fautes (sain.mapping.txt) ;
# api-versions.xml      les classes du SDK dont ces exemples se servent, extraites du vrai fichier.
#
# Ils servent aux tests de ci/controler_api_android.py (serveur/exploitation/tests/test_controler_api_android.py).
# Inutile de les refaire à chaque version : seulement si le contrôle doit lire quelque chose de nouveau.
set -euo pipefail

ici="$(cd "$(dirname "$0")" && pwd)"
outils="$(ls -d "$ANDROID_HOME"/build-tools/*/ | sort -V | tail -n 1)"
plateforme="$(ls -d "$ANDROID_HOME"/platforms/*/ | sort -V | tail -n 1)"
travail="$(mktemp -d)"
trap 'rm -rf "$travail"' EXIT

classe() { # <exemple> <nom complet> <corps de la déclaration>
  mkdir -p "$travail/$1/src"
  printf 'package %s;\n%s\n' "${2%.*}" "$3" > "$travail/$1/src/${2##*.}.java"
}

for cas in recent sain; do
  classe "$cas" fr.partitions.exemple.Ecran \
    'public class Ecran extends android.app.Activity {
       protected void onCreate(android.os.Bundle b) {
         super.onCreate(b);
         if (android.os.Build.VERSION.SDK_INT >= 33) setTitle(b.getSerializable("titre", String.class));
         setTitle(getTitle() + Dates.jour(java.time.Instant.now()) + " été ".strip() + Listes.premier(new java.util.ArrayList<>(java.util.List.of(getTitle()))));
         setTitle(org.exemple.Bibliotheque.nom(this) + Systeme.numero());
       }
     }'
  # Une bibliothèque, qui se garde elle-même : elle n'est pas jugée.
  classe "$cas" org.exemple.Bibliotheque \
    'public class Bibliotheque {
       public static String nom(android.content.Context c) { return c.getAttributionTag() + c.getOpPackageName(); }
     }'
done
classe recent fr.partitions.exemple.Dates \
  'class Dates { static String jour(java.time.Instant i) { return "" + java.time.LocalDate.ofInstant(i, java.time.ZoneId.systemDefault()); } }'
classe recent fr.partitions.exemple.Listes 'class Listes { static Object premier(java.util.List<?> l) { return l.removeFirst(); } }'
classe recent fr.partitions.exemple.Systeme 'class Systeme { static long numero() { return ProcessHandle.current().pid(); } }'
classe sain fr.partitions.exemple.Dates \
  'class Dates { static String jour(java.time.Instant i) { return "" + i.atZone(java.time.ZoneId.systemDefault()).toLocalDate(); } }'
classe sain fr.partitions.exemple.Listes 'class Listes { static Object premier(java.util.List<?> l) { return l.remove(0); } }'
classe sain fr.partitions.exemple.Systeme 'class Systeme { static long numero() { return android.os.Process.myPid(); } }'

cat > "$travail/regles.pro" <<'REGLES'
-keep class * extends android.app.Activity { <init>(); }
-keepattributes LineNumberTable,SourceFile
-dontwarn java.lang.ProcessHandle
REGLES

for cas in recent sain; do
  mkdir -p "$travail/$cas/classes" "$travail/$cas/dex"
  # Comme le noyau : écrit avec les fonctions de Java 21. Les classes d'Android viennent du SDK.
  javac --release 21 -cp "$plateforme/android.jar" -d "$travail/$cas/classes" "$travail/$cas"/src/*.java
  (cd "$travail/$cas/classes" && jar cf ../exemple.jar .)
  java -cp "$outils/lib/d8.jar" com.android.tools.r8.R8 --release --min-api 28 --lib "$plateforme/android.jar" \
    --pg-conf "$travail/regles.pro" --pg-map-output "$travail/$cas/mapping.txt" --output "$travail/$cas/dex" "$travail/$cas/exemple.jar"
  cp "$travail/$cas/dex/classes.dex" "$ici/$cas.dex"
  cp "$travail/$cas/mapping.txt" "$ici/$cas.mapping.txt"
done

python3 - "$plateforme/data/api-versions.xml" "$ici" <<'PYTHON'
import re
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

source, ici = sys.argv[1], Path(sys.argv[2])
racine = ElementTree.parse(source).getroot()
classes = {classe.get("name"): classe for classe in racine.findall("class")}
nommees = {nom.decode() for dex in ici.glob("*.dex") for nom in re.findall(rb"L((?:java|android)/[\w/$]+);", dex.read_bytes())}
membres = {nom.decode() for dex in ici.glob("*.dex") for nom in re.findall(rb"[\w<>$]{3,}", dex.read_bytes())}
gardees, a_voir = set(), nommees | {"java/lang/Object"}
while a_voir:
    nom = a_voir.pop()
    if nom in classes and nom not in gardees:
        gardees.add(nom)
        a_voir |= {p.get("name") for p in classes[nom] if p.tag in ("extends", "implements")}
for nom, classe in classes.items():
    if nom not in gardees:
        racine.remove(classe)
        continue
    for membre in list(classe):
        if membre.tag in ("method", "field") and membre.get("name").split("(")[0] not in membres:
            classe.remove(membre)
ElementTree.indent(racine, " ")
ElementTree.ElementTree(racine).write(ici / "api-versions.xml", encoding="utf-8", xml_declaration=True)
PYTHON
ls -l "$ici"
