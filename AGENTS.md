# Revisetech

## Structure
Deux applications partagent une seule base Django :

- **Atelier** (`/`, `/designer/`, `/regulation/`) : gabarits Django rendus côté
  serveur, Bootstrap, pour les enseignants, les concepteurs et les régulateurs.
- **Arena** (`/eleve/`) : SPA React pour les élèves, montée sur `#arena-root`
  et empaquetée par django-vite.

## Commandes

### Serveurs
Lancer les commandes backend depuis `backend/`, sinon `load_dotenv()` ne trouve
pas `backend/.env`. Un environnement Linux provisionné existe dans
`backend/.venv` ; le `.venv` à la racine est un environnement Windows.

```bash
cd backend && ./.venv/bin/python manage.py migrate
cd backend && ./.venv/bin/python manage.py runserver
cd frontend && npm run dev
```

`./servers.sh` démarre les deux, s'il existe localement (il est ignoré par Git).

### Logs
`misc/logs/` est ignoré par Git. Ses scripts locaux vivent dans `logs/scripts/` :
`journal.sh` crée ou reprend le journal du jour en copiant `squelette.tex`,
`compile.sh` compile le plus récent, `clean.sh` supprime les fichiers
intermédiaires. Le préambule commun est `base.tex` ; un journal ne contient que
ses métadonnées, `\input{base.tex}`, son corps et `\end{document}`. Le chemin
court fonctionne parce que `compile.sh` ajoute `misc/logs/scripts` à `TEXINPUTS` :
ne pas compter les `..`, leur nombre change avec la profondeur du dossier de
semaine. `journal.sh` accepte une date `AAAA-MM-JJ` ; sans argument, il applique
une bascule à 5 h, pour qu'une session commencée la veille garde sa date.

Quand on demande un journal, le contenu fourni commence à
`\introsection{Synthèse de la période}` et s'arrête avant `\end{document}` :
`journal.sh` a déjà écrit les métadonnées, l'input et la page de titre.

### Tests

Toujours `--settings=config.settings_test`, et toujours restreindre la découverte
à `apps` :

```bash
cd backend && ./.venv/bin/python manage.py test apps --settings=config.settings_test
cd backend && ./.venv/bin/python manage.py test \
  apps.learning.tests.QuizScoringTests.test_all_correct_answers_give_the_full_score \
  --settings=config.settings_test
```

**Ne jamais lancer `manage.py test` sans argument** : `backend/test_deepseek.py`
et `backend/test_deepseek_stream.py` correspondent au motif `test*.py` de Django
et appellent la vraie API DeepSeek à l'import.

`apps/testing.py` crée une dizaine d'utilisateurs par test, mais
`config/settings_test.py` remplace PBKDF2 par MD5 : le coût par test tombe à
quelques millisecondes et un run est dominé par le démarrage de Django et le
rejeu des migrations. Pendant l'itération, ne lancer que l'application ou le
module modifié.

### Lint et build

Aucune intégration continue, aucun pre-commit, aucun test ni vérificateur de
types côté frontend n'est configuré.

```bash
cd backend && ./.venv/bin/ruff check .   # règles I et F seulement, 100 colonnes
cd frontend && npm run lint              # oxlint
cd frontend && npm run build             # écrit frontend/dist/manifest.json
```

## Pièges de mise en place

- `.env` est lu depuis le répertoire courant du processus : `manage.py` doit
  tourner depuis `backend/`. Il fournit les `DB_*` de la base PostgreSQL par
  défaut ; la mention SQLite du README est périmée.
- `requirements.txt` omet `psycopg`, requis par le moteur PostgreSQL de
  `settings.py`. Il est installé dans `backend/.venv`, mais un
  `pip install -r requirements.txt` propre ne démarre pas le projet.
- `ai_services/services.py` lit `settings.DEEPSEEK_API_KEY`, que `settings.py`
  ne définit jamais. Les points d'entrée d'IA échouent tant que ce réglage n'est
  pas branché.
- `DJANGO_VITE` utilise `dev_mode = DEBUG` : en développement, les pages Django
  chargent leurs assets depuis le serveur Vite. Lancer `npm run dev` même pour
  les pages Django.
- Ignorés par Git mais présents localement : `.env`, `misc/`,
  `servers.sh`, `frontend/dist/`. Ne pas les ajouter aux commits.

