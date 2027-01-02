# Revisetech

## Structure

Deux applications partagent une seule base Django :

- **Atelier** (`/teacher/`, `/designer/`, `/regulation/`) : gabarits Django rendus côté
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

### Lint et build

```bash
cd backend && ./.venv/bin/ruff check .   # règles I et F seulement, 100 colonnes
cd frontend && npm run lint              # oxlint
cd frontend && npm run build             # écrit frontend/dist/manifest.json
```


### Tests

Toujours `--settings=config.settings_test`, et toujours restreindre la découverte à `apps` :
(et toujours, toujours, toujours mettre le chemin de commande de tests en absolu)

```bash
cd backend && ./.venv/bin/python manage.py test apps --settings=config.settings_test
cd backend && ./.venv/bin/python manage.py test \
  apps.learning.tests.QuizScoringTests.test_all_correct_answers_give_the_full_score --settings=config.settings_test
```

`config/settings_test.py` remplace PostgreSQL par SQLite en mémoire et PBKDF2 par
MD5 : la suite tourne sur n'importe quel poste et les utilisateurs fabriqués par
`apps/testing.py` coûtent des millisecondes. Pendant l'itération, ne lancer que
l'application ou le module modifié.

### Logs

`misc/logs/` est ignoré par Git. Ses scripts locaux vivent dans
`misc/logs/scripts/` : `journal.sh` crée ou reprend le journal du jour en
copiant `squelette.tex`, `compile.sh` compile le plus récent, `clean.sh`
supprime les fichiers intermédiaires. Le préambule commun est `base.tex` ; un
journal ne contient que ses métadonnées, `\input{base.tex}`, son corps et
`\end{document}`. Le chemin court fonctionne parce que `compile.sh` ajoute
`misc/logs/scripts` à `TEXINPUTS` : ne pas compter les `..`, leur nombre change
avec la profondeur du dossier de semaine. `journal.sh` accepte une date
`AAAA-MM-JJ` ; sans argument, il applique une bascule à 5 h, pour qu'une session
commencée la veille garde sa date.

Quand on demande un journal, le contenu fourni commence à
`\introsection{Synthèse de la période}` et s'arrête avant `\end{document}` :
`journal.sh` a déjà écrit les métadonnées, l'input et la page de titre.


## Pièges de mise en place

