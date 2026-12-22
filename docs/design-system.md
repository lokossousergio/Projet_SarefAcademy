# Design system SAREF Academy

Version 1.0 — décembre 2026. Aligné sur la charte graphique SAREF Academy v1.0
(Bestbee). Référence visuelle vivante : `/design-system/` (en DEBUG ou pour un
administrateur).

## Fichiers

| Fichier | Rôle |
|---|---|
| `static/ds/tokens.css` | Toutes les valeurs : couleurs, typo, espacements, rayons, ombres, mouvement, modes |
| `static/ds/base.css` | Styles des éléments HTML (titres, liens, focus), conteneurs, utilitaires d'accessibilité |
| `static/ds/components.css` | Composants `.sa-*` |
| `static/ds/bootstrap-bridge.css` | Aligne Bootstrap 5.3 sur les tokens pendant la migration |
| `static/ds/layouts/*.css` | Styles propres à un layout (`site.css` site public, `home.css` accueil, `auth.css`, `app.css`, `docs.css`) |
| `static/ds/ds.js` | Comportements partagés (afficher le mot de passe) |
| `static/ds/charts.js` | Graphiques `.sa-chart` dessinés depuis leur tableau (chargé par `base.html`) |
| `SarefAcademy/graphiques.py` | Données des graphiques, en lecture seule (comptes par mois, statut, formation, mode) |
| `static/brand/` | Logos et favicon officiels, recadrés sur leur zone utile |
| `templates/base.html` | Gabarit racine : charge polices, Bootstrap, design system |
| `templates/layouts/` | `public.html` (navbar + footer), `auth.html` (écran partagé), `app.html` + `app_etudiant/formateur/admin.html` (espaces connectés) |
| `templates/partials/app/` | Menus des trois espaces (`nav_*.html`), profil + déconnexion (`profil.html`), graphique (`graphique.html`) |
| `templates/partials/site/` | Blocs du site public (`formations.html` : les 6 formations en tuiles) |

Ordre de chargement : Bootstrap → tokens → pont Bootstrap → base → composants → layout → page.

## Direction

- **Identité** : celle de la charte (Saref Blue, Turquoise, Growth Green, Deep Navy, Bleu brume ; Poppins + Inter ; logo officiel).
- **Retenue** : esprit Apple et Linear. Beaucoup de neutres, le bleu réservé aux actions, des filets fins plutôt que des ombres, des titres serrés, des animations douces.
- **Deux modes** :
  - *Site* (par défaut) — pages publiques et connexion : aéré, boutons pilule, contrôles de 44 px.
  - *Application* (`class="sa-app"`) — espaces connectés : dense, façon shadcn/ui, coins de 8 px, texte et contrôles de 14 px / 36 px sur desktop (44 px et 16 px conservés sur mobile).

## Tokens

### Couleurs

| Token | Valeur | Usage |
|---|---|---|
| `--sa-blue-500` | `#315BEA` | Saref Blue : boutons principaux, éléments actifs |
| `--sa-blue-600` | `#2648CF` | Survol, liens sur fond clair (7,2:1) |
| `--sa-blue-50 / 100` | `#EAEFFD` / `#D6DEFB` | Fonds d'accent, sélection |
| `--sa-turquoise-500` | `#29ABBB` | Couleur secondaire : catégories, graphiques. Jamais sous du texte blanc |
| `--sa-turquoise-700` | `#167A86` | Texte turquoise sur blanc |
| `--sa-green-500` | `#22C55E` | « Objectif atteint » : validation, progression. Jamais sous du texte blanc |
| `--sa-green-700` | `#15803D` | Texte de succès |
| `--sa-navy-900` | `#111827` | Deep Navy : texte principal, fonds sombres |
| `--sa-navy-950` | `#0B1120` | Nuit profonde : panneaux sombres |
| `--sa-gray-600` | `#5B6170` | Texte secondaire (6,2:1) |
| `--sa-mist` | `#F3F6FE` | Bleu brume : fond de page |
| `--sa-lime` | `#E5F20D` | Badge « Nouveau » sur navy, et rien d'autre |
| `--sa-danger / warning` | `#B91C1C` / `#B45309` | Sémantique (hors charte, à valider) |

