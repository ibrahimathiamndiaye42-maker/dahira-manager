# Hébergement tout sur Vercel (frontend + backend) avec base Neon

Deux projets Vercel pointent vers le même dépôt GitHub :
- **dahira-api** : Root Directory `backend` (Flask, détecté automatiquement)
- **dahira-web** : Root Directory `frontend` (Vue/Vite)
La base reste sur **Neon**. Les tables et l'administrateur sont créés **depuis votre PC** (Vercel n'exécute pas `flask db upgrade`).

## 1. Backend (projet dahira-api)
Vercel > Add New > Project > dépôt > **Root Directory : `backend`** (Framework : Flask si proposé, sinon Other). Variables d'environnement (Production) :
| Variable | Valeur |
|---|---|
| `APP_ENV` | `production` |
| `SECRET_KEY` | clé aléatoire (`python -c "import secrets;print(secrets.token_urlsafe(48))"`) |
| `JWT_SECRET_KEY` | autre clé aléatoire |
| `DATABASE_URL` | chaîne Neon **avec pooler** (hôte contenant `-pooler`) |
| `CORS_ORIGINS` | adresse du frontend (étape 3) |
Déployer, puis tester `https://VOTRE-API.vercel.app/api/health` → `{"status":"ok"}`.

## 2. Frontend (projet dahira-web)
Root Directory `frontend`, Framework Vite, variable **avant** le déploiement : `VITE_API_URL=https://VOTRE-API.vercel.app/api`.

## 3. Relier
Copier l'adresse du frontend (sans `/` final) dans `CORS_ORIGINS` du projet dahira-api, puis *Deployments > … > Redeploy* (les variables ne s'appliquent qu'aux nouveaux déploiements).

## 4. Mises à jour ultérieures
`git push` redéploie automatiquement. Si la version change la base : avant de pousser, depuis le PC, `flask db upgrade` avec `DATABASE_URL` pointant vers Neon (terminal fermé ensuite).

## 5. Limites propres à Vercel
- Requêtes et réponses limitées à **4,5 Mo** : les photos sont réduites automatiquement ; un justificatif PDF de plus de 4 Mo ne peut pas être envoyé ; la sauvegarde complète par le bouton ne fonctionne que tant qu'elle reste sous cette taille.
- **Sauvegarde fiable** : depuis le PC, `flask backup-run` avec `DATABASE_URL` Neon (voir guide de maintenance) + le workflow GitHub quotidien.
- Le plan gratuit (Hobby) est réservé à un usage personnel/non commercial : vérifiez les conditions pour votre association, sinon plan Pro.
- Premier accès après inactivité plus lent (démarrage à froid de la fonction et de Neon).
