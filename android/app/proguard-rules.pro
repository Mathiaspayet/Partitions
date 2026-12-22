# Règles R8 de l'appli Partitions (APK publié, minifié).

# --- SDK Onyx Boox (stylet basse latence, §12.8) ---
# Le SDK utilise de la réflexion (EpdController, ReflectUtil) et du JNI (RawInputReader) ; la démo Onyx
# est livrée sans minification. On garde tout le SDK tel quel (quelques centaines de Ko).
-keep class com.onyx.android.sdk.** { *; }
# Classes absentes tirées par onyxsdk-base (exclues ou jamais publiées) : sans -dontwarn, R8 échoue.
-dontwarn com.alibaba.fastjson.**
-dontwarn com.onyx.android.sdk.BR
-dontwarn com.tencent.mmkv.**
-dontwarn org.joda.convert.**

# --- kotlinx.serialization : modèles de l'API (noyau) et routes de navigation ---
# Les bibliothèques fournissent leurs propres règles ; on garde en plus les sérialiseurs de nos classes,
# lus par réflexion quand une route ou un modèle est désérialisé par son nom.
-keepclassmembers @kotlinx.serialization.Serializable class fr.partitions.** {
    static ** Companion;
    *** Companion;
    kotlinx.serialization.KSerializer serializer(...);
}
-keepclasseswithmembers class fr.partitions.** {
    kotlinx.serialization.KSerializer serializer(...);
}

# --- ML Kit : QR code de l'appairage et geste de la tête (§12.7, §12.11) ---
# ML Kit démarre ses modules par réflexion : il lit leurs noms (« …Registrar ») dans le manifeste, puis
# appelle leur constructeur sans argument. La règle livrée avec firebase-components (« -keep class * ») ne
# garde que la classe : avec les règles strictes d'AGP 9, R8 retire ce constructeur. ML Kit ne trouve
# alors plus ses modules, ne laisse qu'un avertissement dans le journal, et BarcodeScanning.getClient ou
# FaceDetection.getClient font tomber l'appli. Invisible en debug, qui n'est pas compacté.
-keepclassmembers class * implements com.google.firebase.components.ComponentRegistrar {
    <init>();
}

# --- Mise à jour de l'appli : le récepteur de l'installateur est nommé dans le manifeste ---
-keep class fr.partitions.lecteur.maj.RecepteurInstallation { *; }
