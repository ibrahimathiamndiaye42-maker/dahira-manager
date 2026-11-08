# Guide de maintenance et de sauvegarde

## Routine recommandée
- **Chaque semaine** : vérifier la page *Sauvegardes* (dernier résultat « Réussi ») et l'onglet *Actions* de GitHub (sauvegarde quotidienne verte).
- **Chaque mois** : télécharger l'archive mensuelle **et** un zip de sauvegarde complète ; les copier sur 2 supports (ex. clé USB + disque/cloud personnel). Les PDF ne remplacent jamais la sauvegarde complète.
- **Chaque trimestre** : **test de restauration** (ci-dessous). Une sauvegarde jamais restaurée n'est pas considérée comme fiable.

## Que contient la sauvegarde zip ?
Toutes les tables (membres, caisses, échéances, paiements, dépenses, retraits, audit, utilisateurs avec mots de passe hachés, paramètres) **et** les fichiers (photos, logo, justificatifs, cartes) puisqu'ils sont stockés en base. Un `manifest.json` contient les empreintes SHA-256 ; le bouton *Vérifier un fichier* détecte toute corruption.

## Restaurer (base VIDE obligatoire)
```powershell
cd backend ; .\.venv\Scripts\Activate.ps1 ; $env:FLASK_APP="wsgi.py"
$env:DATABASE_URL="<chaîne de la NOUVELLE base vide>"
flask db upgrade
flask restore-backup C:\chemin\SAUVEGARDE_DAHIRA_xxx.zip --confirm
```
La commande refuse si une table contient déjà des données. Ensuite : connexion, comparaison du tableau de bord avec celui d'origine, ouverture d'une carte et d'un rapport.
Pour restaurer un `pg_dump` GitHub : `pg_restore --no-owner -d "<base vide>" dahira_AAAAMMJJ.dump`.

## Mises à jour
Modifier le code → `pytest` → `git push` : Render et Vercel redéploient. Pour un changement de structure : `flask db migrate -m "description"` puis `flask db upgrade` (Render l'exécute au démarrage). Faites une sauvegarde avant toute migration.

## Sécurité courante
Changer les mots de passe en cas de départ d'un comptable (désactiver son compte plutôt que le supprimer) ; ne jamais partager `DATABASE_URL` ; renouveler `SECRET_KEY` invalide toutes les sessions ; surveiller les fonds « non justifiés » sur le tableau de bord.

## Limites connues
Les tests de concurrence réels (plusieurs utilisateurs simultanés sur PostgreSQL) reposent sur des verrous de ligne (`SELECT … FOR UPDATE`) mais n'ont été exécutés que sur SQLite : refaites un essai à deux navigateurs sur la base Neon avant la mise en service. Le tableau de bord recalcule tout à chaque affichage (adapté à 150 membres ; à optimiser si l'association grandit fortement).