Rôles à préférer dans le code : `--sa-text`, `--sa-text-secondary`, `--sa-text-muted`,
`--sa-surface`, `--sa-bg`, `--sa-border`, `--sa-border-strong`, `--sa-primary`, `--sa-link`.

### Contrastes vérifiés

| Association | Ratio | Usage |
|---|---|---|
| Blanc sur Saref Blue | 5,5:1 | ✅ texte courant |
| Deep Navy sur Bleu brume | 16,4:1 | ✅ |
| Saref Blue 600 sur blanc | 7,2:1 | ✅ liens |
| Deep Navy sur Growth Green | 7,8:1 | ✅ |
| Deep Navy sur Saref Blue | 3,2:1 | ⚠️ gros texte seulement (la charte p. 33 l'indique à tort « AA ») |
| Blanc sur Turquoise | 2,8:1 | ❌ |
| Blanc sur Growth Green | 2,3:1 | ❌ |

### Typographie

| Token | Taille | Police | Usage |
|---|---|---|---|
| `--sa-title-1` | 36 → 64 px | Poppins 600, −0,035em | Titre principal (1 par page) |
| `--sa-title-2` | 28 → 40 px | Poppins 600 | Titre de section |
| `--sa-title-3` | 22 → 26 px | Poppins 600 | Intertitre |
| `--sa-title-4 / 5` | 20 / 17 px | Poppins 600 | Titres de carte |
| `--sa-text-md` | 18 px | Inter | Chapô (`.sa-lead`) |
| `--sa-text-base` | 16 px | Inter | Texte courant |
| `--sa-text-sm` | 14 px | Inter | Interfaces denses (mode application) |
| `--sa-text-caption` | 13 px | Inter | Légendes |

### Autres

- Espacements : base 4 px, `--sa-space-1` (4) à `--sa-space-24` (96).
- Rayons : `xs` 6 · `sm` 8 · `md` 10 · `lg` 18 · `xl` 28 · `pill`.
- Ombres : `xs` à `lg`, diffuses et multicouches ; `--sa-shadow-inset` pour les boutons pleins ; aucun halo coloré.
- Mouvement : `--sa-ease` (courbe douce type iOS), 120 / 220 / 400 ms, coupés si `prefers-reduced-motion`.

## Composants

| Composant | Classe | Variantes | États | Accessibilité |
|---|---|---|---|---|
| Logo | `.sa-logo` | `--sm`, `--symbol` | — | `alt` explicite ; fichier officiel uniquement |
| Overline | `.sa-overline` | `--pill`, `--inverse` | — | Texte, pas un titre |
| Bouton | `.sa-btn` | `--secondary`, `--ghost`, `--inverse`, `--inverse-outline`, `--danger`, `--danger-soft` · tailles `--sm`, `--lg` · `--block`, `--icon` | hover, active, focus-visible, `disabled`, `aria-disabled`, `aria-busy="true"` | 44 px min. ; `aria-label` si icône seule |
| Champ (lecture seule) | `.sa-input[readonly]` | — | fond neutre | Pour une fiche consultable puis modifiable |
| Champ | `.sa-field` > `.sa-label` + `.sa-input` / `.sa-select` / `.sa-textarea` + `.sa-help` + `.sa-error` | `.sa-input-group` (bouton accolé), `.sa-field-row` | hover, focus, `disabled`, `aria-invalid="true"` | Libellé visible ; erreur reliée par `aria-describedby` ; 16 px sur mobile |
| Champ fichier | `.sa-input[type="file"]` | — | survol du bouton | Bouton natif restylé, libellé visible |
| Code à usage unique | `.sa-input--code` | — | — | `inputmode="numeric"`, `autocomplete="one-time-code"` |
| Aperçu de message | `.sa-message-preview` | — | — | Texte écrit par script, retours à la ligne conservés ; `aria-live="polite"` |
| Règles de mot de passe | `.sa-rules` > `li` (+ `.is-valid`), `.sa-match` | — | `.is-valid` (vert = atteint) | `aria-live="polite"` ; reliée par `aria-describedby` |
| Case / radio | `.sa-check` | — | checked, focus | Cible de 44 px |
| Choix en cartes | `fieldset.sa-choices` > `legend.sa-label` + `.sa-help` + `label.sa-choice` > `input[type=radio]` + `__body` (`__title`, `__meta`) | — | coché (`:has(input:checked)`), focus, `.is-disabled` | Vrai `<fieldset>`/`<legend>` ; le mot de `__meta` explique un choix désactivé |
| Carte | `.sa-card` | `--lg`, `--elevated`, `--brand`, `--navy`, `--interactive` (+ `.sa-card__link`) | hover | Lien principal unique pour une carte cliquable |
| Carte : couverture, infos, pied, note, actions | `.sa-card__media`, `.sa-card__meta`, `.sa-card__footer`, `.sa-card__note`, `.sa-card__actions` | — | — | Image de couverture `alt=""` si le titre suit ; note = action impossible expliquée |
| Citation | `.sa-quote` | — | — | `<blockquote>` |
| Détails | `.sa-details` (`<dl>`) | — | — | Paires `<dt>` / `<dd>` |
| Accordéon | `.sa-accordion` (`<details>`) > `__head` (`<summary>`), `__num`, `__title`, `__body`, `__foot` (actions) | — | ouvert / fermé | Natif : clavier et lecteurs d'écran sans JavaScript |
| Avatar modifiable | `.sa-avatar--xl`, `.sa-avatar-edit` > `__btn` (`<label for>`) | — | `hidden` hors édition | Champ fichier `.sa-visually-hidden`, focus reporté sur le bouton |
| Liste | `.sa-list` > `.sa-list__item` (`__body`, `__title`, `__meta`, `__action`) | `--links` (+ `.sa-list__link`) | survol, `aria-current="page"` (lien en cours) | Une action par ligne ; texte masqué `.sa-visually-hidden` si le libellé se répète |
| En-tête de carte | `.sa-card__head` | — | — | Titre `<h2>`/`<h3>` + lien « Voir tout » |
| Badge | `.sa-badge` | `--brand`, `--turquoise`, `--success`, `--warning`, `--danger`, `--new`, `--dot` | — | Toujours un mot, jamais la couleur seule |
| Alerte | `.sa-alert` | `--info`, `--success`, `--warning`, `--danger` | — | `role="status"` ou `role="alert"` |
| État vide | `.sa-empty` | — | — | Titre + action unique |
| Chiffre clé | `.sa-stat` | `--kpi` : en-tête `.sa-stat__head` (`.sa-stat__icon`, `--warning`), corps `.sa-stat__body` avec `svg.sa-spark[data-spark]` (décoratif) | — | Unité dans `.sa-stat__unit` ; jamais de tendance inventée, la sparkline redonne la série réelle |
| Compteur à traiter | `.sa-todo__count` | — | — | Dans `.sa-list--links` ; l'alerte ne colore que ce qui demande une action |
| Progression | `.sa-progress` (`--value`) | — | 0 % (point bleu) | `role="progressbar"` + `aria-valuenow` |
| Étapes | `.sa-steps` > `li` (`.sa-steps__label`) | — | `.is-done`, `aria-current="step"` | Sur mobile, seul le libellé courant est visible |
| Tableau | `.sa-table-wrap` > `.sa-table` | `.sa-num`, ligne cliquable `tr[data-href]` (curseur main) | survol de ligne | `<th scope="col">` ; une ligne cliquable garde un vrai lien ; `.sa-table-wrap` défilant porte `tabindex="0" role="region" aria-label="Tableau : …"` |
| Pied de tableau | `.sa-table-foot` + `.sa-pagination` | — | `aria-current="page"`, `aria-disabled="true"` | `<nav aria-label="Pagination">` |
| Jauge en cellule | `.sa-meter` > `.sa-progress` + pourcentage | — | — | Pourcentage toujours écrit en texte |
| Barre de filtres | `.sa-toolbar` (+ `__end`), `.sa-search` | — | — | `<form role="search">` ; chaque filtre a un libellé (visible ou `.sa-visually-hidden`) |
| Statut de formation | `partials/app/badge_formation.html` | active / brouillon / archivée | — | Mot + icône, jamais la couleur seule |
| Onglets / filtres | `.sa-tabs` > `.sa-tabs__item` | `.sa-tabs__count` | `aria-selected`, `aria-current`, `.is-active` | `role="tablist"` si onglets |
| Fil d'Ariane | `.sa-breadcrumb` | — | `aria-current="page"` | `<nav aria-label>` |
| Avatar | `.sa-avatar` | `--sm`, `--lg` | — | Initiales ou `img alt` |
| Séparateur | `.sa-divider` | — | — | — |
| Aurore | `.sa-aurora` (tokens `--sa-gradient-aurora`, `-flip`) | `--flip` (bleu à droite) | — | Texte blanc ou `--sa-text-inverse-muted` ; trois par page au plus ; pas dans les écrans de travail |
| Motif | `.sa-motif` | — | — | Décoratif uniquement |
| Spinner | `.sa-spinner` | — | — | Accompagner d'un texte |
| Utilitaires de texte | `.sa-text-secondary`, `.sa-text-muted`, `.sa-text-brand`, `.sa-text-danger` | — | — | Couleur seule : doubler d'un mot ou d'une icône |

### Graphiques (`.sa-chart`, `static/ds/charts.js`)

Inclure `partials/app/graphique.html` avec `titre`, `sous_titre` (périmètre et période), `type`, `points`
(liste de `{libelle, valeur, ton}`, voir `SarefAcademy/graphiques.py`), `unite` et `vide` facultatifs.
Pour deux séries sur le même axe : `deux_series=True`, `serie1`, `serie2` et `valeur2` dans chaque point
(`graphiques.deux_series_par_mois`, `graphiques.par_jour`).
Le partial écrit un vrai tableau ; le script le lit, dessine le graphique et referme le tableau dessous
(« Voir les données ») : sans JavaScript, le tableau reste ouvert.

| Type | Quand | Rendu |
|---|---|---|
| `colonnes` | Évolution dans le temps, une ou deux séries (`deux_series=True`, `serie1`, `serie2`, chaque point porte `valeur2`) | SVG, colonnes ≤ 24 px à extrémité arrondie, grille en filet, un seul axe des valeurs, étiquettes sur la dernière période et le maximum ; légende chiffrée des totaux pour deux séries |
| `barres` | Comparaison classée (formations, modes de paiement) | Une barre par catégorie, de la plus grande à la plus petite, valeur en bout |
| `segments` | Répartition d'un tout (statuts, résultats) | Barre segmentée (écart de 2 px) + légende chiffrée (valeur et %) |

Couleurs : une série = `--sa-primary`. Répartitions : couleurs d'état réservées par `ton` :
`success` (`--sa-success`), `warning` (`--sa-warning-strong`), `danger` (`--sa-danger`), `neutral` (`--sa-gray-400`).
Palette d'état validée avec le script dataviz (daltonisme : ΔE ≥ 17 ; vision normale ≥ 24) ; l'ambre est sous 3:1 sur
blanc, d'où la légende chiffrée et le tableau, toujours présents. Les textes restent en couleurs de texte.
Survol et focus clavier affichent une info-bulle (valeur puis libellé). Jamais deux axes ; jamais une teinte
générée pour une série de plus.

### Site public (`static/ds/layouts/site.css`, `home.css`)

`site.css`, chargée par `layouts/public.html` : navigation `.sa-site-nav` (menu en panneau sur mobile, `inert` quand il est fermé),
pied de page `.sa-site-foot`, titre de section `.sa-site-head` (`--row`, aligné à gauche, sans surtitre systématique),
hero navy `.sa-site-hero`, photo arrondie `.sa-site-photo` > `.sa-site-photo__frame` > `img` (pas de losange),
repères `.sa-facts` (`<dl>`), tuiles de formation `.sa-course-grid` > `.sa-course`, parcours numéroté `.sa-path`
(seulement pour une vraie séquence), page formation `.sa-fp-*`, bandeau d'appel `.sa-site-cta`.

`home.css` : l'accueil seul. Élément signature : l'index des métiers `.sa-home-index` sous le hero — survol ou
focus d'un métier = sa photo dans le hero (`data-metier-lien` / `data-metier`). Aussi `.sa-home-product`
(illustration de l'espace étudiant `.sa-home-device`, marquée comme illustration), `.sa-home-points`,
`.sa-home-split`, `.sa-home-pillars`, `.sa-home-collage`, `.sa-home-faq`. Pas d'apparition au défilement.

Les 6 pages formation étendent `formations/_gabarit.html` et ne contiennent que leur texte (blocs `f_*`).

### Layout des espaces connectés (`static/ds/layouts/app.css`)

| Élément | Classe | Notes |
|---|---|---|
| Coquille | `.sa-shell` | ≥ 992 px : menu fixe de 16 rem + contenu dans un panneau blanc encadré (« inset ») ; en dessous, menu coulissant (offcanvas Bootstrap) |
| Menu | `.sa-sidebar`, `.sa-nav`, `.sa-nav__item`, `.sa-nav__caption`, `.sa-nav__count` | Lien actif : `aria-current="page"` (fond gris, liseré bleu) ; compteur bleu = éléments à traiter ; cibles de 44 px sur mobile |
| Profil | `.sa-profile` | Avatar, nom, rôle, déconnexion en POST avec `csrf_token` |
| Barre du haut | `.sa-topbar` | Collante, floutée ; fil d'Ariane (dernier niveau seul sur mobile), actions, avatar |
| En-tête de page | `.sa-page-header` | Surtitre, `<h1>` unique, chapô, actions alignées à droite |

Blocs : voir l'en-tête de `templates/layouts/app.html`. Démonstration : `/design-system/app/`.

#### Espaces connectés : structure Coursewell, couleurs et polices de la charte (déc. 2026)

Décision de l'utilisateur : les interfaces des espaces connectés reprennent la référence Dribbble « LMS admin dashboard Coursewell » pour tout (mise en page, menu, barre du haut, cartes, graphiques, tableaux, densité), **sauf les couleurs et les polices**, qui restent celles de la charte. Le contenu reste celui de SAREF : aucun texte ni aucune donnée de la référence.

- **Traduction des couleurs** : l'orange de la référence (bouton, élément phare, « à traiter ») devient le Saref Blue (`--sa-attention-*`), son orange pâle devient le Turquoise (`--sa-data-soft`) et son noir devient le Saref Blue (`--sa-data-strong`). La coquille et les cartes sont blanches, séparées par un filet fin. Dans `sa-app`, `--sa-warning-*` pointe sur `--sa-attention-*`.
- **Coquille** (`layouts/app.html`) : menu de 15 rem (carte d'espace, groupes en majuscules, lien actif sur pastille grise avec liseré bleu), et en bas les liens de compte (`app_nav_foot`) et la carte profil (`.sa-profile--card`). Barre du haut : recherche (`app_search`, raccourci « / » géré par `ds.js`) à la place du fil d'Ariane, puis le bouton principal (`app_cta`).
- **Grille des tableaux de bord** : `.sa-dash` > `__kpis` (4 chiffres clés), `__main` (graphique 2/3 + panneau 1/3), cartes de liste, `__pair` (deux cartes).
- **Composants** :
  - `.sa-trend` (`--up` / `--down`), `.sa-spark--attention` ;
  - `.sa-person` (avatar + nom + ligne secondaire), `.sa-item` / `.sa-item__icon` (icône d'objet encadrée) ;
  - `.sa-rows` (`--2` pour deux colonnes), `.sa-row` (`--action`) : lignes icône + texte + jauge ;
  - `.sa-tasks` / `.sa-task` (`--highlight`, `__kicker`, `__title`, `__meta`, `__cta`) : panneau « À traiter » ;
  - `.sa-table-wrap--flush` : tableau posé dans une carte ; `.sa-table-foot` : bandeau gris.
- **Jauges** : `.sa-progress` navy, `--mid` grise (40 à 60 %), `--attention` bleue (< 40 %). `--target: 50%` dans le `style` dessine un repère vertical, à légender à côté.
- **Graphiques** (`charts.js`) : deux séries = colonnes empilées (série 2 en bas, en bleu pâle). La période la plus haute reçoit `is-max` (navy + Saref Blue). Au-dessus du graphique, des chiffres-résumés : total de chaque série et « Période la plus forte ». L'info-bulle montre la période en titre, puis une ligne par série.

Le détail visuel de chaque variante est sur `/design-system/`.

## À faire / à ne pas faire

| ✅ À faire | ❌ À ne pas faire |
|---|---|
| Un seul bouton plein par écran | Plusieurs boutons principaux côte à côte |
| Tokens `--sa-*` pour toute valeur | Hex, polices ou rayons en dur |
| Logo depuis `static/brand/` | Logo recomposé en texte (« Saref <span>Academy</span> ») |
| Vert pour « validé, atteint » | Vert ou turquoise en fond sous du texte blanc |
| États vides avec une action | Le même message vide répété deux fois sur un écran |
| Chiffres réels et vérifiables | Témoignages inventés, « 500+ » non prouvé |

## Ajouter ou modifier un composant

1. Vérifier sur `/design-system/` qu'aucun composant existant ne convient (une variante vaut mieux qu'un nouveau composant).
2. L'écrire dans `components.css` avec des tokens uniquement, préfixe `.sa-`, nommage BEM léger.
3. Prévoir les états : hover, focus-visible, disabled, erreur ou chargement si pertinent, et le mode `.sa-app`.
4. L'ajouter à `templates/design_system/index.html` et au tableau ci-dessus.
5. Vérifier desktop 1440 px et mobile 390 px, au clavier, et le contraste.

## Décisions ouvertes (à valider avec Bestbee)

- Couleurs sémantiques (erreur, avertissement) : absentes de la charte, proposées ici.
- Rôle exact du jaune lime en interface.
- Direction photo : la page de la charte (p. 42) est vide.
- Étiquette de contraste erronée p. 33 de la charte.

### Listes, compte et actions (espaces connectés)

- **Pages de liste** : une seule carte `.sa-card.sa-card--list` : en-tête (titre + `sa-badge` du total, légende), onglets avec `sa-tabs__count` (compteur actif en Saref Blue), recherche, puis `sa-table-wrap--flush`. Plus de grilles de cartes pour les formations, formateurs, vagues ou candidatures.
- **Cellule principale** : `.sa-item` avec `.sa-thumb` (miniature 48 × 36 de la formation) ou `.sa-item__icon`, puis `.sa-person__name` / `.sa-person__sub`.
- **Action de ligne** : l'action principale est un bouton bleu `sa-btn sa-btn--sm` ; les actions secondaires sont des boutons ronds `sa-btn--secondary sa-btn--round` avec `aria-label`.
- **Accès au compte** : un seul point d'entrée, la carte profil en bas du menu (`partials/app/profil.html`). Un clic ouvre le menu `.sa-menu` (Mon profil, Aide et contact, Se déconnecter). Plus d'avatar dans la barre du haut ni de lien « Mon compte » dans le menu.
- **Carte d'astuce** `.sa-tip` (bloc `app_nav_foot`) : au-dessus de la carte profil, un conseil utile à l'espace (raccourci <kbd>/</kbd>, contact de l'équipe).
- **Bandeau** `.sa-card.sa-banner` : icône (`.sa-banner__icon`, variantes `--success` / `--danger`), texte (`.sa-banner__body`) et action à droite ; sert au résultat final d'une formation.
- **Fiches formation** : la rangée de chiffres clés `.sa-dash__kpis` ouvre la page (modules, chapitres, part activée, prix ou étudiants), puis le programme et la colonne d'informations.