- `.env` est lu depuis le répertoire courant du processus : `manage.py` doit
  tourner depuis `backend/`. Il fournit `SECRET_KEY` (obligatoire, `settings.py`
  lève une erreur s'il manque), `DEBUG` (faux par défaut), les `DB_*` de la
  base PostgreSQL, les réglages IA (`DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`,
  `DEEPSEEK_MODEL`, `AI_WRITTEN_GRADING_ENABLED`, `AI_GENERATION_ENABLED`) et les options de
  déploiement (`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`).
- `ALLOWED_HOSTS` autorise `127.0.0.1` et `localhost` par défaut. Pour un accès
  par un autre nom ou depuis le réseau, renseigner `DJANGO_ALLOWED_HOSTS`
  (liste séparée par des virgules) ; les origines CSRF se règlent de la même
  façon avec `DJANGO_CSRF_TRUSTED_ORIGINS`.
- `ai_services/services.py` lit `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL` et
  `DEEPSEEK_MODEL`, définis dans `settings.py`. La correction écrite reste
  fermée par défaut (`AI_WRITTEN_GRADING_ENABLED=False`) et la génération
  directe aussi (`AI_GENERATION_ENABLED=False`) ; la méthode avancée
  (prompt, schéma, import JSON) reste disponible dans les pages « Schéma et
  prompt ». La commande `manage.py ai_check` vérifie le fournisseur sans
  exposer la clé.
- `DJANGO_VITE` utilise `dev_mode = DEBUG` : en développement, les pages Django
  chargent leurs assets depuis le serveur Vite. Lancer `npm run dev` même pour
  les pages Django.
- Ignorés par Git mais présents localement : `.env`, `misc/`, `servers.sh`,
  `frontend/dist/`. Ne pas les ajouter aux commits.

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

Quatre états (`SequenceStatus`, `apps/pedagogy/models.py`) : `DRAFT`,
`SUBMITTED`, `VALIDATED`, `ARCHIVED`. Les huit transitions autorisées sont
centralisées dans `TRANSITIONS` (`apps/regulation/workflow.py`) :

| Action | De | Vers | Rôle requis |
|---|---|---|---|
| `submit_content` | DRAFT | SUBMITTED | Concepteur |
| `cancel_submission` | SUBMITTED | DRAFT | Concepteur |
| `request_second_review` | SUBMITTED | SUBMITTED | Régulateur |
| `validate_content` | SUBMITTED | VALIDATED | Régulateur |
| `reject_content` | SUBMITTED | ARCHIVED | Régulateur |
| `invalidate_content` | VALIDATED | DRAFT | Régulateur |
| `abandon` | VALIDATED | ARCHIVED | Régulateur |
| `auto_archive` | SUBMITTED | ARCHIVED | aucun (`None`) |


Toujours passer par `workflow.apply(sequence, action, user, comment="",
reason="OTHER")`, jamais par une affectation directe de `sequence.status`.
`apply()` vérifie le rôle et l'état de départ, met à jour le statut, les
horodatages et le motif d'archivage, puis écrit une ligne `ReviewAction`. Aucun
statut de chapitre, de séance ou d'activité ne suit la séquence : ces modèles
n'en ont plus.

Chaque état atteint porte son horodatage : `SUBMITTED` → `submitted_at`,
`VALIDATED` → `validated_at`, `ARCHIVED` → `archived_at` ; ceux des états quittés
sont effacés. Une transition qui ne change pas d'état (`request_second_review`)
ne touche à aucune date.

Un rejet archive la séquence : pour retravailler, on forke. Il n'y a plus
d'étape de publication ; valider une séquence la rend prescriptible.


### Visibilité des élèves

Une séquence n'est visible que si elle est affectée à une classe de l'élève
(`can_student_access_sequence`, `apps/classroom/utils.py`) : `VALIDATED` pour
tous, `SUBMITTED` seulement si l'enseignant principal de la classe en est le
créateur.

Une activité n'est accessible que si elle est sélectionnée pour la classe
(`ActivitySelection.is_used=True`) ou locale à la classe, que sa séquence est
accessible et que la séance est retenue
(`SessionCompletion.is_included=True`). Hors prévisualisation d'une séquence
`SUBMITTED`, la séance doit aussi être `is_validated` et le lien
`SessionActivity` validé.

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

Quand on livre du code, donner les fonctions et les blocs **un par un**, prêts à
coller à la main : fichier, fonction ou passage remplacé, texte complet du bloc.
Pas de script Python de patch global ni de réécriture massée : c'est gourmand
en tokens et cela cache ce qui change. Un bloc à la fois, on teste, puis on passe
au suivant.

Pas non plus de passage en Build, c'est toujours l'utilisateur qui doit coder, pas l'IA.

Avant de retirer un champ, compter les tests et l'admin : ce sont eux qui
cassent, pas la production.

Quand on donne des numéros de ligne pour un copier-coller, recalculer les
numéros après chaque ajout ou suppression : on sait combien de lignes on ajoute
et combien on en retire, donc les indications suivantes doivent en tenir compte.

## Livraison

Une branche par correctif ou fonctionnalité, commitée et poussée avec sa pull
request. Les pull requests peuvent rester ouvertes et être fusionnées plus
tard, une fois la CI verte.

Le déploiement en production sur l'EC2 est regroupé : une seule fois par jour,
en fin de journée, après fusion des pull requests du jour et synchronisation
`main` → `deploy` → `rebuild`. Ne pas déployer chaque correctif isolément.
Tant qu'un correctif n'est pas déployé, ne pas le présenter comme en ligne.

## Sessions

Une session traite **un seul item du plan**, jamais un lot. Son périmètre est
écrit au départ : ce qui entre, ce qui n'entre pas. Ce qui n'entre pas est
reporté, pas traité « tant qu'on y est ».


Son dernier message est une clôture, au format fixe. Les lignes de
continuation s'alignent sous la valeur de leur rubrique, jamais en colonne 1 :

```text
Fait    : hash, contenu du commit
          suite du contenu
Vérifié : tests, tables, greps, migrations
Reste   : ce qui est reporté, et pourquoi
Suivant : titre de la session suivante, périmètre,
          décision
```

Après la clôture, la session est finie : aucune commande, aucune nouvelle
étape, même s'il reste du temps. Un item qui dépasse l'heure se découpe
**avant** de commencer, pas en cours de route.