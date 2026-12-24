# Politique d'usage de l'IA

## Objet et principes

Cette politique encadre l'usage de l'intelligence artificielle dans
Revisetech. Elle s'applique aux concepteurs, aux enseignants et à
l'établissement qui exploite la plateforme.

L'usage de l'IA repose sur quatre principes :

- transparence sur les données envoyées à un fournisseur d'IA ;
- minimisation : n'envoyer que les informations nécessaires au service demandé ;
- relecture humaine : un contenu généré reste un brouillon soumis à vérification ;
- aucune décision administrative concernant un élève n'est prise par une IA.

## Fournisseur

Revisetech peut recourir à DeepSeek ou tout autre modèle qui pourra être
déployé en interne (modèle local ou autre modèle). DeepSeek est une API
externe située hors de l'Union européenne.

La clé est lue dans `DEEPSEEK_API_KEY` et n'est jamais écrite dans le dépôt.
Les réglages `DEEPSEEK_BASE_URL` et `DEEPSEEK_MODEL` permettent de changer de
point d'accès ou de modèle sans toucher au code. Un contrôle minimal est
disponible depuis `backend/` :

```bash
./.venv/bin/python manage.py ai_check
```

## Génération de contenus

Les concepteurs et les enseignants peuvent générer une séquence, des séances,
un déroulé de séance ou une activité à partir d'un document modifiable
(`.docx`, `.pptx`, `.tex` ou `.xml`).

- Le document est envoyé au fournisseur d'IA. Il ne doit contenir aucune
  donnée personnelle d'élève.
- Un avertissement visible dans l'interface rappelle que le document part
  hors de l'Union européenne et qu'il ne doit contenir aucune donnée
  personnelle d'élève.
- La génération est désactivée par défaut (`AI_GENERATION_ENABLED=False`).
- Les contenus produits sont créés en brouillon et restent soumis à la
  relecture et à la validation humaines.
- La méthode avancée par prompt et schéma JSON reste disponible ; elle relève
  des mêmes règles de relecture.

## Correction écrite

La correction écrite envoie au fournisseur d'IA :

- le texte de la question ;
- la réponse attendue ;
- les mots-clés attendus ;
- la réponse rédigée par l'élève.

Le code n'envoie ni nom, ni prénom, ni identifiant, ni adresse e-mail de
l'élève. La réponse de l'élève peut toutefois contenir des données
personnelles si elle en saisit.

La correction écrite est désactivée par défaut
(`AI_WRITTEN_GRADING_ENABLED=False`). Elle ne doit pas être activée tant que :

- l'avis du délégué à la protection des données n'a pas été obtenu ;
- les élèves et leurs familles n'ont pas été informés de l'usage de ce
  traitement ;
- les conditions de transfert hors de l'Union européenne et la durée de
  conservation n'ont pas été vérifiées par l'établissement.

Consignes aux enseignants :

- ne pas saisir de nom, prénom ou donnée personnelle d'élève dans les
  questions, les réponses attendues ou les mots-clés ;
- n'utiliser la correction écrite que lorsque le service est nécessaire ;
- garder la responsabilité pédagogique de la note proposée par le modèle.

Le code limite la taille des réponses et le rythme des corrections écrites.
Le score et le retour de correction sont enregistrés avec le résultat de
l'élève.

## Sécurité et exploitation

- La clé d'API reste dans `backend/.env`, non versionné, et n'est jamais
  exposée dans le dépôt.
- En production, la plateforme doit être servie en HTTPS.
- En cas de doute ou d'incident : désactiver les drapeaux d'IA, changer la
  clé et suivre la procédure de l'établissement.
- Le passage à un modèle déployé en interne devra être précédé d'une
  vérification de sa licence, de son hébergement et des données qu'il reçoit.

## Mise à jour

Rédigée le 24 décembre 2026. À réviser après l'avis du délégué à la
protection des données ou lors du déploiement d'un modèle local.