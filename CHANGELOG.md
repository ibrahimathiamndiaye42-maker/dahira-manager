# Journal des versions

## V4.2 — correctif des téléchargements de rapports + totaux par secteur
- **Téléchargement des PDF en production** : le serveur n'exposait pas l'en-tête `Content-Disposition` au navigateur (site et API sur deux domaines Vercel). Le navigateur ne pouvait pas lire le nom du fichier, qui devenait « document » sans extension et ne s'ouvrait pas. Corrigé des deux côtés : le serveur expose l'en-tête (CORS) et l'application donne un nom correct (`document.pdf`, `.zip`, `.csv`, `.xlsx`) si jamais l'en-tête est illisible. Cela concerne tous les téléchargements (rapports, reçus, cartes, exports, sauvegardes).
- **Rapport d'une caisse individuelle** (ex. caisse des hommes) : nouveau tableau **« Total par secteur »** (nombre de membres, attendu, versé, reste, taux, avec ligne TOTAL), placé avant la liste des membres, désormais regroupés par secteur. Avec un secteur choisi, le tableau ne montre que ce secteur.
- **PDF robustes** : un « & », « < » ou « > » dans un nom de membre, de secteur, un motif ou un nom de caisse ne fait plus échouer la génération (erreur 500).
- **Recherche de membre (cause principale)** : taper un nom complet (« Prénom Nom » ou « Nom Prénom ») ne donnait aucun résultat, car chaque mot était cherché séparément dans le nom, le prénom ou le numéro. La recherche exige désormais que **tous les mots** saisis soient trouvés, dans n'importe quel ordre, sans tenir compte des majuscules ni des accents (« ibrahima diallo » trouve « Ibrâhima Diallo »). Valable partout : membres, versements, rapports. Le contrôle d'accès par catégorie (comptable hommes / femmes) est inchangé.
- **Relevé individuel : recherche de membre** (page Rapports) : la recherche lit désormais la vraie valeur du champ (elle ratait des saisies au clavier mobile ou à la dictée), attend la fin de la frappe, indique « Tapez au moins 2 caractères », « Recherche… », « N membre(s) trouvé(s) » ou « Aucun membre trouvé », affiche les erreurs, et sélectionne d'office le membre quand il n'y a qu'un résultat.
- Aucune migration : la base n'est pas modifiée. Tests : 64.

## V4.1 — relevés par secteur et historique de versements d'un membre
- **Dépenses par secteur** : à l'enregistrement d'une dépense d'une caisse par secteur, champ facultatif « Secteur concerné » (sans secteur = dépense générale de la caisse). Le secteur doit faire partie de la caisse. Colonne « Secteur », filtre par secteur et total dans l'onglet Dépenses ; colonne Secteur dans l'export Excel/CSV des dépenses.
- **Relevé d'un secteur** (onglet Secteurs, clic sur le secteur) : situation (attendu, versé, reliquat), dépenses du secteur, **solde du secteur (versé − dépenses)**, historique période par période (mois par mois pour une caisse mensuelle), contributions datées avec **cumul versé et reste à verser après chaque contribution**, dépenses du secteur. Bouton « Relevé PDF du secteur ». Les colonnes Dépenses et Solde n'apparaissent que pour les utilisateurs autorisés à voir les dépenses de la caisse.
- **PDF « Rapport par secteur »** complété : synthèse du secteur, tableau mois par mois (objectif cumulé, versé, cumul, écart), contributions avec cumul et reste, dépenses du secteur avec total.
- **Filtre par secteur** et **total** dans l'onglet « Contributions des secteurs ».
- **Historique des versements d'un membre** : recherche par nom, prénom ou numéro dans *Versements > Historique détaillé*, avec total des versements valides affichés. Quand la recherche ne trouve qu'un membre : total versé par caisse et bouton « Relevé PDF (avec reliquat) ».
- **Fiche membre** : en ouvrant une caisse, total versé, reliquat, puis tableau chronologique (date, montant, mode, **cumul versé, reste à verser**) avant le détail par échéance.
- **PDF « Relevé individuel »** : synthèse (objectif, total versé depuis le début, reliquat, taux) puis historique chronologique avec cumul, puis détail par échéance.
- PDF : un titre de section n'est plus laissé seul en bas de page.
- Base : migration `9a41c6e2b5d7` (1 colonne facultative ajoutée à `expenses`, aucune donnée modifiée). Tests : 58.

## V4 — signature du membre sur la carte + application installable
- **Signature du membre en image** : sur la fiche (*Importer la signature* / *Remplacer* / *Retirer*) et à la création du membre. On importe une photo ou un scan de la signature (JPG/PNG, encre foncée sur papier blanc) : le fond clair est supprimé automatiquement, l'image est recadrée sur le tracé puis imprimée dans un cadre « Signature du titulaire » au verso de la carte. Sans signature importée, le cadre reste vide pour signer à la main. La carte est régénérée automatiquement (l'ancienne reste dans l'historique).
- **Verso de carte revu** (modèle 3) : cadre de signature bien visible en bas à droite, statut sur la ligne du numéro, coordonnées de l'association sur une seule ligne en bas. Les anciennes cartes sont régénérées au nouveau modèle au prochain téléchargement.
- **Installer l'application** (PWA) : bouton « Installer l'application » dans le menu et sur la page de connexion. Android/PC (Chrome, Edge) : installation en un clic ; iPhone/iPad : explication « Partager > Sur l'écran d'accueil ». L'application s'ouvre ensuite dans sa propre fenêtre, avec son icône. Les données (API) ne sont jamais mises en cache ni stockées hors ligne.
- Suppression définitive d'un membre : la signature est effacée avec le reste. Contrôle d'accès : une signature n'est visible que par les utilisateurs autorisés à voir ce membre.
- Base : migration `7d2f9c41a8b3` (1 colonne ajoutée à `members`, aucune donnée modifiée). Tests : 52.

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
