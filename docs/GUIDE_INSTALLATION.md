# Guide d'installation et de déploiement (Windows, VS Code, PowerShell)

## 1. Prérequis
Installez : **Python 3.11+** (cochez « Add to PATH »), **Node.js 20+ (LTS)**, **Git**, **VS Code**. Vérifiez dans PowerShell : `python --version`, `node --version`, `git --version`.

## 2. Lancer en local (SQLite, données fictives)
Ouvrez le dossier `dahira-manager` dans VS Code, puis un terminal PowerShell (Terminal > Nouveau terminal) :
```powershell
# Terminal 1 — backend (depuis dahira-manager)
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\start-backend.ps1
```
Dans un **second** terminal :
```powershell
.\scripts\start-frontend.ps1
```
Ouvrez http://localhost:5173. Pour créer l'administrateur (terminal backend arrêté avec Ctrl+C, venv activé) :
```powershell
cd backend ; .\.venv\Scripts\Activate.ps1 ; $env:FLASK_APP="wsgi.py"
flask create-admin
```
**Données fictives (développement uniquement)** : `flask seed-demo` crée admin / compta_h / compta_f (mot de passe `Demo12345`). Cette commande est refusée si `APP_ENV=production`. N'utilisez jamais ces données en production.

**Tests** : `cd backend ; .\.venv\Scripts\Activate.ps1 ; pytest` — 21 tests doivent passer.

## 3. Neon (PostgreSQL)
1. https://neon.com → créer un compte → *New project* (région proche, ex. Europe).
2. *Connect* → copier la chaîne `postgresql://…?sslmode=require`. **Ne la collez jamais dans le code ni dans un chat.**
3. Dans `backend/.env` : `DATABASE_URL=<chaîne>` ; `APP_ENV=development` tant que vous testez.
4. `flask db upgrade` (venv activé, dans `backend`) crée les tables. Testez : `flask create-admin`.
5. Première sauvegarde : `flask backup-run` (crée `backend/backups/SAUVEGARDE_….zip`).
6. **Test de restauration** (obligatoire) : créez un 2e projet Neon vide (ou une base SQLite : `DATABASE_URL=sqlite:///test_restore.db`), `flask db upgrade`, puis `flask restore-backup chemin\fichier.zip --confirm`, et vérifiez le tableau de bord.

**Limites de l'offre gratuite Neon (vérifiées en novembre 2026, à reconfirmer sur neon.com/pricing)** : 1 Go de stockage par projet (au-delà, les écritures sont refusées), 100 heures de calcul/mois, mise en veille après 5 min d'inactivité (premier accès un peu plus lent), **historique de restauration de 6 h seulement** → ne remplace pas les sauvegardes ci-dessous.

## 4. GitHub
Créez un dépôt **privé**, puis depuis `dahira-manager` :
```powershell
git init ; git add . ; git commit -m "Dahira Manager v1"
git branch -M main ; git remote add origin https://github.com/VOTRE_COMPTE/dahira-manager.git ; git push -u origin main
```
Vérifiez que `.env` n'apparaît pas sur GitHub (il est dans `.gitignore`).

## 5. Render (backend)
*New > Web Service* → dépôt GitHub → **Root Directory : `backend`** · Runtime Python · Build : `pip install -r requirements.txt` · Start : `flask db upgrade && gunicorn wsgi:app --bind 0.0.0.0:$PORT`.
Variables d'environnement : `FLASK_APP=wsgi.py`, `APP_ENV=production`, `SECRET_KEY` et `JWT_SECRET_KEY` (deux longues valeurs aléatoires : `python -c "import secrets;print(secrets.token_urlsafe(48))"`), `DATABASE_URL` (Neon), `CORS_ORIGINS` (URL Vercel, à ajouter après l'étape 6). Vérifiez `https://VOTRE-API.onrender.com/api/health` → `{"status":"ok"}`.
Créer l'administrateur de production : onglet *Shell* de Render (si disponible sur votre offre) ou, en local, avec `DATABASE_URL` pointant vers Neon : `flask create-admin`.
**Limites de l'offre gratuite Render (à vérifier sur render.com/pricing)** : le service s'endort après une période d'inactivité (premier chargement lent), disque éphémère (d'où le stockage des fichiers en base), pas de garantie de disponibilité. Prévoyez une offre payante si l'association en dépend au quotidien.

## 6. Vercel (frontend)
*Add New > Project* → dépôt → **Root Directory : `frontend`** → Framework Vite. Variable : `VITE_API_URL=https://VOTRE-API.onrender.com/api`. Déployez, puis copiez l'URL Vercel dans `CORS_ORIGINS` sur Render (sans `/` final) et redéployez le backend.

## 7. Sauvegarde quotidienne indépendante
GitHub > dépôt > Settings > Secrets > Actions > `DATABASE_URL` (chaîne Neon). Le workflow `backup-quotidien.yml` conserve 30 jours de `pg_dump` (lancez-le une fois à la main : onglet Actions > *Run workflow*). Dépôt **privé** obligatoire. Téléchargez aussi un zip complet chaque mois (page *Sauvegardes*) et gardez-le hors ligne.

## 8. Mise en service (phase 8)
1. Créer l'administrateur → se connecter. 2. *Paramètres* : nom, logo, couleurs. 3. *Secteurs*. 4. *Membres* (cartes générées automatiquement). 5. *Caisses*. 6. *Utilisateurs* : comptable hommes, comptable femmes. 7. Tester avec de petits montants réels **puis annuler avec motif** pour vérifier la traçabilité. 8. Sauvegarde initiale + test de restauration. **Ne jamais charger les données fictives en production.**
