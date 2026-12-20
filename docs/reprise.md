# Reprise du travail : refonte des espaces connectés

Note de passage pour l'IA ou la personne qui reprend ce chantier.
État au 21 décembre 2026, après le commit `5759d9b` sur la branche
`fix/accessibilite-design-system`.

## À lire avant de commencer

1. `CLAUDE.md` : règles du projet (langue française, design system, ce qu'il ne
   faut pas faire sans demander). Les outils qui lisent `AGENTS.md` doivent y
   trouver les mêmes règles.
2. `docs/design-system.md`, section « Espaces connectés : structure Coursewell,
   couleurs et polices de la charte » et les sous-sections qui suivent.
3. La page `/design-system/app/` (serveur lancé en DEBUG) : démonstration des
   composants des espaces connectés.

## La consigne de fond

Les espaces étudiant, formateur et administration reprennent **exactement la
mise en page** d'une maquette de référence (tableau de bord LMS « Coursewell »,
Dribbble) : disposition des tableaux de bord, cartes, graphiques, tableaux,
menu latéral, barre du haut.

- De la charte SAREF, on garde **uniquement les couleurs et les polices**
  (Poppins pour les titres et chiffres, Inter pour le texte). Tout le reste
  suit la maquette.
- On ne reprend **aucun contenu** de la maquette : ni le nom Coursewell, ni ses
  cours ou données de démonstration. Les textes et les chiffres restent ceux de
  l'application.
- Correspondance des couleurs : l'orange de la maquette devient Saref Blue
  (`--sa-attention-*`), son orange pâle devient `--sa-data-soft` (bleu clair),
  son noir devient Deep Navy (`--sa-data-strong`).
- Les boutons principaux et l'action principale de chaque ligne de tableau sont
  en Saref Blue (`sa-btn`) ; les actions secondaires sont des boutons blancs ou
  ronds (`sa-btn--secondary`, `sa-btn--round`).

La maquette elle-même (8 captures) n'est pas dans le dépôt : demander à
l'utilisateur de la fournir si besoin.

## Ce qui est fait

- **Coque** (`templates/layouts/app*.html`, `static/ds/layouts/app.css`) :
  recherche dans la barre du haut avec raccourci `/`, bouton principal par
  espace, menu groupé. La carte profil en bas du menu est le **seul** accès au
  compte (menu Mon profil, Aide et contact, Se déconnecter), précédée d'une
  carte d'astuce `.sa-tip`.
- **Tableaux de bord** des trois espaces : chiffres clés avec tendance
  (`.sa-dash__kpis`), graphique à barres empilées en relief, panneau
  « À traiter », listes et jauges à seuils.
- **Pages de liste** en une seule carte `.sa-card--list` : titre et total,
  onglets avec compteurs, recherche, tableau avec miniature (`.sa-thumb`),
  statut et action. Concerne formations, formateurs, vagues, étudiants,
  candidatures, résultats, finance, et côté étudiant mes formations, mes
  candidatures, paiements.
- **Fiches** : chiffres clés en tête des fiches formation, bandeau compact
  `.sa-banner` pour le résultat final, tableaux dans des cartes avec en-tête.
- **Graphiques** (`static/ds/charts.js`) : barres empilées en relief, info-bulle
  par série, légende du bas, marqueur de moyenne sur les barres horizontales,
  légende en lignes pour la répartition.
- **Vérifié** : `python manage.py check` sans erreur ; les 30 pages des espaces
  connectés rendues sans erreur, contrôlées à 1440 px, aucun débordement
  horizontal en mobile ; le menu de compte s'ouvre au clic.

Les vérifications ont été faites sur des rendus hors connexion (vues appelées
directement, session simulée), pas dans un navigateur connecté.

## Ce qui reste à faire

1. **Tester en vrai**, connecté en tant qu'étudiant, formateur et admin : filtres
   AJAX (`data-ajax-zone`), onglets et recherche des listes, fenêtres modales
   (création, modification, annulation), menu de compte, navigation au clavier.
2. **Relecture** des templates modifiés par l'agent `ui-reviewer`
   (accessibilité, valeurs en dur, une seule `<h1>`).
3. **Mettre à jour `docs/migration-templates.md`** pour refléter cette refonte.
4. **Ajouter à `/design-system/`** (`templates/design_system/index.html`) les
   composants récents s'ils n'y sont pas : `.sa-thumb`, `.sa-tip`, `.sa-menu`,
   `.sa-banner`, `.sa-card--list`.
5. **Hors périmètre jusqu'ici** : pages publiques et pages d'authentification.
   Demander à l'utilisateur si elles doivent suivre la même maquette.

## Règles de travail

- Ne pas changer la logique des vues ni les `name` des champs de formulaire.
- Ne pas toucher à `settings.py`, aux modèles, aux migrations ni à
  `static/brand/` sans demander.
- Pas de couleur, police, rayon ni `style="..."` en dur : uniquement les tokens
  `--sa-*`.
- Lancer `python manage.py check` après chaque modification.
- Ne pas commiter sans que l'utilisateur le demande : il relit le diff d'abord.
