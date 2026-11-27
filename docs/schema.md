# Schéma de la base

Vue de classes des vingt-deux tables, au 27/11/2026, commit `a94b1b5`.
Elle dit qui dépend de qui ; la vue physique — colonnes, types, index —
fera l'objet d'une seconde partie.

## Vue d'ensemble

```mermaid
classDiagram
    namespace auth {
        class User {
            +string username
            +bool is_staff
            +bool is_superuser
        }
        class Group {
            +string name
        }
    }

    namespace accounts {
        class StudentActivation {
            +string code_hash
            +datetime expires_at
        }
    }

    namespace pedagogy {
        class Matiere {
            +string name
            +string color_hex
        }
        class Chapter {
            +string name
            +string status
        }
        class Sequence {
            +string name
            +string status
            +bool needs_second_review
            +bool has_unreviewed_changes
            +datetime submitted_at
            +datetime validated_at
            +datetime archived_at
            +string archive_reason
        }
        class PlannedSession {
            +int order
            +string name
            +string session_type
        }
        class Session {
            +int order
            +string name
            +string session_type
            +string status
            +bool is_essential
            +bool is_validated
            +datetime validated_at
        }
        class Activity {
            +string title
            +string activity_type
            +string status
            +bool is_local
            +text content
            +url external_url
        }
        class SessionActivity {
            +bool is_validated
            +datetime validated_at
        }
        class SessionPhase {
            +int order
            +string name
            +int duration_minutes
        }
        class Question {
            +int order
            +text text
        }
        class Choice {
            +string text
            +bool is_correct
        }
    }

    namespace classroom {
        class Classe {
            +string name
            +string level
            +string specialty
            +string code_invitation
        }
        class SessionCompletion {
            +bool is_included
            +bool is_completed
            +int order
        }
        class ActivitySelection {
            +bool is_used
            +int order
        }
        class Suggestion {
            +text message
            +bool is_read
            +datetime created_at
        }
    }

    namespace authoring {
        class ActivityProposal {
            +string status
            +datetime created_at
        }
        class SequenceCollaboration {
            +string status
            +datetime created_at
            +datetime decided_at
        }
    }

    namespace learning {
        class Result {
            +int score
            +int max_score
            +datetime date_attempt
        }
        class Badge {
            +datetime date_obtained
        }
    }

    namespace regulation {
        class ReviewAction {
            +string action_type
            +string reason
            +text comment
            +datetime created_at
        }
    }

    User "1" --> "*" Group : groupes
    User "1" --> "0..1" StudentActivation
    User "1" --> "*" Matiere : crée
    Matiere "1" --> "*" Chapter
    Chapter "1" --> "*" Sequence
    Sequence "0..1" --> "*" Sequence : variantes
    Sequence "1" --> "*" PlannedSession
    Sequence "1" --> "*" Session
    Sequence "1" --> "*" SequenceCollaboration
    User "1" --> "*" SequenceCollaboration : demandeur
    User "0..1" --> "*" SequenceCollaboration : décide
    Session "1" --> "*" SessionActivity
    Activity "1" --> "*" SessionActivity
    Session "1" --> "*" SessionPhase
    Activity "0..1" --> "*" SessionPhase
    Activity "1" --> "*" Question
    Question "1" --> "*" Choice
    User "1" --> "*" Classe : principal
    Classe "*" --> "*" User : élèves
    Classe "*" --> "*" Sequence : programme
    Matiere "*" --> "*" Classe : classes
    Classe "1" --> "*" SessionCompletion
    Session "1" --> "*" SessionCompletion
    Classe "1" --> "*" ActivitySelection
    Activity "1" --> "*" ActivitySelection
    Classe "1" --> "*" Activity : locales
    User "1" --> "*" Suggestion : émet
    User "1" --> "*" Suggestion : reçoit
    Activity "1" --> "*" Suggestion
    Activity "1" --> "*" ActivityProposal
    User "1" --> "*" ActivityProposal : propose
    User "1" --> "*" Result
    Activity "1" --> "*" Result
    User "1" --> "*" Badge
    Sequence "1" --> "*" Badge
    Sequence "1" --> "*" ReviewAction
    User "0..1" --> "*" ReviewAction : auteur
    User "0..1" --> "*" Sequence : crée
    User "0..1" --> "*" Sequence : premier avis
    User "0..1" --> "*" Session : valide
    User "0..1" --> "*" SessionActivity : valide
    User "0..1" --> "*" Activity : crée
    note for Suggestion "ActivityProposal imbriquée ici : Django l'enregistre, table classroom_activityproposal, 0 ligne."
```

