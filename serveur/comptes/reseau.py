"""D'où vient une demande ? (réseau de la maison ou non)"""
import ipaddress

# Entêtes ajoutés par un proxy inversé : leur présence montre que la demande
# vient de l'extérieur (proxy inversé de DSM).
ENTETES_PROXY = ("HTTP_X_FORWARDED_FOR", "HTTP_X_REAL_IP", "HTTP_FORWARDED", "HTTP_X_FORWARDED_PROTO")

# Plages d'adresses d'un réseau de maison (et l'appareil lui-même). Liste
# explicite : plus stricte que la notion « privée » de Python, qui inclut aussi
# des adresses réservées à la documentation.
RESEAUX_LOCAUX = [
    ipaddress.ip_network(plage)
    for plage in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
]


def _adresse(texte):
    """L'adresse IP écrite dans « texte », ou None si ce n'en est pas une."""
    try:
        adresse = ipaddress.ip_address((texte or "").strip())
    except ValueError:
        return None
    if adresse.version == 6 and adresse.ipv4_mapped:
        adresse = adresse.ipv4_mapped
    return adresse


def _est_locale(adresse):
    return adresse is not None and any(adresse in reseau for reseau in RESEAUX_LOCAUX)


def adresse_ip(request):
    """
    Adresse de l'appareil qui se connecte (sert au verrouillage après 5 essais ratés).

    Derrière le proxy inversé de DSM, toutes les demandes arrivent depuis le NAS
    lui-même : la vraie adresse est alors dans l'entête X-Real-IP, que DSM écrit
    (et remplace si l'appareil en envoie un). On ne la croit que si la demande
    arrive d'une adresse de la maison : depuis Internet, le port de l'appli
    n'est joignable qu'à travers le proxy.
    """
    directe = _adresse(request.META.get("REMOTE_ADDR"))
    if _est_locale(directe):
        relayee = _adresse(request.META.get("HTTP_X_REAL_IP"))
        if relayee is None:
            # À défaut, la dernière adresse de X-Forwarded-For : celle que le proxy a ajoutée.
            relayee = _adresse((request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[-1])
        if relayee is not None:
            return str(relayee)
    return str(directe) if directe is not None else None


def est_reseau_local(request):
    """Vrai si la demande vient directement d'un appareil de la maison (pas à travers le proxy)."""
    if any(request.META.get(entete) for entete in ENTETES_PROXY):
        return False
    return _est_locale(_adresse(request.META.get("REMOTE_ADDR")))