## Architecture

### Découpage

Le projet Django est `backend/config`. Les applications métier vivent dans
`backend/apps/<nom>` et s'importent `apps.<nom>` (par exemple `apps.pedagogy`).

### Rôles

Les rôles sont des Groupes Django aux noms français exacts : `Élève`,
`Enseignant`, `Concepteur`, `Régulateur`, `Administrateur`. Ne jamais les
renommer.

Il n'y a plus d'héritage : `get_user_roles` (`apps/accounts/decorators.py`)
renvoie les groupes réellement stockés. Un compte cumule les groupes de son rôle
à la création (`ROLE_DEFAULTS`, `default_roles`) : un régulateur est concepteur
parce que son compte porte le groupe `Concepteur`, pas parce qu'un dictionnaire
le déduit. Retirer un groupe retire le droit.

Toujours passer par `role_required` / `is_teacher` / `is_designer` /
`is_regulator`, jamais par `user.groups.filter(...)` : c'est le seul endroit où
un rôle se lit. Un superutilisateur n'a que les groupes stockés, comme tout
autre compte : son compte doit porter les rôles dont il a besoin. Le groupe
`Administrateur` porte toutes les permissions, resynchronisées après chaque
migration (`apps/accounts/apps.py`), et ce rôle pose `is_staff`, ce qui ouvre
`/admin/`. 

Les comptes se créent dans `/admin/` : le formulaire d'ajout demande un rôle
unique et attribue les groupes correspondants. La fiche de modification garde
les cases à cocher, pour les exceptions.

### Cycle de vie d'une séquence

Quatre états (`SequenceStatus`, `apps/pedagogy/models.py`) : `EN_COURS`,
`SOUMISE`, `VALIDEE`, `ARCHIVEE`. Les huit transitions autorisées sont
centralisées dans `TRANSITIONS` (`apps/regulation/workflow.py`) :

| Action | De | Vers | Rôle requis |
|---|---|---|---|
| `submit_content` | EN_COURS | SOUMISE | Concepteur |
| `cancel_submission` | SOUMISE | EN_COURS | Concepteur |
| `request_second_review` | SOUMISE | SOUMISE | Régulateur |
| `validate_content` | SOUMISE | VALIDEE | Régulateur |
| `reject_content` | SOUMISE | ARCHIVEE | Régulateur |
| `invalidate_content` | VALIDEE | EN_COURS | Régulateur |
| `abandon` | VALIDEE | ARCHIVEE | Régulateur |
| `auto_archive` | SOUMISE | ARCHIVEE | aucun (`None`) |

Toujours passer par `workflow.apply(sequence, action, user, comment="",
reason="OTHER")`, jamais par une affectation directe de `sequence.status`.
`apply()` vérifie le rôle et l'état de départ, met à jour la séquence, rafraîchit
le statut du chapitre et écrit une ligne `ReviewAction`.

Chaque état atteint porte son horodatage : `SOUMISE` → `submitted_at`,
`VALIDEE` → `validated_at`, `ARCHIVEE` → `archived_at` ; ceux des états quittés
sont effacés. Une transition qui ne change pas d'état (`request_second_review`)
ne touche à aucune date.

Un rejet archive la séquence : pour retravailler, on forke. Il n'y a plus
d'étape de publication ; valider une séquence la rend prescriptible.

`refresh_chapter_status()` rend un chapitre visible (`PUBLISHED`) dès qu'une de
ses séquences est `VALIDEE`, et le repasse en `DRAFT` sinon.

`Chapter`, `Session` et `Activity` conservent l'ancienne liste de dix statuts
jusqu'au lot 8 : ne pas mélanger les deux échelles dans une même requête.

### Visibilité des élèves

Double verrou dans `apps/classroom/utils.py` : la séquence doit être affectée à
la classe de l'élève, et chaque séance ou activité doit être retenue
(`SessionCompletion.is_included=True`, `ActivitySelection.is_used=True`). Une
séquence `SOUMISE` n'est visible que des classes dont l'enseignant principal en
est le créateur.

Depuis le lot 8, la séance doit aussi être `is_validated` et le lien
`SessionActivity` validé : `Session.status` et `Activity.status` ne décident
plus de la visibilité côté élève.

### API élève

