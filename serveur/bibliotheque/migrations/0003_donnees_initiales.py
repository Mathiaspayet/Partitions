"""
Données initiales : compteur des révisions, réglages réservés, liste de référence des instruments.

Les instruments sont des objets synchronisables : chacun reçoit ici sa révision (§4.0.1, jamais
revision=0), tirée du compteur par le modèle historique Compteur (valeur + 1 par objet).

Synonymes : formes françaises, anglaises, allemandes, italiennes et espagnoles, plus les
abréviations courantes des partitions (« Cl. », « Tpt », « Sax. A. », « Pos. »...), enregistrées
NORMALISÉES (contrats/normalisation.json : « Sax. A. » -> « sax a »). Un même synonyme ne désigne
jamais deux instruments (test). Les mots ambigus sont attribués au sens le plus courant dans une
harmonie, un big band ou un groupe pop : « alto » = saxophone alto, « ténor » = saxophone ténor,
« basse » = guitare basse, « baryton » = saxhorn baryton (l'alto des cordes s'appelle
« Alto (cordes) »).
"""
import uuid

from django.db import migrations
from django.utils import timezone

from bibliotheque.normalisation import normaliser

# (nom, famille, transposition par défaut, clé par défaut, synonymes bruts) — dans l'ordre du conducteur.
INSTRUMENTS = [
    # Bois
    ("Piccolo", "bois", "ut", "sol",
     ["petite flûte", "picc.", "pic.", "ottavino", "kleine Flöte", "flautín", "flautino", "piccolo flute"]),
    ("Flûte", "bois", "ut", "sol",
     ["flûtes", "fl.", "fte", "flute", "flutes", "flûte traversière", "flauto", "flauti", "Flöte", "Flöten",
      "flauta", "flautas", "concert flute"]),
    ("Flûte alto", "bois", "sol", "sol",
     ["alto flute", "flauto contralto", "Altflöte", "flauta alto", "flûte en sol"]),
    ("Flûte à bec", "bois", "ut", "sol",
     ["recorder", "Blockflöte", "flauto dolce", "flauta dulce", "flûte douce"]),
    ("Hautbois", "bois", "ut", "sol",
     ["htb.", "hb.", "ob.", "oboe", "oboes", "oboi", "Oboen", "oboes"]),
    ("Cor anglais", "bois", "fa", "sol",
     ["english horn", "corno inglese", "Englischhorn", "corno inglés", "c.a.", "eng. hn."]),
    ("Basson", "bois", "ut", "fa",
     ["bassons", "bsn.", "bn.", "bassoon", "bassoons", "fagotto", "fagotti", "Fagott", "Fagotte", "fagot", "fg."]),
    ("Contrebasson", "bois", "ut", "fa",
     ["contrabassoon", "double bassoon", "contrafagotto", "Kontrafagott", "contrafagot", "cbsn.", "cbn."]),
    ("Petite clarinette", "bois", "mib", "sol",
     ["clarinette mib", "clarinette en mib", "Eb clarinet", "E flat clarinet", "clarinetto piccolo",
      "Es-Klarinette", "requinto", "cl. mib", "clarinete requinto"]),
    ("Clarinette", "bois", "sib", "sol",
     ["clarinettes", "cl.", "clar.", "clt.", "clarinet", "clarinets", "clarinetto", "clarinetti", "Klarinette",
      "Klarinetten", "klar.", "clarinete", "clarinetes"]),
    ("Clarinette alto", "bois", "mib", "sol",
     ["alto clarinet", "clarinetto contralto", "Altklarinette", "clarinete alto", "alto cl."]),
    ("Clarinette basse", "bois", "sib", "sol",
     ["cl. b.", "cl. basse", "bass clarinet", "b. cl.", "bcl.", "clarinetto basso", "Bassklarinette",
      "clarinete bajo", "bass cl."]),
    ("Clarinette contrebasse", "bois", "sib", "sol",
     ["contrabass clarinet", "clarinetto contrabbasso", "Kontrabassklarinette", "clarinete contrabajo",
      "contra alto clarinet", "cb. cl."]),
    ("Saxophone sopranino", "bois", "mib", "sol",
     ["sopranino", "sopranino sax", "sax sopranino", "sopranino saxophone", "Sopraninosaxophon"]),
    ("Saxophone soprano", "bois", "sib", "sol",
     ["sax soprano", "sax. soprano", "soprano sax", "soprano saxophone", "sop. sax", "s. sax", "ss",
      "Sopransaxophon", "saxofono soprano", "saxofón soprano", "sax. s."]),
    ("Saxophone alto", "bois", "mib", "sol",
     ["saxophones alto", "sax alto", "sax. alto", "sax. a.", "a. sax", "alto sax", "alto saxophone", "as",
      "alto", "altos", "Altsaxophon", "Altsax", "saxofono contralto", "sax contralto", "saxofón alto"]),
    ("Saxophone ténor", "bois", "sib", "sol",
     ["saxophones ténor", "sax ténor", "sax. ténor", "sax. t.", "t. sax", "tenor sax", "tenor saxophone",
      "ts", "ténor", "ténors", "tenor", "tenors", "Tenorsaxophon", "Tenorsax", "saxofono tenore", "saxofón tenor"]),
    ("Saxophone baryton", "bois", "mib", "sol",
     ["sax baryton", "sax. baryton", "sax. bar.", "bari sax", "bari", "baritone sax", "baritone saxophone",
      "bs", "Baritonsaxophon", "Baritonsax", "saxofono baritono", "saxofón barítono"]),
    ("Saxophone basse", "bois", "sib", "sol",
     ["sax basse", "bass sax", "bass saxophone", "Basssaxophon", "saxofono basso", "saxofón bajo"]),
    # Cuivres
    ("Cornet", "cuivres", "sib", "sol",
     ["cornets", "cornet à pistons", "cnt.", "crt.", "cornetto", "Kornett", "corneta"]),
    ("Bugle", "cuivres", "sib", "sol",
     ["bugles", "flugelhorn", "flügelhorn", "flugel", "flicorno soprano", "fliscorno", "fliscornio", "flgh."]),
    ("Trompette", "cuivres", "sib", "sol",
     ["trompettes", "trp.", "tpt.", "tp.", "trumpet", "trumpets", "tromba", "trombe", "Trompete", "Trompeten",
      "trompeta", "trompetas"]),
    ("Cor", "cuivres", "fa", "sol",
     ["cors", "cor d'harmonie", "horn", "horns", "french horn", "hn.", "corno", "corni", "Waldhorn", "trompa",
      "trompas"]),
    ("Saxhorn alto", "cuivres", "mib", "sol",
     ["mellophone", "mello", "alto horn", "Althorn", "tenor horn", "flicorno contralto", "trompa alto"]),
    ("Trombone", "cuivres", "ut", "fa",
     ["trombones", "trb.", "tbn.", "trbn.", "tromb.", "pos.", "Posaune", "Posaunen", "trombón", "trombone tenore"]),
    ("Trombone basse", "cuivres", "ut", "fa",
     ["bass trombone", "b. tbn.", "btbn.", "trombone basso", "Bassposaune", "trombón bajo", "trb. basse"]),
    ("Baryton", "cuivres", "sib", "sol",
     ["barytons", "saxhorn baryton", "baritone", "baritones", "baritone horn", "Bariton", "Baritonhorn",
      "Tenorhorn", "flicorno baritono", "bar."]),
    ("Euphonium", "cuivres", "ut", "fa",
     ["euphoniums", "euph.", "eupho.", "Euphonion", "flicorno basso", "bombardino", "saxhorn basse", "saxhorns basses"]),
    ("Tuba", "cuivres", "ut", "fa",
     ["tubas", "tba.", "bass tuba", "Basstuba", "Tuben", "sousaphone", "hélicon", "helicon", "bombardon",
      "tuba basse", "tuba contrebasse", "contrabass tuba", "Kontrabasstuba"]),
    # Percussions
    ("Timbales", "percussions", "ut", "fa",
     ["timb.", "timp.", "timpani", "timpano", "kettledrums", "Pauken", "Pk.", "timbal"]),
    ("Caisse claire", "percussions", "", "percussion",
     ["c.c.", "cc", "snare drum", "snare", "s.d.", "sd", "tamburo", "rullante", "kleine Trommel", "kl. tr.",
      "redoblante", "caja"]),
    ("Grosse caisse", "percussions", "", "percussion",
     ["g.c.", "gc", "bass drum", "b.d.", "bd", "gran cassa", "große Trommel", "gr. tr.", "bombo"]),
    ("Cymbales", "percussions", "", "percussion",
     ["cymb.", "cym.", "cymbals", "piatti", "Becken", "platillos", "crash cymbals", "cymbale suspendue",
      "suspended cymbal"]),
    ("Triangle", "percussions", "", "percussion",
     ["trgl.", "triangolo", "Triangel", "triángulo"]),
    ("Tambourin", "percussions", "", "percussion",
     ["tambour de basque", "tambourine", "tamb.", "tamburello", "tamburino", "Schellentrommel", "pandereta"]),
    ("Batterie", "percussions", "", "percussion",
     ["drums", "drum set", "drumset", "drum kit", "kit", "dr.", "Schlagzeug", "batteria", "batería", "drs."]),
    ("Percussions", "percussions", "", "percussion",
     ["percussion", "perc.", "percs", "Schlagwerk", "percussioni", "percusión", "percusiones",
      "auxiliary percussion", "aux. perc."]),
    ("Percussions latines", "percussions", "", "percussion",
     ["congas", "conga", "bongos", "bongo", "latin percussion", "timbales latines", "güiro", "maracas"]),
    ("Glockenspiel", "percussions", "ut", "sol",
     ["glock.", "glk.", "jeu de timbres", "campanelli", "carillon", "lyre", "bells", "orchestra bells"]),
    ("Xylophone", "percussions", "ut", "sol",
     ["xylo.", "xyl.", "xilofono", "Xylophon", "xilófono"]),
    ("Vibraphone", "percussions", "ut", "sol",
     ["vibes", "vib.", "vibrafono", "Vibraphon", "vibráfono"]),
    ("Marimba", "percussions", "ut", "sol",
     ["marimbaphone", "mrb.", "Marimbaphon"]),
    ("Cloches tubulaires", "percussions", "ut", "sol",
     ["cloches", "tubular bells", "chimes", "campane", "campane tubolari", "Röhrenglocken", "campanas tubulares"]),
    # Claviers
    ("Piano", "claviers", "ut", "sol",
     ["pno.", "pf.", "pianoforte", "Klavier", "piano acoustique", "acoustic piano", "grand piano"]),
    ("Clavier", "claviers", "ut", "sol",
     ["claviers", "keyboard", "keyboards", "keys", "kbd.", "synthé", "synthétiseur", "synth", "synthesizer",
      "Synthesizer", "tastiera", "tastiere", "teclado", "teclados"]),
    ("Piano électrique", "claviers", "ut", "sol",
     ["electric piano", "e-piano", "rhodes", "fender rhodes", "wurlitzer", "piano elettrico", "piano eléctrico"]),
    ("Orgue", "claviers", "ut", "sol",
     ["organ", "orgue hammond", "hammond", "hammond organ", "organo", "Orgel", "órgano", "org.", "B3"]),
    ("Accordéon", "claviers", "ut", "sol",
     ["accordion", "Akkordeon", "fisarmonica", "acordeón", "acc.", "accordéon chromatique"]),
    # Cordes
    ("Harpe", "cordes", "ut", "sol",
     ["harp", "arpa", "Harfe", "hp.", "hrp."]),
    ("Violon", "cordes", "ut", "sol",
     ["violons", "vln.", "vl.", "vn.", "vni", "violin", "violins", "violino", "violini", "Violine", "Geige",
      "violín", "violines"]),
    ("Alto (cordes)", "cordes", "ut", "ut3",
     ["violon alto", "viola", "violas", "vla.", "va.", "Bratsche", "viole"]),
    ("Violoncelle", "cordes", "ut", "fa",
     ["violoncelles", "vc.", "vlc.", "vcl.", "cello", "cellos", "violoncello", "violoncelli", "Violoncello",
      "chelo", "violonchelo"]),
    ("Contrebasse", "cordes", "ut", "fa",
     ["contrebasses", "contrebasse à cordes", "cb.", "double bass", "contrabass", "contrabbasso", "Kontrabass",
      "contrabajo", "upright bass", "string bass", "acoustic bass", "db."]),
    ("Mandoline", "cordes", "ut", "sol",
     ["mandolin", "mandolino", "Mandoline", "mandolina", "mand."]),
    # Rythmique
    ("Guitare", "rythmique", "ut", "sol",
     ["guitares", "gtr.", "gt.", "guit.", "git.", "guitar", "guitars", "chitarra", "Gitarre", "guitarra",
      "guitare électrique", "electric guitar", "E-Gitarre", "guitare acoustique", "acoustic guitar",
      "guitare rythmique", "rhythm guitar", "guitare solo", "lead guitar", "guitare folk"]),
    ("Guitare basse", "rythmique", "ut", "fa",
     ["basse", "basses", "basse électrique", "bass guitar", "electric bass", "e-bass", "E-Bass", "bass",
      "Bassgitarre", "basso", "basso elettrico", "bajo", "bajo eléctrico", "el. bass", "bass gtr."]),
    ("Banjo", "rythmique", "ut", "sol",
     ["bjo.", "banjo ténor", "tenor banjo"]),
    ("Ukulélé", "rythmique", "ut", "sol",
     ["ukulele", "uke"]),
    # Voix
    ("Chant", "voix", "ut", "sol",
     ["voix", "chanteur", "chanteuse", "voix lead", "vocals", "vocal", "voice", "lead vocal", "lead vocals",
      "vox", "Gesang", "Stimme", "voce", "canto", "voz"]),
    ("Chœurs", "voix", "ut", "sol",
     ["choeur", "chœur", "choristes", "backing vocals", "background vocals", "bvs", "backing", "coro", "cori",
      "Chor", "coros"]),
    ("Soprano", "voix", "ut", "sol",
     ["sopranos", "Sopran", "soprani"]),
    ("Mezzo-soprano", "voix", "ut", "sol",
     ["mezzo", "Mezzosopran"]),
    ("Contralto", "voix", "ut", "sol",
     ["contraltos", "Alt (Stimme)", "contralti"]),
    # Autres
    ("Harmonica", "autre", "ut", "sol",
     ["Mundharmonika", "armonica a bocca", "armónica", "blues harp"]),
]


