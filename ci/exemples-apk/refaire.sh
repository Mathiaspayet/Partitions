#!/usr/bin/env bash
# Refait les exemples de ce dossier avec les vrais outils d'Android (javac, R8, aapt2) :
#
#     ANDROID_HOME=/opt/android-sdk bash ci/exemples-apk/refaire.sh
#
# AndroidManifest.xml   manifeste binaire d'une petite appli d'essai ;
# complet.dex           ses classes compactées par R8 avec les bonnes règles (complet.mapping.txt) ;
# abime.dex             les mêmes, avec des règles trop faibles (abime.mapping.txt) : le module ML Kit a perdu
#                       son constructeur (comme avec la règle de firebase-components), TravailSynchro a changé
#                       de nom, la classe sérialisable n'a plus son sérialiseur.
#
# Ils servent aux tests de ci/controler_apk.py (serveur/exploitation/tests/test_controler_apk.py). Inutile de
# les refaire à chaque version : seulement si le contrôle doit lire quelque chose de nouveau.
set -euo pipefail

ici="$(cd "$(dirname "$0")" && pwd)"
outils="$(ls -d "$ANDROID_HOME"/build-tools/*/ | sort -V | tail -n 1)"
android="$(ls "$ANDROID_HOME"/platforms/*/android.jar | sort -V | tail -n 1)"
travail="$(mktemp -d)"
trap 'rm -rf "$travail"' EXIT
mkdir -p "$travail/src" "$travail/classes"

classe() { # <nom complet> <corps de la déclaration>
  mkdir -p "$travail/src/$(dirname "${1//.//}")"
  printf 'package %s;\n%s\n' "${1%.*}" "$2" > "$travail/src/${1//.//}.java"
}

classe com.google.firebase.components.ComponentRegistrar 'public interface ComponentRegistrar { String modules(); }'
classe com.google.mlkit.exemple.ExempleRegistrar \
  'public class ExempleRegistrar implements com.google.firebase.components.ComponentRegistrar { public ExempleRegistrar() {} public String modules() { return "exemple"; } }'
classe androidx.work.WorkerParameters 'public class WorkerParameters {}'
classe androidx.work.OverwritingInputMerger 'public class OverwritingInputMerger { public OverwritingInputMerger() {} }'
classe androidx.work.impl.WorkDatabase_Impl 'public class WorkDatabase_Impl { public WorkDatabase_Impl() {} }'
classe fr.partitions.lecteur.donnees.BaseLecteur_Impl 'public class BaseLecteur_Impl { public BaseLecteur_Impl() {} }'
classe fr.partitions.lecteur.synchro.TravailSynchro \
  'public class TravailSynchro { public TravailSynchro(android.content.Context c, androidx.work.WorkerParameters p) { System.out.println(c + "" + p); } }'
classe kotlinx.serialization.KSerializer 'public interface KSerializer { String nom(); }'
classe fr.partitions.exemple.Fiche \
  'public class Fiche {
     public static final Companion Companion = new Companion();
     public static final class Companion { public kotlinx.serialization.KSerializer serializer() { return () -> "Fiche"; } }
   }'
classe fr.partitions.exemple.Appli 'public class Appli extends android.app.Application {}'
classe fr.partitions.exemple.Ecran \
  'public class Ecran extends android.app.Activity {
     protected void onCreate(android.os.Bundle b) {
       super.onCreate(b);
       new fr.partitions.lecteur.synchro.TravailSynchro(this, new androidx.work.WorkerParameters());
       setTitle(String.valueOf(fr.partitions.exemple.Fiche.Companion));
     }
   }'

cat > "$travail/AndroidManifest.xml" <<'XML'
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="fr.partitions.exemple">
  <uses-sdk android:minSdkVersion="28" android:targetSdkVersion="36" />
  <application android:name="fr.partitions.exemple.Appli" android:label="Essai été">
    <activity android:name="fr.partitions.exemple.Ecran" android:exported="false" />
    <meta-data android:name="com.google.firebase.components:com.google.mlkit.exemple.ExempleRegistrar"
        android:value="com.google.firebase.components.ComponentRegistrar" />
    <meta-data android:name="reglage.sans.rapport" android:value="12" />
  </application>
</manifest>
XML

cat > "$travail/communes.pro" <<'REGLES'
-keep class * extends android.app.Application { <init>(); }
-keep class * extends android.app.Activity { <init>(); }
-keep class androidx.work.OverwritingInputMerger { <init>(); }
-keep class androidx.work.WorkerParameters { <init>(); }
-keep class **_Impl { <init>(); }
REGLES
cat > "$travail/complet.pro" <<'REGLES'
-keep class * implements com.google.firebase.components.ComponentRegistrar { <init>(); }
-keep class fr.partitions.lecteur.synchro.TravailSynchro { <init>(...); }
-keepclassmembers class fr.partitions.exemple.Fiche$Companion { *** serializer(); }
-keep,allowobfuscation class fr.partitions.exemple.Fiche { *** Companion; }
-keep,allowobfuscation interface kotlinx.serialization.KSerializer
REGLES
# Le R8 du SDK ajoute encore le constructeur par défaut à une règle « -keep class » sans membres ; avec AGP 9
# (android.r8.strictFullModeForKeepRules), plus du tout. Nommer une autre méthode donne ici le même résultat.
cat > "$travail/abime.pro" <<'REGLES'
-keep class * implements com.google.firebase.components.ComponentRegistrar { *** modules(); }
-keep,allowobfuscation class fr.partitions.lecteur.synchro.TravailSynchro
-keep,allowobfuscation class fr.partitions.exemple.Fiche { *** Companion; }
REGLES

javac --release 17 -cp "$android" -d "$travail/classes" $(find "$travail/src" -name '*.java')
(cd "$travail/classes" && jar cf ../exemple.jar .)
for cas in complet abime; do
  mkdir "$travail/$cas"
  java -cp "$outils/lib/d8.jar" com.android.tools.r8.R8 --release --min-api 28 --lib "$android" \
    --pg-conf "$travail/communes.pro" --pg-conf "$travail/$cas.pro" \
    --pg-map-output "$travail/$cas/mapping.txt" --output "$travail/$cas" "$travail/exemple.jar"
  cp "$travail/$cas/classes.dex" "$ici/$cas.dex"
  # Les lignes de commentaire donnent la version de R8 et une empreinte : inutiles ici.
  grep -v '^#' "$travail/$cas/mapping.txt" > "$ici/$cas.mapping.txt"
done
"$outils/aapt2" link --manifest "$travail/AndroidManifest.xml" -I "$android" -o "$travail/exemple.apk"
unzip -p "$travail/exemple.apk" AndroidManifest.xml > "$ici/AndroidManifest.xml"
ls -l "$ici"
