# Guide d'utilisation

**Rôles** — *Administrateur* : tout (membres, caisses, secteurs, utilisateurs, paramètres, sauvegardes, audit, caisses communes). *Comptable hommes / femmes* : uniquement les membres et caisses de leur catégorie ; enregistrent paiements, dépenses, retraits ; génèrent relevés et rapports. Les membres n'ont pas de compte.

**Membres** : *Membres > Nouveau membre*. Numéro automatique `DAH-AAAA-0001` (jamais réutilisé, même après désactivation). La photo est recadrée en portrait avant envoi (fichier ou appareil photo du téléphone). La carte PDF (format carte bancaire, logo, photo, sans QR code) est créée à l'inscription ; sur la fiche : télécharger, régénérer, remplacer la photo. Chaque génération est conservée dans l'historique. Cartes en lot : cochez des membres puis *Télécharger les cartes* (zip).

**Caisses** : *Caisses > Nouvelle caisse* : fréquence (quotidienne, 2 jours, hebdo, mensuelle, annuelle, unique, calendrier personnalisé en JSON), montant par échéance ou total par membre, catégorie (commune/hommes/femmes), membres concernés (tous, catégorie, secteurs). Exemple calendrier : `[{"date":"2027-05-01","amount":2000,"label":"Acompte"},{"date":"2027-06-01","amount":3000}]`.

**Versements** : page de la caisse > *Versements*. Le montant est réparti sur les échéances les plus anciennes ; versements partiels possibles ; un versement supérieur au reliquat est refusé. **Annuler** exige un motif ; l'opération reste visible (barrée) et dans le journal d'audit.

**Dépenses / retraits** : *Dépenses* = sortie définitive. *Retraits* = fonds confiés à un responsable ; utilisez *Justifier* pour enregistrer les dépenses réalisées et les fonds rendus. Le tableau de bord distingue encaissements, dépenses définitives, transferts, fonds non justifiés et solde.

**Rapports** : PDF général, par caisse, par secteur, relevé individuel (à remettre au membre) ; exports CSV/Excel ; filtres de période. **Archives** : *Sauvegardes et audit > Archive mensuelle* (zip classé par année/mois).

## Nouveautés V2
**Modifier un membre** : fiche du membre > *Modifier les informations* (secteur oublié, faute de frappe…). Le numéro ne change jamais.

**Supprimer définitivement un membre** (administrateur) : désactiver d'abord le membre, puis *Supprimer définitivement*. La fenêtre affiche ce qui sera effacé (dont les versements et leur total), demande de saisir le numéro du membre et un motif. Les totaux des caisses baissent des versements supprimés. Un instantané reste dans le journal d'audit. Si vous voulez seulement le retirer des listes en gardant l'historique, laissez-le simplement *inactif*.

**Supprimer une pièce** (administrateur) : boutons *Supprimer* sur les versements, dépenses et retraits, ✕ sur un justificatif ou une justification de retrait. Motif obligatoire, instantané dans l'audit. Pour une simple erreur, préférez *Annuler* (l'opération reste visible, barrée) : la suppression est définitive.

**Caisses à rythme libre** : à la création, choisir *Au rythme du membre*. Exemple : 1 000 FCFA par semaine sur 8 semaines → chaque membre doit **8 000 FCFA au total** ; il peut verser 3 000 en une fois, s'absenter trois semaines, puis compléter. Aucun « impayé » n'apparaît avant la fin de la période (date de fin). Pour un membre qui doit un autre total : onglet *Membres et échéances* > *Modifier le total* (jamais en dessous de ce qu'il a déjà versé). *Modifier la configuration* permet de changer de mode, de montant ou de dates **tant qu'aucun versement n'existe**.

**Cartes** : PDF à 2 pages (page 1 recto avec logo, page 2 verso avec les informations). À imprimer recto-verso, format carte bancaire (85,6 × 54 mm).

## Nouveautés V3
**Enregistrer un versement** (trois chemins équivalents) : menu *Versements* > « Versement d'un membre » ; fiche du membre > « + Enregistrer un versement » ; page d'une caisse > onglet *Versements*. Tapez le nom ou le numéro du membre, choisissez la caisse, saisissez le montant, la **date et l'heure réelles du versement** (par défaut maintenant ; une date future est refusée), le mode et la référence. L'application ajoute l'utilisateur et l'horodatage d'enregistrement. Bouton *Reçu* pour imprimer ou envoyer le reçu PDF.

**Contributions par secteur** : créez une caisse avec « Qui verse ? — Les secteurs ». Exemple : 5 000 FCFA par semaine et par secteur pendant 8 semaines → 40 000 FCFA attendus par secteur ; sans montant, les contributions sont libres. Enregistrez chaque versement dans *Versements* > « Contribution d'un secteur » (ou l'onglet *Contributions des secteurs* de la caisse) : secteur, période (semaine/mois, automatique ou choisie), montant, date et heure, personne qui a remis l'argent. L'onglet *Secteurs* montre pour chaque secteur le total, le reste, et — en cliquant — le détail période par période. Pour un secteur qui doit un autre total : *Modifier le total*.

## Nouveautés V4
**Signature du membre sur la carte** : sur la fiche du membre, *Importer la signature* (ou à la création du membre). Faites signer le membre à l'encre foncée sur une feuille blanche, bien éclairée, puis photographiez-la ou scannez-la (JPG ou PNG, 4 Mo maximum). Le fond blanc est retiré automatiquement et la signature est imprimée dans le cadre « Signature du titulaire » au verso de la carte, qui est régénérée tout de suite. *Remplacer* ou *Retirer la signature* fonctionnent de la même façon. Ces actions demandent la permission « membres : modifier » (administrateur par défaut).

**Installer l'application** : bouton *Installer l'application* dans le menu (et sur la page de connexion).
- Android, PC (Chrome ou Edge) : touchez le bouton puis *Installer*.
- iPhone / iPad : ouvrir le site dans **Safari**, *Partager* puis *Sur l'écran d'accueil*.
- Une connexion Internet reste nécessaire pour consulter ou enregistrer des données (elles ne sont jamais stockées hors ligne, pour des raisons de confidentialité).

## Nouveautés V4.1
**Caisse par secteur — relevé d'un secteur** : ouvrez la caisse, onglet *Secteurs*, cliquez sur un secteur. Vous voyez : ce qu'il a versé et son reliquat, l'historique période par période (mois par mois pour une caisse mensuelle), chacune de ses contributions avec le cumul versé et le reste à verser après chaque contribution, et ses dépenses. *Relevé PDF du secteur* l'exporte.

**Dépenses d'un secteur** : dans l'onglet *Dépenses*, choisissez le « Secteur concerné » (facultatif) en enregistrant la dépense. Le solde du secteur = ce qu'il a versé − ses dépenses. Les dépenses sans secteur restent des dépenses générales de la caisse.

**Historique des versements d'un membre** : *Versements > Historique détaillé*, tapez un nom, un prénom ou un numéro dans « Rechercher un membre ». Le total des versements valides s'affiche en bas du tableau ; pour un seul membre, le total versé par caisse et le bouton *Relevé PDF (avec reliquat)* apparaissent. Sur la fiche du membre, cliquez sur une caisse : total versé, reliquat, et chaque versement avec son cumul. Le PDF « Relevé individuel » reprend la synthèse (objectif, total versé, reliquat) et l'historique chronologique.

