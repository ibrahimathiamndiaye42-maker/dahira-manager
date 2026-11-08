# PHASE 1 — Analyse et architecture

## 1. Architecture générale
```
Navigateur (PC / tablette / smartphone)
   │ HTTPS
   ▼
Vercel — frontend Vue 3 (fichiers statiques, SPA)
   │ HTTPS + JWT (API REST JSON)
   ▼
Render — backend Flask (gunicorn)  ──►  Neon — PostgreSQL
   │  génère PDF (ReportLab), exports (CSV/Excel), sauvegardes
   └─ fichiers (photos, logo, justificatifs, cartes) stockés EN BASE (table stored_files)
Sauvegardes : (1) bouton « Sauvegarde » (zip vérifié) · (2) GitHub Actions pg_dump quotidien · (3) archives mensuelles PDF/CSV
```

## 2. Technologies et justifications
| Choix | Raison |
|---|---|
| Vue 3 + Vite, JavaScript | Léger, simple à maintenir pour un développeur débutant ; TypeScript écarté pour ne pas alourdir. |
| Flask + SQLAlchemy + Flask-Migrate | Demandé ; API REST claire, migrations versionnées (Alembic). |
| JWT (Flask-JWT-Extended), 8 h | Stateless, adapté à Vercel + Render ; permissions relues en base à **chaque** requête (un compte désactivé est bloqué immédiatement). |
| PostgreSQL (Neon) | Types `NUMERIC` exacts, transactions, verrous de ligne. SQLite seulement en dev/tests. |
| ReportLab / openpyxl | PDF (cartes, rapports) et Excel/CSV. |
| **Fichiers stockés dans PostgreSQL** (adaptation justifiée) | Le disque de Render gratuit est éphémère : tout fichier y disparaît. Stocker photos/logo/justificatifs en base les rend persistants **et** inclus dans chaque sauvegarde. Pour 150 membres (photos réduites à ≤ 800 px, ≈ 50-150 Ko) c'est largement suffisant ; si le volume explose, migrer vers un stockage objet (S3/R2) plus tard sans changer l'API. |

## 3. Structure des dossiers
```
dahira-manager/
├─ backend/
│  ├─ app/  __init__.py (fabrique + commandes CLI) · config.py · models.py · auth.py · utils.py · demo.py
│  │        routes_core.py (auth, utilisateurs, paramètres, secteurs, membres, cartes)
│  │        routes_finance.py (caisses, paiements, dépenses, retraits, tableau de bord)
│  │        routes_reports.py (rapports PDF, exports, audit, sauvegardes, archives)
│  │        services/ finance.py (règles comptables) · pdf.py · backup.py
│  ├─ migrations/ (Alembic)   ├─ tests/ (pytest)   ├─ wsgi.py  requirements.txt  .env.example
├─ frontend/ (src/views, src/components, api.js, router.js …)
├─ scripts/ (lancement PowerShell)   ├─ .github/workflows/backup-quotidien.yml   └─ docs/
```

## 4. Modèle de données (PostgreSQL)
`users`, `user_permissions` (surcharges individuelles ; les permissions de **rôle** sont définies dans `auth.py` — pas de tables `roles`/`permissions` séparées, choix de simplicité : modifier un rôle = une ligne de code, ajuster un utilisateur = surcharge sans toucher au code), `members`, `sectors`, `association_settings`, `counters` (numéros de membres jamais réutilisés), `funds`, `fund_members`, `contribution_installments`, `payments`, `payment_allocations`, `expenses`, `fund_transfers`, `fund_transfer_justifications`, `audit_logs` (ajout seul), `backup_logs`, `member_cards`, `stored_files`.
Contraintes : clés primaires/étrangères, `UNIQUE` (numéro membre, fund+member, fund+member+échéance), `CHECK` (montants > 0, sexe H/F, type de justification), index sur les colonnes de recherche, `NUMERIC(14,2)` partout, suppression logique (statut actif/inactif, paiements « annulés » et jamais effacés).

## 5. Relations caisses / membres / échéances / paiements
- Une **caisse** (`funds`) a des **membres concernés** (`fund_members`). Un membre absent de cette table n'apparaît jamais comme impayé.
- Pour chaque membre concerné, la caisse génère des **échéances** (`contribution_installments`) selon la fréquence (quotidienne, 2 jours, hebdo, mensuelle, annuelle, unique, calendrier JSON personnalisé) ; montant par échéance, ou total réparti, ou montant propre au membre.
- Un **paiement** (`payments`) est un versement réel. Il est **ventilé** (`payment_allocations`) sur les échéances (la plus ancienne d'abord, ou l'échéance choisie en premier). Un versement ne peut jamais dépasser le reliquat total → pas de double comptage.
- **Dépenses** (`expenses`) : sorties définitives. **Retraits** (`fund_transfers`) : fonds confiés à un responsable, justifiés ensuite par des **justifications** de type `expense` (dépense réalisée) ou `return` (fonds rendus).

