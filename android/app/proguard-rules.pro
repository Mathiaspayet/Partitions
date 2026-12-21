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

# --- Mise à jour de l'appli : le récepteur de l'installateur est nommé dans le manifeste ---
-keep class fr.partitions.lecteur.maj.RecepteurInstallation { *; }