Les routes sont sous `/eleve/api/...` (`apps/learning/urls.py`), avec
authentification par session et sérialiseurs DRF dans
`apps/learning/serializers.py`.

### Tests applicatifs

Les tests étendent `apps.testing.RevisetechTestCase`. Utiliser ses fabriques
(`make_sequence`, `make_session`, `make_quiz`, `make_published_quiz`,
`submit`) plutôt que de construire les objets à la main.

### Frontend

`frontend/src/main.jsx` monte la SPA sur `#arena-root`, ainsi que `QuizPlayer` et
`SlideViewer` dans des racines présentes sur les pages rendues par Django.
`frontend/src/app/ArenaApp.jsx` porte le `BrowserRouter basename="/eleve"`. Les
données initiales de l'élève passent par le script JSON `#student-hub-data`.

## Conventions

Les textes d'interface, les noms de groupes de rôles et les libellés des choix
de modèle sont en français : les conserver.

### Modifications demandées

Chaque modification de code est annoncée par un verbe, un chemin et un
numéro de ligne :

- **SUPPRIMER** : le bloc est retiré, rien ne le remplace ;
- **REMPLACER** : le bloc actuel et le bloc final sont donnés tous les deux ;
- **AJOUTER** : le point d'insertion est nommé et le texte final est donné.

Un extrait sans verbe est ambigu : il ne dit pas s'il faut le retirer, le
déplacer ou le remplacer. Ne jamais le laisser seul.

Quand plusieurs lignes sont identiques, l'ancrage se fait par le contexte
— classe, champ voisin — et pas par le seul numéro de ligne.

Avant de retirer un champ, l'audit compte aussi les tests et l'admin : ce
sont eux qui cassent à la suppression, pas la production.

### Sessions de travail

Une session traite **un seul item du plan**, jamais un lot. Son périmètre
est écrit au départ : ce qui entre, ce qui n'entre pas. Ce qui n'entre pas
est reporté, pas traité « tant qu'on y est ».

Une session se termine par un commit — ou deux si la règle du schéma
l'exige, code puis document. Son dernier message est une **clôture**, au
format fixe :

```text
Fait    : hash, contenu du commit
Vérifié : tests, tables, greps, migrations
Reste   : ce qui est reporté, et pourquoi
Suivant : titre de la session suivante, périmètre, décision
```

Après la clôture, la session est finie : aucune commande, aucune nouvelle
étape, même s'il reste du temps. Un item qui dépasse l'heure se découpe
**avant** de commencer, pas en route.


## En chantier

Le cycle de vie est en cours de refonte ; le journal est dans
`misc/logs/weeks/week-2026-48/`. Écarts connus, à ne pas corriger au passage :

- `archive_drafts` déclenche `auto_archive` sur les séquences `SOUMISE` dont la
  date de référence (`submitted_at`, à défaut `created_at`) dépasse 90 jours.
  Le préavis J-7 puis J-24h prévu par le journal n'existe pas encore.
- `fork_sequence` (`apps/pedagogy/services.py`) copie les séances, le plan
  prévisionnel (`PlannedSession`) et les `SessionPhase` ; les activités globales
  sont référencées, les activités locales écartées.
- Le bouton « Reprendre en variante » n'existe que sur la page de la séquence
  d'origine, réservée à son créateur : `create_variant` accepte tout
  concepteur, mais les autres n'ont aucun point d'entrée. Cela viendra avec la
  page « Séquences validées » (point 7 du backlog).
- Cloner une activité non validée reste possible (`add_existing_activity`) :
  c'est un test en échec attendu dans `apps/classroom/tests.py`.
- L'onglet `?status=PUBLISHED` du tableau de bord concepteur est un alias de
  `VALIDEE` (`authoring/views/dashboard.py`), et la carte « Publiées » de
  l'accueil pointe dessus. Les deux partent ensemble, avec la refonte de
  l'espace concepteur.
- L'aperçu de l'espace élève est livré pour les élèves d'une classe que le
  compte dirige : `student_home` sert un sélecteur, l'élève choisi vit en
  session (`apps/learning/preview.py`), et toute écriture est refusée en
  aperçu. Le troisième cas reste à faire : un compte sans classe — conseiller
  pédagogique, inspecteur — doit voir un élève fictif et tout le référentiel
  validé.