## 6. Règles de calcul (tout est recalculé depuis les opérations)
- Échéance : `payé = Σ allocations des paiements actifs` ; `reste = attendu − payé` ; statut : payé (payé ≥ attendu) · partiel (0 < payé < attendu) · impayé (rien payé et date passée) · en attente (rien payé et date future).
- Caisse : `encaissé = Σ paiements actifs` ; `dépenses directes = Σ dépenses actives` ; `transferts = Σ retraits actifs` ; `dépensé sur fonds confiés = Σ justifications expense` ; `retours = Σ justifications return` ;
  **`non justifié = transferts − dépensé sur fonds confiés − retours`** ;
  **`solde disponible = encaissé − dépenses directes − transferts + retours`** (une dépense payée avec des fonds retirés n'est donc **pas** déduite deux fois) ;
  `dépenses définitives = dépenses directes + dépensé sur fonds confiés`.
- Total général = somme des caisses ; les opérations annulées sont exclues partout mais restent consultables.
- Membre (statut global dans une caisse) : soldé / partiel / impayé (au moins une échéance passée) / en attente.

## 7. Sécurité
Mots de passe hachés (scrypt Werkzeug, 8 caractères min.), JWT, limitation des tentatives de connexion (5 / 5 min), **permissions vérifiées côté serveur** à chaque route, filtrage hommes/femmes dans toutes les requêtes (réponse 404 pour ne pas révéler l'existence), validation des entrées, ORM paramétré (pas d'injection SQL), secrets en variables d'environnement (l'application refuse de démarrer en production avec les clés par défaut), CORS restreint à l'URL du frontend, fichiers : type vérifié par Pillow, redimensionnés/ré-encodés, taille ≤ 5 Mo, erreurs internes journalisées sans fuite de détails, audit en ajout seul (modification ORM refusée).

## 8. Sauvegardes
1. Neon : historique de restauration (restauration instantanée) — **limité à 6 h sur l'offre gratuite** : ce n'est pas une sauvegarde.
2. Zip complet (bouton admin ou `flask backup-run`) : toutes les tables + fichiers, empreintes SHA-256, **relecture/vérification automatique** ; restauration par `flask restore-backup` (base vide uniquement).
3. GitHub Actions : `pg_dump` quotidien conservé 30 jours, indépendant de Render/Vercel.
4. Archives mensuelles (PDF + CSV) classées `ARCHIVES_DAHIRA/AAAA/MOIS/`. Les PDF ne remplacent pas une sauvegarde.

## 9. Déploiement
Neon (base) → Render (backend, `flask db upgrade && gunicorn`) → Vercel (frontend) : pas à pas dans `GUIDE_INSTALLATION.md`.

## 10. Calendrier des phases
Phases 1 à 6 : livrées dans ce projet (code + 21 tests backend). Phases 3, 7, 8 (comptes Neon/Render/Vercel, production, mise en service) : **à réaliser par vous** avec le guide, car elles demandent vos comptes.

## Risques et points à clarifier (valeurs par défaut retenues)
1. **Dépenses/retraits d'une caisse commune (hommes + femmes)** : réservés à l'administrateur ; un comptable ne gère que les caisses de sa catégorie. *À confirmer.*
2. **Trop-perçu** : refusé (un paiement ne peut dépasser le reliquat total de la caisse). *À confirmer si vous voulez gérer des avances.*
3. **Annulation** : un comptable peut annuler un paiement avec motif ; l'annulation d'un paiement est tracée mais pas soumise à validation de l'administrateur. *À confirmer.*
4. Un retrait ne peut dépasser le solde disponible, ni une dépense.
5. Le fuseau Africa/Dakar est UTC+0 sans changement d'heure : stockage UTC, affichage Dakar.
6. Vérifiez les limites des offres gratuites au moment de l'inscription (voir guide d'installation).

## Évolutions V2 (règles ajoutées)
- **Caisse à rythme libre (`funds.mode = flexible`)** : une seule échéance par membre (« Cotisation totale », due à la fin de la période) dont le montant est le total attendu ; mêmes règles de ventilation, de reliquat et de statut ; le calendrier (hebdo, mensuel…) produit seulement un tableau de repère (objectif cumulé = total × k/n, écart = versé à la date − objectif). Total propre à un membre : `fund_members.total_amount`.
- **Suppression définitive** : permissions `members.delete` et `records.delete` (administrateur uniquement, non accordables aux comptables). Membre : doit être inactif, confirmation par numéro, motif ; suppression en cascade (allocations → versements → échéances → participations → cartes → membre → fichiers). Pièces : suppression unitaire avec instantané JSON dans `audit_logs.old_values`. Le compteur de numéros n'est jamais décrémenté.
- Cartes : `member_cards.layout_version` (2 = recto-verso).

## Évolutions V3
- `funds.scope` : `members` (défaut) ou `sectors`. Tables `fund_sectors` (secteurs concernés, total attendu éventuel) et `sector_payments` (contribution, `paid_at` = date/heure du versement, `created_at`/`created_by` = enregistrement, `period_date` = période rattachée, `payer_name`, statut actif/annulé).
- Caisse par secteur : attendu par secteur = `fund_sectors.total_amount` sinon `total_per_member` (lu comme total par secteur) sinon `installment_amount × nombre de périodes` ; 0 = contribution libre. Encaissé = Σ contributions actives (ajouté à `fund_flows.collected`, donc au solde et au tableau de bord). Un versement ne peut pas dépasser le reliquat du secteur (sauf contribution libre).
- Un versement (membre ou secteur) ne peut pas être daté dans le futur (marge 10 min). Reçus : `GET /api/payments/<id>/receipt`, `GET /api/sector-payments/<id>/receipt`.