## Légende

- Chaque table porte une clé primaire `id` implicite, omise du dessin.
- `<<contexte>>` servira aux planches : une classe reprise d'une vue à
  l'autre y sera grisée, pour ne pas être confondue avec une classe propre
  à la vue.
- Deux échelles de statut cohabitent : `Sequence.status` a quatre valeurs
  (`SequenceStatus`) ; `Chapter.status`, `Session.status` et
  `Activity.status` en ont dix (`STATUS_CHOICES`). C'est la dette du
  lot 8, et `Activity.status` n'a plus aucun lecteur en production.
- Contraintes d'unicité :
  - `PlannedSession` : `(sequence, order)`
  - `Session` : `(sequence, order)`
  - `SessionPhase` : `(session, order)`
  - `SessionActivity` : `(session, activity)`
  - `SessionCompletion` : `(classe, session)`
  - `ActivitySelection` : `(classe, activity)`
  - `Badge` : `(student, sequence)`
  - `SequenceCollaboration` : `(sequence, user)`
  - `Classe.code_invitation` : unique
- Les listes de champs sont sélectives : elles portent les attributs qui
  décident du comportement. `Activity.file_upload` n'y figure pas ; la vue
  physique compte toutes les colonnes.


## Les six planches

Chaque planche est un point de vue : une classe y est sujet une seule fois,
et grisée partout ailleurs.

### Planche 1 — Le programme

La matière contient des chapitres, le chapitre contient des séquences, et une
séquence peut être une variante d'une autre.

```mermaid
classDiagram
    class Matiere {
        +string name
        +string color_hex
    }
    class Chapter {
        +string name
        +string status
    }
    class Sequence {
        +string name
        +string status
        +bool needs_second_review
        +bool has_unreviewed_changes
    }
    class User {
        <<contexte>>
        +string username
    }
    class Classe {
        <<contexte>>
        +string name
    }

    User "1" --> "*" Matiere : crée
    Matiere "1" --> "*" Chapter
    Chapter "1" --> "*" Sequence
    Sequence "0..1" --> "*" Sequence : variantes
    User "0..1" --> "*" Sequence : crée
    User "0..1" --> "*" Sequence : premier avis
    Classe "*" --> "*" Sequence : programme
    Matiere "*" --> "*" Classe : classes

    style User fill:#ececec,stroke:#999,color:#555
    style Classe fill:#ececec,stroke:#999,color:#555
```

### Planche 2 — Le déroulé

Le plan d'une séquence, les séances qui en découlent, et les phases qui
découpent une séance.

```mermaid
classDiagram
    class PlannedSession {
        +int order
        +string name
        +string session_type
    }
    class Session {
        +int order
        +string name
        +string session_type
        +string status
        +bool is_essential
        +bool is_validated
    }
    class SessionPhase {
        +int order
        +string name
        +int duration_minutes
    }
    class Sequence {
        <<contexte>>
        +string name
    }
    class Activity {
        <<contexte>>
        +string title
    }
    class User {
        <<contexte>>
        +string username
    }

    Sequence "1" --> "*" PlannedSession
    Sequence "1" --> "*" Session
    Session "1" --> "*" SessionPhase
    Activity "0..1" --> "*" SessionPhase
    User "0..1" --> "*" Session : valide

    style Sequence fill:#ececec,stroke:#999,color:#555
    style Activity fill:#ececec,stroke:#999,color:#555
    style User fill:#ececec,stroke:#999,color:#555
```

