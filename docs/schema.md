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
    note for Suggestion "ActivityProposal imbriquée ici : Django ne l'enregistre pas, aucune table."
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