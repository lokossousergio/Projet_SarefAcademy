---
name: saref-design-system
description: Design system de SAREF Academy (tokens --sa-*, composants .sa-*, layouts Django, modes site et application). À charger avant toute tâche d'interface sur ce projet — créer ou modifier un template, une feuille CSS, un formulaire, une page publique ou un tableau de bord, ou migrer une page historique.
---

# Design system SAREF Academy

Référence complète : `docs/design-system.md`. Référence visuelle : `/design-system/`
(serveur lancé, DEBUG). Règles obligatoires : `AGENTS.md`, section « Design system ».

## Avant d'écrire

1. Lire le template ou la feuille visée en entier, et la vue qui le rend dans `SarefAcademy/views.py` (variables du contexte, `request.POST.get(...)`).
2. Ouvrir `static/ds/components.css` : le composant existe-t-il déjà ? Une variante vaut mieux qu'un nouveau composant.
3. Choisir le mode : page publique ou authentification = mode site ; espace connecté = `class="sa-app"` sur le `<body>` (bloc `body_class`).

## Squelette d'une page

```django
{% extends "layouts/public.html" %}   {# ou "layouts/auth.html" #}
{% load static %}
{% comment %}
  Vue : views.ma_vue · URL : /chemin/ (name="...")
  Contexte : variable1, variable2
  POST : champ1, champ2
{% endcomment %}
{% block title %}Titre court{% endblock %}
{% block description %}Une phrase pour les moteurs de recherche.{% endblock %}
{% block content %}
<section class="sa-section">
  <div class="sa-container sa-stack">
    <p class="sa-overline">Rubrique</p>
    <h1>Un seul h1, verbe d'action</h1>
    <p class="sa-lead">Phrase courte.</p>
  </div>
</section>
{% endblock %}
```

Blocs de `base.html` : `title`, `description`, `meta`, `layout_styles`, `styles`,
`body_class`, `body`, `scripts`. Le layout auth ajoute `auth_overline`, `auth_title`,
`auth_lead`, `auth_points`, `panel_class`.

## Page d'un espace connecté

```django
{% extends "layouts/app_etudiant.html" %}   {# ou app_formateur / app_admin #}
{% block title %}Mes paiements{% endblock %}
{% block breadcrumb %}<li aria-current="page">Paiements</li>{% endblock %}
{% block page_title %}Mes paiements{% endblock %}        {# la seule h1 #}
{% block page_lead %}<p>Une phrase.</p>{% endblock %}      {# facultatif #}
{% block page_actions %}<a class="sa-btn" href="…">Payer</a>{% endblock %}
{% block content %}<div class="sa-stack">…</div>{% endblock %}
```

Le menu, le profil, la déconnexion et `sa-app` sont fournis par le layout : ne pas
inclure les anciens `partials/sidebar_*.html` ni `*_topbar.html`. Page sans en-tête
(lecteur de chapitre) : `{% block page_header %}{% endblock %}` et sa propre `<h1>`.
Exemple complet : `templates/design_system/app_demo.html` (`/design-system/app/`).

## Champ de formulaire (modèle à recopier)

```django
<div class="sa-field">
  <label class="sa-label" for="email">Adresse e-mail</label>
  <input class="sa-input" type="email" id="email" name="email" autocomplete="email"
         value="{{ donnees.email|default:'' }}" aria-describedby="email-error" required>
  <p class="sa-error" id="email-error" hidden></p>
</div>
```

Mot de passe : `.sa-input-group` + bouton `data-toggle-password="#id"`.
Téléphone : inclure `partials/phone_input_styles.html` (bloc `styles`) et
`partials/phone_input_scripts.html` (bloc `scripts`), champ `data-intl-phone`.

## Mémo des classes

- Mise en page : `sa-container`, `sa-section`, `sa-stack`, `sa-cluster`, `sa-grid`.
- Texte : `sa-overline`, `sa-lead`, `sa-figure`, `sa-caption`, `sa-link`.
- Actions : `sa-btn` (+ `--secondary`, `--ghost`, `--inverse`, `--danger`, `--sm`, `--lg`, `--block`, `--icon`), état `aria-busy="true"`.
- Formulaires : `sa-field`, `sa-label`, `sa-input`, `sa-select`, `sa-textarea`, `sa-help`, `sa-error`, `sa-check`, `sa-field-row`, `sa-form-actions`.
- Contenus : `sa-card` (+ `--interactive`, `--brand`, `--navy`, `--elevated`), `sa-badge`, `sa-alert`, `sa-empty`, `sa-stat`, `sa-progress`, `sa-steps`, `sa-table-wrap` > `sa-table`, `sa-tabs`, `sa-breadcrumb`, `sa-avatar`, `sa-divider`.

## Interdits

- Hex, `rgb()`, `px` de couleur, police ou rayon en dur dans un template ou une feuille ; `style="..."`.
- Une police autre que Poppins / Inter.
- Le nom « Saref Academy » composé en texte à la place du logo (`static/brand/`).
- Texte blanc sur vert ou turquoise ; jaune lime ailleurs que sur navy.
- Chiffres, témoignages ou promesses non vérifiables.
- Changer un `name` de champ ou la logique d'une vue pendant une migration visuelle.

## Avant de rendre la main

- [ ] `python manage.py check` passe.
- [ ] Page rendue en 1440 px et 390 px, sans débordement horizontal ni erreur console.
- [ ] Une seule `<h1>` ; chaque champ a un `<label>` ; erreurs reliées par `aria-describedby`.
- [ ] Navigation au clavier : focus visible partout.
- [ ] Aucune valeur en dur ajoutée (`grep -nE '#[0-9a-fA-F]{3,6}\b|style="' fichier`).
- [ ] Nouveau composant ? Ajouté à `templates/design_system/index.html` et à `docs/design-system.md`.
- [ ] `docs/migration-templates.md` mis à jour si une page a été migrée.
- [ ] Pas de commit : l'utilisateur relit le diff.