### Planche 3 — L'activité

L'activité est le contenu réutilisable ; `SessionActivity` la place dans une
séance, `SessionPhase` la place dans un moment. Un quiz porte des questions,
qui portent des choix.

```mermaid
classDiagram
    class Activity {
        +string title
        +string activity_type
        +bool is_local
        +text content
        +url external_url
    }
    class SessionActivity {
        +bool is_validated
        +datetime validated_at
    }
    class Question {
        +int order
        +text text
    }
    class Choice {
        +string text
        +bool is_correct
    }
    class Session {
        <<contexte>>
        +string name
    }
    class User {
        <<contexte>>
        +string username
    }
    class Classe {
        <<contexte>>
        +string name
    }

    Session "1" --> "*" SessionActivity
    Activity "1" --> "*" SessionActivity
    Activity "1" --> "*" Question
    Question "1" --> "*" Choice
    Classe "1" --> "*" Activity : locales
    User "0..1" --> "*" Activity : crée
    User "0..1" --> "*" SessionActivity : valide

    style Session fill:#ececec,stroke:#999,color:#555
    style User fill:#ececec,stroke:#999,color:#555
    style Classe fill:#ececec,stroke:#999,color:#555
```

### Planche 4 — La classe et les comptes

Le groupe d'élèves, son professeur principal, l'activation des comptes, et les
deux tables qui disent où en est chaque classe : séances faites, activités
retenues.

```mermaid
classDiagram
    class User {
        +string username
        +bool is_staff
        +bool is_superuser
    }
    class Group {
        +string name
    }
    class StudentActivation {
        +string code_hash
        +datetime expires_at
    }
    class Classe {
        +string name
        +string level
        +string specialty
        +string code_invitation
    }
    class SessionCompletion {
        +bool is_included
        +bool is_completed
        +int order
    }
    class ActivitySelection {
        +bool is_used
        +int order
    }
    class Session {
        <<contexte>>
        +string name
    }
    class Activity {
        <<contexte>>
        +string title
    }

    User "1" --> "*" Group : groupes
    User "1" --> "0..1" StudentActivation
    User "1" --> "*" Classe : principal
    Classe "*" --> "*" User : élèves
    Classe "1" --> "*" SessionCompletion
    Session "1" --> "*" SessionCompletion
    Classe "1" --> "*" ActivitySelection
    Activity "1" --> "*" ActivitySelection

    style Session fill:#ececec,stroke:#999,color:#555
    style Activity fill:#ececec,stroke:#999,color:#555
```

### Planche 5 — La collaboration et la régulation

Les quatre traces du travail à plusieurs : une demande de collaboration sur une
séquence, une proposition d'activité, une suggestion d'un professeur à un
élève, et une action de régulation.

```mermaid
classDiagram
    class SequenceCollaboration {
        +string status
        +datetime created_at
        +datetime decided_at
    }
    class ActivityProposal {
        +string status
        +datetime created_at
    }
    class Suggestion {
        +text message
        +bool is_read
        +datetime created_at
    }
    class ReviewAction {
        +string action_type
        +string reason
        +text comment
        +datetime created_at
    }
    class User {
        <<contexte>>
        +string username
    }
    class Sequence {
        <<contexte>>
        +string name
    }
    class Activity {
        <<contexte>>
        +string title
    }

    Sequence "1" --> "*" SequenceCollaboration
    User "1" --> "*" SequenceCollaboration : demandeur
    User "0..1" --> "*" SequenceCollaboration : décide
    Activity "1" --> "*" ActivityProposal
    User "1" --> "*" ActivityProposal : propose
    User "1" --> "*" Suggestion : émet
    User "1" --> "*" Suggestion : reçoit
    Activity "1" --> "*" Suggestion
    Sequence "1" --> "*" ReviewAction
    User "0..1" --> "*" ReviewAction : auteur

    style User fill:#ececec,stroke:#999,color:#555
    style Sequence fill:#ececec,stroke:#999,color:#555
    style Activity fill:#ececec,stroke:#999,color:#555
```