def synonymes_normalises(nom, bruts):
    formes = {normaliser(nom)} | {normaliser(brut) for brut in bruts}
    return sorted(forme for forme in formes if forme)


def remplir(apps, schema_editor):
    Compteur = apps.get_model("bibliotheque", "Compteur")
    Reglage = apps.get_model("bibliotheque", "Reglage")
    Instrument = apps.get_model("bibliotheque", "Instrument")

    compteur, _ = Compteur.objects.get_or_create(id=1, defaults={"valeur": 0})
    maintenant = timezone.now()
    for rang, (nom, famille, transposition, cle, bruts) in enumerate(INSTRUMENTS, start=1):
        if Instrument.objects.filter(nom=nom, supprime=False).exists():
            continue
        compteur.valeur += 1
        Instrument.objects.create(
            nom=nom,
            famille=famille,
            transposition_defaut=transposition,
            cle_defaut=cle,
            synonymes=synonymes_normalises(nom, bruts),
            ordre=rang * 10,
            actif=True,
            revision=compteur.valeur,
            modifie_le_contenu=maintenant,
        )
    compteur.save()

    reglages = {
        "plus_ancienne_revision_conservee": 0,
        "epoque": str(uuid.uuid4()),  # tirée à l'installation, remplacée par chaque restauration (§6.5)
        "seuil_validation_masse": 0.9,
        "version_app_minimale": 0,
    }
    for cle, valeur in reglages.items():
        Reglage.objects.get_or_create(cle=cle, defaults={"valeur": valeur})


class Migration(migrations.Migration):
    dependencies = [
        ("bibliotheque", "0002_liens_import_appareil"),
    ]

    operations = [
        migrations.RunPython(remplir, migrations.RunPython.noop),
    ]
