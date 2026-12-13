# Migration des templates vers le design system

Une page est **migrée** quand elle étend un layout, n'a plus de `<head>` ni de
`<style>` propres et n'utilise que les tokens et composants `.sa-*`.
Règle : une page est migrée entièrement ou pas du tout. Agent : `template-migrator`.

Légende : ✅ migrée · 🟡 partielle (logo ou couleurs alignés seulement) · ⬜ historique

## Socle

| Fichier | État | Note |
|---|---|---|
| `base.html` | ✅ | Gabarit racine |
| `layouts/public.html` | ✅ | Navbar + footer |
| `layouts/auth.html` | ✅ | Écran partagé |
| `layouts/app.html` | ✅ | Coquille `sa-app` : menu, barre du haut, en-tête de page |
| `layouts/app_etudiant.html` · `app_formateur.html` · `app_admin.html` | ✅ | Menu et profil de chaque espace (`partials/app/`) |
| `design_system/app_demo.html` | ✅ | Démonstration, `/design-system/app/` |
| `design_system/index.html` | ✅ | Référence vivante |

## Lot 1 — Authentification (priorité haute)

| Template | État | Note |
|---|---|---|
| `Espace_etudiants/connexion.html` | ✅ | Pilote |
| `Espace_etudiants/inscription.html` | ✅ | Pilote |
| `Espace_etudiants/mot_de_passe_oublie.html` | ✅ | `sa-steps` (étape 1/2) |
| `Espace_etudiants/verifier_code.html` | ✅ | `sa-input--code`, `sa-rules` ; afficher le mot de passe via `ds.js` |
| `connexion_formateur.html` | ✅ | `auth_overline` « Espace formateur », arguments propres |
| `connexion_admin.html` | ✅ | Lien vers l'accès formateur |

## Lot 2 — Site public

| Template | État | Note |
|---|---|---|
| `index.html` | ✅ | Refonte : hero navy + index des métiers, parcours, espace étudiant, pédagogie, FAQ, contact (`site.css` + `home.css`) ; témoignages désactivés (règle 9) |
| `formations/_gabarit.html` + les 6 `formations/formation_*.html` | ✅ | Gabarit commun ; chaque page ne contient que son texte |
| `partials/site_navbar.html` · `partials/site_footer.html` | ✅ | Réécrits (`site.css`) ; newsletter factice, liens « # » et « Avis étudiants » retirés |
| `bourse_postule/candidature.html` | ✅ | `layouts/auth.html` (panneau large), `sa-steps` + `sa-choices` ; `js/candidature_formation.js` réécrit (mêmes `name`) ; `css/auth.css`, `formation.css`, `footer.css`, `candidature_formation.css` supprimés |
| `error_404.html` · `error_500.html` | ✅ | `layouts/erreur.html` + `ds/layouts/erreur.css`, fond `.sa-aurora` ; la 500 reste rendue sans request ni base ; `partials/page_erreur.html` supprimé |

## Lot 3 — Espace étudiant (`layouts/app.html`)

| Template | État |
|---|---|
| `etudiant/dashboard.html` | ✅ |
| `etudiant/formations.html` | ✅ |
| `etudiant/formation_detail.html` | ✅ |
| `etudiant/chapitre_detail.html` | ✅ |
| `etudiant/candidatures.html` | ✅ |
| `etudiant/paiements.html` | ✅ |
| `etudiant/profil.html` | ✅ |

## Lot 4 — Espace formateur (`layouts/app_formateur.html`)

Les partials historiques `partials/sidebar_formateur.html` et `partials/formateur_topbar.html` ont été supprimés (remplacés par `layouts/app_formateur.html`).

| Template | État |
|---|---|
| `formateur/dashboard.html` | ✅ |
| `formateur/formations.html` | ✅ |
| `formateur/formation_detail.html` | ✅ |
| `formateur/chapitre_detail.html` | ✅ |
| `formateur/etudiants.html` | ✅ |

## Lot 5 — Administration

Toutes les pages étendent `layouts/app_admin.html`. Les onglets filtrés par `js/filtres_ajax.js` gardent les classes `pill-tabs` / `pill` comme crochets du script (l'onglet actif est mis en forme par `aria-current`, au retour du serveur). Les fichiers qu'elles n'utilisaient plus ont été supprimés : `css/espace.css`, `css/confirmation_modal.css`, `partials/sidebar_admin.html`, `partials/admin_topbar.html` (ainsi que `css/index.css`, `css/site_navbar.css`, `css/site_footer.css` côté site public).

| Template | État |
|---|---|
| `administration/dashboard.html` | ✅ |
| `administration/candidatures.html` · `candidature_detail.html` | ✅ |
| `administration/etudiants.html` · `etudiant_detail.html` | ✅ |
| `administration/formateurs.html` · `formateur_detail.html` | ✅ |
| `administration/formations.html` · `formation_detail.html` · `chapitre_detail.html` | ✅ |
| `administration/vagues.html` · `vague_inscription.html` · `vague_archive.html` | ✅ |
| `administration/configuration_initiale.html` · `configuration_vague.html` | ✅ |
| `administration/finance.html` · `resultats.html` · `organisation.html` · `mon_compte.html` | ✅ |

## Partials

| Partial | État | Note |
|---|---|---|
| `feedback_modal.html` | 🟡 | Logo officiel |
| `sidebar_*.html` · `*_topbar.html` | ✅ | Supprimés : remplacés par `layouts/app_*.html` |
| `modale_paiement.html` · `modale_resultat.html` · `choix_etudiant.html` | ✅ | Mode `sa-app`, mêmes ids et `name` ; l'ouverture automatique (`?payer=`) attend `DOMContentLoaded` (Bootstrap en `defer`) |
| `video_player.html` | ⬜ | |
| `phone_input_*.html` · `form_validation_scripts.html` | ✅ | Comportement partagé, compatible |

## Hors périmètre

`emails/*.html` (styles en ligne imposés par les clients mail) et
`google6c9a8cb320752418.html` (vérification Search Console).