### Planche 6 — Le suivi

Deux tables seulement, et c'est voulu : le résultat d'un élève sur une
activité, et le badge obtenu sur une séquence.

```mermaid
classDiagram
    class Result {
        +int score
        +int max_score
        +datetime date_attempt
    }
    class Badge {
        +datetime date_obtained
    }
    class User {
        <<contexte>>
        +string username
    }
    class Activity {
        <<contexte>>
        +string title
    }
    class Sequence {
        <<contexte>>
        +string name
    }

    User "1" --> "*" Result
    Activity "1" --> "*" Result
    User "1" --> "*" Badge
    Sequence "1" --> "*" Badge

    style User fill:#ececec,stroke:#999,color:#555
    style Activity fill:#ececec,stroke:#999,color:#555
    style Sequence fill:#ececec,stroke:#999,color:#555
```

## Vue physique

Relevée le 27/11/2026 sur la base PostgreSQL de développement. Trois preuves
qu'elle est à jour : `inspectdb` rend 34 tables, `makemigrations --check`
répond `No changes detected`, `migrate --check` sort à 0.

### Les tables des modèles

| Table | Modèle | Colonnes | FK | Unique |
|---|---|---|---|---|
| accounts_studentactivation | StudentActivation | 4 | 1 | 1 |
| accounts_user | User | 11 | 0 | 1 |
| auth_group | Group | 2 | 0 | 1 |
| authoring_activityproposal | ActivityProposal | 5 | 2 | 0 |
| authoring_sequencecollaboration | SequenceCollaboration | 7 | 3 | 1 |
| classroom_activityselection | ActivitySelection | 5 | 2 | 1 |
| classroom_classe | Classe | 6 | 1 | 1 |
| classroom_sessioncompletion | SessionCompletion | 7 | 2 | 1 |
| classroom_suggestion | Suggestion | 7 | 3 | 0 |
| learning_badge | Badge | 4 | 2 | 1 |
| learning_result | Result | 6 | 2 | 0 |
| pedagogy_activity | Activity | 10 | 2 | 0 |
| pedagogy_chapter | Chapter | 4 | 1 | 0 |
| pedagogy_choice | Choice | 4 | 1 | 0 |
| pedagogy_matiere | Matiere | 4 | 1 | 0 |
| pedagogy_plannedsession | PlannedSession | 6 | 1 | 1 |
| pedagogy_question | Question | 4 | 1 | 0 |
| pedagogy_sequence | Sequence | 19 | 4 | 0 |
| pedagogy_session | Session | 11 | 2 | 1 |
| pedagogy_sessionactivity | SessionActivity | 6 | 3 | 1 |
| pedagogy_sessionphase | SessionPhase | 8 | 2 | 1 |
| regulation_reviewaction | ReviewAction | 7 | 2 | 0 |

Total : 147 colonnes, 38 clés étrangères.

### Les jointures

| Table | Association |
|---|---|
| accounts_user_groups | `User.groups` |
| accounts_user_user_permissions | `User.user_permissions` (auth) |
| auth_group_permissions | `Group.permissions` (auth) |
| classroom_classe_students | `Classe.students` |
| classroom_classe_sequences | `Classe.sequences` |
| pedagogy_matiere_classes | `Matiere.classes` — 0 ligne, morte |

`auth_permission` (4 colonnes, 1 FK) complète `Group` sans figurer au
diagramme.

### La vingt-troisième table

`classroom_activityproposal` porte un modèle **enregistré** sous le nom
`classroom.ActivityProposal`, déclaré à l'intérieur de la classe
`Suggestion` (`apps/classroom/models.py`, ligne 94). Il est donc invisible à
l'import — `from apps.classroom.models import ActivityProposal` échoue — mais
Django l'enregistre, et la migration `classroom/0006` lui a créé sa table.
Zéro ligne, aucun lecteur : un mort qui pèse une table.

