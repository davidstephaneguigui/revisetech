"""The prompts the designer copies into an AI assistant.

Each prompt is written once here: the guide pages read it, and the
library page lists it. The text stays in the code; a database model and
an editor will come later.
"""

PROMPTS = [
    {
        "key": "sequence",
        "title": "Séquence complète",
        "target": "Une séquence entière avec ses séances et activités, à créer",
        "objectives": (
            "Partir d'un support et produire une séquence complète — séances, "
            "phases et activités comprises — au format d'un seul fichier JSON."
        ),
        "text": (
            "À partir du support pédagogique joint ou collé, produis la séquence "
            "Revisetech complète, conforme au schéma JSON fourni. Le fichier doit "
            "contenir la séquence, toutes ses séances, leurs phases et les "
            "activités : ne renvoie jamais un plan seul.\n\n"
            "Dans sequence, donne un titre à la séquence et reprends les objectifs, "
            "les modalités et les mots-clés lorsque le support permet de les "
            "déterminer.\n\n"
            "Dans sessions, organise les séances dans l’ordre du support. Pour "
            "chaque séance, donne un titre précis dans name, formule dans objective "
            "ce que les élèves sauront faire à la fin, choisis session_type parmi "
            "COURSE, TD, TP et PROJECT, et renseigne is_movable et is_postponable. "
            "Chaque séance doit comporter au moins une activité rattachée à une de "
            "ses phases : une séance sans activité apparaît vide pour les élèves.\n\n"
            "Dans phases, décris les temps de travail dans l’ordre : name, "
            "instructions (ce que font l’enseignant et les élèves), duration_minutes "
            "si elle est raisonnablement estimable, objective si utile, et activity "
            "lorsqu’une activité est proposée.\n\n"
            "Pour chaque activité, indique type (COURSE, EXERCISE, TP, QUIZ ou "
            "WHITEBOARD), title, nature (LEARNING pour un cours, PRACTICE pour un "
            "exercice, un quiz ou un TP), modalities si nécessaire, context (très "
            "courte phrase pour contextualiser l’exercice ou le quiz), et "
            "is_movable, is_postponable, is_deletable (vrai par défaut).\n\n"
            "Pour un cours (COURSE), rédige des pages structurées dans pages plutôt "
            "qu’un long content. Chaque page doit tenir sur une vue de smartphone : "
            "environ 350 à 450 caractères et 2 à 3 blocs courts, avec un title "
            "facultatif. Les blocs ont un type : heading ou paragraph (avec text), "
            "list (avec items), table (avec columns et rows, et title facultatif) ou "
            "callout (avec text, title et tone parmi primary, info, success, "
            "warning). Utilise **gras**, *italique* et ==surlignage== dans les "
            "textes. Le rendu crée un retour à la ligne après chaque signe = : "
            "place les égalités dans des formules courtes. Mets les définitions, "
            "méthodes, rappels, points d’attention et synthèses « À retenir » dans "
            "des encadrés callout colorés.\n\n"
            "Pour un quiz (QUIZ), fournis questions. Chaque question a un text et, "
            "selon question_type : CHOICE par défaut (choices avec is_correct, une "
            "seule bonne réponse), ORDER_WORDS (words dans le bon ordre), FILL_BLANK "
            "(des ___ dans text et answers dans l’ordre), POSITION_SLOTS (positions "
            "avec label et answer : une case dédiée par chiffre ou position pour les "
            "conversions et la numération de position ; label donne le rang ou le "
            "poids de la case, answer le chiffre ou la lettre attendu) ou WRITTEN "
            "(réponse écrite avec expected_answer et keywords). Ajoute input_mode "
            "avec la valeur numeric pour les saisies numériques. Pour chaque "
            "question, renseigne notion (notion courte évaluée, utilisée dans le "
            "bilan) et correction (courte phrase expliquant la bonne réponse en cas "
            "d’erreur ou de question passée).\n\n"
            "Pour un exercice, un TP ou un tableau blanc (EXERCISE, TP, WHITEBOARD), "
            "rédige content avec l’énoncé, la consigne ou le protocole.\n\n"
            "Utilise schema_version avec la valeur 1. Renvoie uniquement l’objet JSON "
            "complet conforme au schéma joint, sans balises Markdown."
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
            "À partir du support pédagogique joint ou collé, propose les "
            "séances à ajouter à la séquence Revisetech existante, "
            "conformément au schéma JSON fourni.\n\n"
            "Liste dans sessions les séances dans l’ordre prévu, sans répéter "
            "celles déjà présentes dans la séquence. Respecte le découpage du "
            "support lorsqu’il existe ; sinon, propose un découpage cohérent. "
            "Pour chaque séance, donne un titre précis dans name, formule dans "
            "objective ce que les élèves sauront faire à la fin de la séance, "
            "et choisis le type le plus pertinent dans session_type parmi "
            "COURSE, TD, TP et PROJECT. Reste au niveau du plan : le "
            "déroulé et les activités seront détaillés dans un deuxième temps.\n\n"
            "Utilise schema_version avec la valeur 1. Renvoie uniquement "
            "l’objet JSON conforme au schéma joint, sans balises Markdown."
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
            "Ajoute une durée indicative si elle est raisonnablement estimable. "
            "La séance doit comporter au moins une activité rattachée à une phase : "
            "une séance sans activité apparaît vide pour les élèves.\n"
            "Lorsqu’une activité est utile dans Revisetech, rédige son texte, "
            "son énoncé, son protocole ou ses questions de quiz (choix, "
            "questions « mots dans l’ordre » avec ORDER_WORDS et la liste words "
            "dans le bon ordre, texte à trous avec FILL_BLANK, des ___ dans text "
            "et la liste answers dans l’ordre, ou positions réservées avec "
            "POSITION_SLOTS, une case par position avec label (rang ou poids) "
            "et answer (chiffre ou lettre attendu) dans l’ordre des cases, ou "
            "réponse écrite avec WRITTEN, expected_answer et "
            "keywords) ; pour un tableau blanc, décris la consigne dans "
            "content. Ajoute context pour une très courte phrase de contexte et "
            "input_mode à numeric pour les saisies numériques. Renseigne aussi pour "
            "chaque question notion (notion courte évaluée) et correction (courte "
            "phrase de correction). Pour un cours, "
            "rédige des pages structurées dans pages : chaque page tient sur une "
            "vue de smartphone (environ 350 à 450 caractères, 2 à 3 blocs courts) "
            "et contient des blocs heading ou paragraph (avec text), list (avec "
            "items), table (avec columns et rows) ou callout (avec text, title et "
            "tone parmi primary, info, success, warning). Utilise **gras**, "
            "*italique* et ==surlignage== dans les textes et place les synthèses "
            "« À retenir » dans des encadrés colorés. Le rendu crée un retour à la "
            "ligne après chaque signe = : place les égalités dans des formules "
            "courtes. Pour une mise en commun orale, les consignes dans instructions "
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
            "Rédiger une activité — cours, exercice, TP, quiz ou tableau blanc — "
            "à partir d’un document modifiable."
        ),
        "text": (
            "Rédige une activité Revisetech à partir du document pédagogique joint.\n\n"
            "Respecte le type, le défi et la difficulté demandés lorsqu’ils sont "
            "précisés dans la demande ; sinon, choisis le type et le titre les plus "
            "adaptés au document. Rédige le contenu directement utilisable par les "
            "élèves : leçon, énoncé, consignes ou protocole. Pour un cours "
            "(type COURSE), rédige des pages structurées dans pages : chaque page "
            "tient sur une vue de smartphone (environ 350 à 450 caractères, 2 à 3 "
            "blocs courts) et contient des blocs heading ou paragraph (avec text), "
            "list (avec items), table (avec columns et rows) ou callout (avec text, "
            "title et tone parmi primary, info, success, warning). Utilise **gras**, "
            "*italique* et ==surlignage== dans les textes et place les synthèses "
            "« À retenir » dans des encadrés colorés. Le rendu crée un retour à la "
            "ligne après chaque signe = : place les égalités dans des formules "
            "courtes. Ajoute une très courte phrase "
            "de contexte dans context pour un exercice ou un quiz. Pour un quiz, "
            "rédige les questions et leurs choix, avec une seule bonne "
            "réponse par question ; tu peux aussi produire des questions « mots "
            "dans l’ordre » avec question_type ORDER_WORDS et la liste words "
            "dans le bon ordre, des questions « texte à trous » avec "
            "question_type FILL_BLANK, des ___ dans text et la liste answers "
            "dans l’ordre, ou des questions « positions réservées » avec "
            "question_type POSITION_SLOTS et la liste positions (une case par "
            "position : label du rang ou du poids, answer du chiffre ou de la "
            "lettre) dans l’ordre des emplacements, ou une question « réponse écrite » avec "
            "question_type WRITTEN, expected_answer et keywords. Ajoute input_mode "
            "avec la valeur numeric pour les saisies numériques. Pour chaque "
            "question, renseigne notion (notion courte évaluée) et correction "
            "(courte phrase de correction affichée en cas d’erreur ou de question "
            "passée). Pour un tableau blanc (type WHITEBOARD), "
            "décris dans content la consigne ou l’activité à réaliser, sans "
            "questions.\n\n"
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
