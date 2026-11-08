# Journal des versions

## V3.1 — hébergement tout-Vercel
- Backend adapté à Vercel (Python/Flask « zero config » via `index.py`/`wsgi.py`, Python 3.12) : pas de pool de connexions persistant (adapté au pooler Neon), limite de requête alignée sur les 4,5 Mo de Vercel, photos réduites automatiquement par le navigateur avant envoi.
- Limiteur de tentatives de connexion stocké en base (efficace même avec plusieurs instances) ; adresse IP réelle lue depuis `X-Forwarded-For`.
- Sauvegarde/archive via l'application : message explicite si le fichier dépasse 4,5 Mo (limite de réponse de Vercel) ; nouvelle commande `flask verify-backup` ; la sauvegarde complète se fait alors en ligne de commande depuis le PC.
- `requirements.txt` allégé (pytest déplacé dans `requirements-dev.txt`). Tests : 45.

## V3
- **Enregistrer le versement d'un membre** : nouvelle page **Versements** (menu), bouton « + Enregistrer un versement » sur la fiche du membre et formulaire dans chaque caisse. On cherche le membre par nom, prénom ou numéro, on choisit la caisse (le reste à verser s'affiche), le montant (bouton « Solder »), la date et l'heure du versement, le mode de paiement et la référence. Un reçu PDF est disponible pour chaque versement.
- **Date et heure précises** : chaque versement a sa date/heure de versement (modifiable, jamais dans le futur) **et** sa date/heure/utilisateur d'enregistrement (à la seconde). Historique détaillé filtrable par caisse et par période ; exports Excel/CSV et rapports complétés.
- **Caisses par secteur** : à la création d'une caisse, choisir « Les secteurs : chaque secteur verse sa contribution ». Pour chaque secteur : montant attendu facultatif (par période × nombre de périodes, ou total fixé, ou total propre au secteur), contributions enregistrées **par semaine ou par mois** (période automatique selon la date, ou choisie), personne ayant remis l'argent, tableau « objectif cumulé / versé / écart » par période, annulation avec motif, suppression administrateur, reçu PDF. Les contributions comptent dans les totaux, le tableau de bord, les rapports PDF, les exports et les sauvegardes. Une caisse par secteur commune (hommes et femmes) est réservée à l'administrateur ; une caisse réservée aux hommes (ou aux femmes) peut être gérée par le comptable correspondant.
- Base : migration `0c57b417a0ab` (2 tables, 1 colonne). Tests : 40.

## V2
- **Suppression définitive (administrateur uniquement)** : d'un membre **inactif** (confirmation par saisie du numéro + motif ; effacement de ses versements, échéances, cartes et photo ; instantané complet conservé dans le journal d'audit ; numéro jamais réattribué) et de pièces : versement, dépense, justificatif, retrait, justification de retrait (motif obligatoire, instantané dans l'audit).
- **Cotisations au rythme du membre** : nouveau mode de caisse « Rythme libre ». Chaque membre a un **total attendu** (montant par période × nombre de périodes, ou total fixé, ou total propre au membre) et verse quand il peut. Pas d'impayé tant que la période n'est pas terminée ; calendrier hebdomadaire/mensuel affiché seulement comme repère indicatif (objectif cumulé, écart). L'ancien mode « Échéances fixes » est conservé. La configuration d'une caisse peut être modifiée tant qu'aucun versement n'existe.
- **Cartes recto-verso** : recto = logo de l'association ; verso = photo, nom, numéro, secteur, catégorie, adhésion, téléphone, statut, coordonnées et zone signature/cachet. Les anciennes cartes sont régénérées au nouveau modèle au prochain téléchargement (l'ancienne reste archivée).
- **Modification d'un membre** : bouton « Modifier les informations » sur la fiche (nom, prénom, téléphone, sexe, secteur, adhésion, notes), carte régénérée automatiquement. Changement de catégorie refusé si le membre participe à une caisse réservée à l'autre catégorie.
- Sélection de tous les membres pour le téléchargement des cartes ; contrôle d'accès aux justificatifs et cartes par identifiant.
- Base : migration `a740b6a909e1` (3 colonnes ajoutées, aucune donnée modifiée). Tests : 32 (clés étrangères SQLite activées pour détecter les erreurs d'ordre de suppression).

## V1
Version initiale (phases 1 à 6).