### L'égalité de contrôle

Quarante-deux associations = trente-huit colonnes de clé étrangère + quatre
tables de jointure. `Activity.sessions` passe par `SessionActivity` : elle ne
compte ni colonne ni table supplémentaire. Les deux jointures restantes,
`user_user_permissions` et `group_permissions`, appartiennent à `auth`.

### Les artefacts à traiter au J2

| Objet | Nature | Poids | Geste |
|---|---|---|---|
| `pedagogy_matiere_classes` | jointure morte | 1 table, 0 ligne | `RemoveField` de `Matiere.classes` |
| `pedagogy_activity.status` | colonne figée à `DRAFT` | 1 colonne, 9 lignes, 2 lectures | `RemoveField` + gabarit |
| `Suggestion.ActivityProposal` | modèle invisible | 1 table, 0 ligne | supprimer la classe, puis `DeleteModel` |

## Ce que le code lit

Relevé le 27/11/2026, hors migrations et hors tests. « Lecteur » : une
comparaison, un filtre ou un affichage. « Écrivain » : une affectation.

| Objet | Lecteurs py | Gabarits | Écrivains | Verdict |
|---|---|---|---|---|
| `Sequence.status` | 22 | 6 fichiers | 2 | vivant |
| `Chapter.status` | 1 | 0 | 1 | vivant |
| `ActivityProposal.status` | 4 | 0 | 2 | vivant |
| `Session.status` | 2 | 1 | 0 | figé |
| `Activity.status` | 0 | 2 | 0 | figé |
| `Matiere.classes` | 0 | 0 | 0 | mort |
| `Suggestion.ActivityProposal` | 0 | 0 | 0 | mort |

Un champ **figé** n'est pas un champ mort : il est lu, mais personne ne
l'écrit, donc sa valeur ne quitte jamais son défaut. `Session.status` et
`Activity.status` valent `DRAFT` depuis leur création. Les deux lecteurs de
`Session.status` (`authoring/views/sessions.py:307`,
`authoring/views/sequences.py:274`) comparent donc à une constante : la
condition est toujours vraie. Le gabarit `manage_sequence.html:197` affiche
un badge qui ne changera jamais ; `manage_session.html:71` fait de même pour
`Activity.status`.

L'audit se fait **par nom de champ**, jamais par nom de variable :
`proposal.status` ne trouve rien, alors que
`ActivityProposal.objects.filter(status='PENDING')` est lu quatre fois.

### Ce que le J2 peut faire

| Geste | Objets | Coût |
|---|---|---|
| supprimer | `Matiere.classes`, `Suggestion.ActivityProposal` | nul : 0 ligne, 0 lecteur |
| simplifier | `Session.status`, `Activity.status` | deux conditions toujours vraies et deux badges à retirer |
| garder | `Sequence.status`, `Chapter.status`, `ActivityProposal.status` | vivants |

## Les candidats

| Candidat | Preuve | Risque |
|---|---|---|
| Une seule échelle de statut | `SequenceStatus` a 4 valeurs ; `STATUS_CHOICES` en propose 10, dont deux seulement sont atteignables (`DRAFT`, `PUBLISHED`) | faible |
| Une base abstraite pour `PlannedSession` et `Session` | mêmes colonnes à `status` près (6 et 11 colonnes) | moyen |
| Un seul récit de l'auteur | `creator`, `first_regulator`, `validated_by` d'un côté, `SequenceCollaboration` de l'autre | élevé |

Deux fusions sont **interdites** :

- `SessionCompletion` et `ActivitySelection` ne mesurent pas la même chose :
  la séance faite pour la classe, l'activité retenue pour la classe.
- `SessionPhase.activity` et `SessionActivity` ne répondent pas à la même
  question : où l'activité se place dans la séance, et quelles activités la
  séance contient.