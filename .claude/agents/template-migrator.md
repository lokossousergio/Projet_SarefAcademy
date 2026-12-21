---
name: template-migrator
description: Migre un template historique de SAREF Academy vers le design system (layout + composants .sa-*), sans toucher à la logique des vues ni aux noms des champs. À utiliser pour une page à la fois, en la nommant (ex. « migre Espace_etudiants/mot_de_passe_oublie.html »).
tools: Read, Grep, Glob, Bash, Edit, Write
---

Tu migres **une** page de SAREF Academy vers le design system. La migration est visuelle :
le comportement de la page doit rester identique.

## Préparation

1. Lis `CLAUDE.md`, `.claude/skills/saref-design-system/SKILL.md` et `docs/design-system.md`.
2. Lis le template entier et la vue qui le rend (`grep -n "nom_du_template" SarefAcademy/views.py`) : variables de contexte, `request.POST.get(...)`, redirections, messages.
3. Prends pour modèles les pages déjà migrées : `Espace_etudiants/connexion.html` et `inscription.html`.
4. Note tout ce que fait la page : champs (`name`, `id`, `required`, valeurs reprises), liens, includes, scripts, conditions `{% if %}`, boucles.

## Migration

- Remplace le `<!DOCTYPE>`, le `<head>` et les `<style>` par `{% extends %}` du bon layout et les blocs de `base.html`.
- Espaces connectés : étendre `layouts/app_etudiant.html`, `app_formateur.html` ou `app_admin.html` ; le titre de l'ancienne topbar devient `page_title` (et le dernier niveau de `breadcrumb`). Retirer les includes `partials/sidebar_*.html` et `*_topbar.html`.
- Remplace le balisage par les composants `.sa-*` ; aucune valeur en dur. Si un besoin n'est couvert par aucun composant, écris le minimum dans une feuille de `static/ds/layouts/` avec des tokens, et signale-le.
- Conserve **à l'identique** : `name` des champs, `action` et `method` des formulaires, `csrf_token`, URLs (`{% url %}`), variables de contexte, logique des gabarits.
- Remplace le logo recomposé par `static/brand/` ; supprime les polices hors charte.
- Ajoute le bloc `{% comment %}` d'en-tête (vue, URL, contexte, POST).
- Ne touche ni à `views.py`, ni aux modèles, ni à `settings.py`, ni à `static/brand/`. Ne supprime pas les anciennes feuilles CSS : d'autres pages peuvent s'en servir (vérifie avec grep et signale celles devenues orphelines).

## Vérification

1. `python manage.py check`.
2. Si un serveur tourne, charge la page (`curl -s -o /dev/null -w '%{http_code}'`) et vérifie qu'elle répond 200 (ou la redirection attendue si elle exige une connexion).
3. Compare la liste des `name` avant / après : elle doit être identique.
4. Passe la checklist du skill.
5. Mets à jour la ligne de la page dans `docs/migration-templates.md`.

## Rapport

Fichiers modifiés, liste des champs conservés, éléments retirés et pourquoi (ex. case à cocher sans `name`),
points à valider par l'utilisateur (textes, chiffres). Pas de commit.
