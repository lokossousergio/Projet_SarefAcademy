# SAREF Academy — instructions pour les agents IA

Plateforme de formation en ligne (Bénin) : site public, candidatures, espaces
**étudiant**, **formateur** et **administration**. Django 5.2, une seule app
(`SarefAcademy`), templates Django + Bootstrap 5.3, SQLite en dev.

Langue du projet : **français partout** (code, noms de variables, commentaires,
textes d'interface, messages de commit). Garder ce style.

## Commandes

```bash
source venv/bin/activate            # ou créer : python3 -m venv venv && pip install -r requirements.txt
python manage.py check              # à lancer après toute modification Python ou d'URL
python manage.py runserver          # http://127.0.0.1:8000/
python manage.py charger_donnees_demo   # données de démo (si base vide)
```

- Référence visuelle du design system : **http://127.0.0.1:8000/design-system/** (DEBUG ou superuser).
- Pas de suite de tests automatisés pour l'instant : vérifier par `check` + rendu dans le navigateur (desktop 1440 px et mobile 390 px).

## Architecture

```
Projet_SarefAcademy/        réglages Django (settings.py, urls.py racine, robots.txt)
SarefAcademy/
  models.py                 Formation, Modules, Chapitres, Etudiants, Candidats, Paiement, ConfigVague...
  views.py                  toutes les vues (≈ 4 100 lignes, sections numérotées en commentaire)
  design_system.py          vue de la page /design-system/
  urls.py                   routes, groupées par espace
  emails.py                 envoi via l'API Brevo
  templates/
    base.html               gabarit racine (head, polices, design system, modale de messages)
    layouts/                public.html (navbar + footer) · auth.html (écran partagé)
                            erreur.html (404 et 500, rendu sans request ni base)
                            app.html + app_etudiant / app_formateur / app_admin (espaces connectés)
    design_system/          documentation vivante des composants
    partials/               navbar, footer, sidebars, topbars, modales
    Espace_etudiants/       connexion, inscription, mot de passe oublié
    etudiant/ formateur/ administration/   espaces connectés
    formations/             6 pages de formation (contenu statique)
  static/
    brand/                  logos et favicon OFFICIELS (ne jamais modifier à la main)
    ds/                     DESIGN SYSTEM : tokens, base, composants, pont Bootstrap, layouts
    css/ js/                feuilles et scripts historiques (en cours de migration)
docs/                       design-system.md, migration-templates.md
.claude/                    agents et skills de ce projet
```

Authentification : l'étudiant est en session (`etudiant_requis`), le formateur
en session séparée (`formateur_requis`), l'admin est un superuser Django
(`admin_requis`). Les trois peuvent être connectés en même temps.

## Design system — règles obligatoires

Source : charte graphique SAREF Academy v1.0 (Bestbee). Détails : `docs/design-system.md`.

1. **Toute nouvelle page** étend un layout : `"layouts/public.html"`, `"layouts/auth.html"`, ou pour un espace connecté `"layouts/app_etudiant.html"` / `"app_formateur.html"` / `"app_admin.html"` (jamais `app.html` directement). Jamais de `<!DOCTYPE>` ni de `<head>` recopié. Démo : `/design-system/app/`.
2. **Aucune valeur en dur** : couleurs, polices, rayons, ombres, espacements viennent des tokens `--sa-*` de `static/ds/tokens.css`. Pas de nouveau hex, pas de `style="..."` sauf exception documentée.
3. **Composants `.sa-*`** de `static/ds/components.css` (bouton, champ, carte, badge, alerte, état vide, stat, progression, étapes, tableau, onglets...). Vérifier la page `/design-system/` avant d'en créer un ; tout nouveau composant y est ajouté.
4. **Deux polices seulement** : Poppins (titres, chiffres clés) et Inter (texte). Plus de Baloo 2, Plus Jakarta Sans, Sora, Lexend, Outfit dans le code nouveau.
5. **Logo** : uniquement les fichiers de `static/brand/` via `<img>`. Ne jamais écrire « Saref Academy » en texte stylé à la place du logo. Négatif sur fond foncé.
6. **Couleurs** : Saref Blue `#315BEA` = actions et liens. Vert = « atteint / validé » uniquement, jamais en fond sous du texte blanc. Jaune lime : badge « Nouveau » sur navy uniquement.
7. **Deux modes** : site public = mode par défaut (esprit Apple : aéré, boutons pilule) ; espaces connectés = `class="sa-app"` (esprit Linear / shadcn : dense, coins 8 px).
8. **Accessibilité** : libellé visible pour chaque champ, `aria-invalid` + message relié par `aria-describedby`, cibles tactiles ≥ 44 px sur mobile, contraste AA, `alt` sur les images, une seule `<h1>` par page.
9. **Ton** (charte p. 7-8) : phrases courtes, verbes d'action, **chiffres réels et vérifiables**, aucune promesse impossible, aucun faux témoignage.

## Conventions de code

- En-tête de chaque template : bloc `{% comment %}` avec la vue, l'URL, les variables reçues et les champs POST (voir les templates existants).
- Les formulaires gardent les **mêmes `name`** que ceux lus par la vue : vérifier `request.POST.get(...)` dans `views.py` avant de toucher à un formulaire.
- Messages d'erreur sous un champ : `<p class="sa-error" id="{id}-error" hidden></p>` — `static/js/form_validation.js` le remplit.
- Messages Django (`messages.success/error`) : affichés par `partials/feedback_modal.html`, déjà inclus dans `base.html`.
- Mots de passe affichables : `data-toggle-password="#id"` (géré par `static/ds/ds.js`).

## État de la migration

Le site est en migration progressive vers le design system. Les pages
historiques ont encore leur propre `<head>`, leurs `<style>` et leurs polices.
Suivi page par page : **`docs/migration-templates.md`**. Ne pas mélanger
ancien et nouveau dans une même page : une page est migrée entièrement ou pas.

## À ne pas faire sans demander

- Modifier `settings.py` (le `.gitignore` l'exclut : il diffère selon les postes), les modèles ou les migrations.
- Changer la logique des vues en migrant un template (la migration est visuelle).
- Commiter ou pousser : l'utilisateur relit le diff d'abord. Branche de travail actuelle : `feat/design`.
- Toucher aux fichiers de `static/brand/` (exportés depuis la charte).

## Agents et skills du projet

- Skill `saref-design-system` (`.claude/skills/`) : à charger pour toute tâche d'interface.
- Agent `ui-reviewer` : relit un template ou une feuille CSS contre les règles ci-dessus (lecture seule).
- Agent `template-migrator` : migre une page historique vers un layout et les composants `.sa-*`.
