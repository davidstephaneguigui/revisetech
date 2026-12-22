"""The prompts the designer copies into an AI assistant.

Each prompt is written once here: the guide pages read it, and the
library page lists it. The text stays in the code; a database model and
an editor will come later.
"""

PROMPTS = [
    {
        "key": "sequence",
        "title": "Plan de séquence",
        "target": "Une séquence entière, à créer",
        "objectives": (
            "Partir d'un support et produire le plan d'une séquence, "
            "séances comprises, au format du schéma."
        ),
        "text": (
            "À partir du support pédagogique joint ou collé, produis le plan "
            "d’une séquence Revisetech conforme au schéma JSON fourni.\n\n"
            "Donne un titre à la séquence. Reprends les objectifs, les modalités "
            "et les mots-clés lorsque le support permet de les déterminer.\n\n"
            "Dans planned_sessions, organise les séances dans l’ordre du support. "
            "Donne un titre à chaque séance. Indique son objectif et son type "
            "si le support permet de les établir. Si le support ne découpe pas "
            "le cours en séances, propose un découpage cohérent.\n\n"
            "Utilise schema_version avec la valeur 1. Renvoie uniquement "
            "l’objet JSON conforme au schéma, sans balises Markdown."
        ),
    },
    {
        "key": "sessions",
        "title": "Plan des séances",
        "target": "Une séquence existante",
        "objectives": (
            "Découper un support en séances et les ajouter à une séquence, "
            "sans toucher au plan déjà écrit."
        ),
        "text": (
            "Transforme le support pédagogique joint en un plan de séquence "
            "Revisetech. Appuie-toi sur les notions, les exemples et les "
            "objectifs du support.\n\n"
            "Dans name, donne un titre précis. Dans objectives, indique "
            "ce que les élèves sauront faire à la fin de la séquence. "
            "Dans modalities, explique brièvement comment les séances "
            "s’enchaînent et précise le niveau ou les prérequis s’ils sont "
            "connus. Dans tags, propose des mots-clés séparés par des virgules.\n\n"
            "Dans planned_sessions, liste les séances dans l’ordre prévu. "
            "Respecte le découpage du support lorsqu’il existe. Pour chaque "
            "séance, donne un titre, formule un objectif propre à cette séance "
            "et choisis le type le plus pertinent parmi les valeurs du schéma. "
            "Reste au niveau du plan général : le déroulé et les activités "
            "seront détaillés dans un deuxième temps.\n\n"
            "Utilise schema_version avec la valeur 1. Renvoie uniquement "
            "un objet JSON conforme au schéma joint, sans balises Markdown."
        ),
    },
    {
        "key": "session_detail",
        "title": "Déroulé de séance",
        "target": "Une séance existante",
        "objectives": (
            "Décrire les temps d'une séance et les activités qui s'y "
            "déroulent, au format du schéma."
        ),
        "text": (
            "Prépare le déroulé de la séance « {name} » à partir "
            "du support joint. Objectif : {objective}.\n"
            "Dans phases, décris les temps de travail dans l’ordre. "
            "Pour chacun, indique ce que font l’enseignant et les élèves. "
            "Ajoute une durée indicative si elle est raisonnablement estimable.\n"
            "Lorsqu’une activité est utile dans Revisetech, rédige son texte, "
            "son énoncé, son protocole ou ses questions de quiz. "
            "Pour une mise en commun orale, les consignes dans instructions "
            "peuvent suffire.\n"
            "Renvoie uniquement un objet JSON conforme au schéma joint, "
            "avec schema_version égal à 1."
        ),
    },

    {
        "key": "activity",
        "title": "Activité",
        "target": "Une activité seule",
        "objectives": (
            "Rédiger une activité — cours, exercice, TP, quiz ou évaluation — "
            "à partir d’un document modifiable."
        ),
        "text": (
            "Rédige une activité Revisetech à partir du document pédagogique joint.\n\n"
            "Respecte le type, le défi et la difficulté demandés lorsqu’ils sont "
            "précisés dans la demande ; sinon, choisis le type et le titre les plus "
            "adaptés au document. Rédige le contenu directement utilisable par les "
            "élèves : leçon, énoncé, consignes ou protocole. Pour un quiz ou une "
            "évaluation, rédige les questions et leurs choix, avec une seule bonne "
            "réponse par question.\n\n"
            "Si l’activité est un défi, attribue-lui une difficulté de 1 à 3 étoiles "
            "(1 : découverte, 2 : dans le périmètre du cours, 3 : défi transversal de "
            "clôture) et formule l’objectif du défi ; sinon, ne renseigne pas de "
            "difficulté.\n\n"
            "Utilise schema_version avec la valeur 1. Renvoie uniquement l’objet "
            "JSON conforme au schéma joint, sans balises Markdown."
        ),
    },
]


def prompt(key):
    """Return the definition of one prompt."""
    return next(item for item in PROMPTS if item["key"] == key)


def prompt_text(key, **context):
    """Return the text of a prompt, filling its context when it has one."""
    text = prompt(key)["text"]
    return text.format(**context) if context else text