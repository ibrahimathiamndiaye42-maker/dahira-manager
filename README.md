# Dahira Manager

Application web de gestion administrative et financière d'un dahira (≈150 membres) : membres, cartes PDF,
secteurs, caisses et cotisations (échéances libres, paiements partiels), dépenses, retraits/fonds confiés,
rapports PDF, exports, archives, sauvegardes/restauration, journal d'audit, permissions hommes/femmes.

- **Frontend** : Vue 3 + Vite (`frontend/`) — application installable (PWA), déploiement Vercel
- **Backend** : Flask + SQLAlchemy + JWT (`backend/`) — déploiement Vercel
- **Base** : PostgreSQL (Neon) ; SQLite uniquement en développement/tests
- **Docs** : `docs/ARCHITECTURE.md` (phase 1), `GUIDE_INSTALLATION.md`, `GUIDE_UTILISATION.md`, `GUIDE_MAINTENANCE.md`

Démarrage rapide (Windows PowerShell) : voir `docs/GUIDE_INSTALLATION.md`, section 2.
Tests backend : `cd backend ; pytest` (58 tests).

Version actuelle : V4.1 (voir `CHANGELOG.md`).
