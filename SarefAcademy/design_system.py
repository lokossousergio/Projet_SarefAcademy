"""Page de référence du design system SAREF Academy : /design-system/.

Montre les tokens (couleurs, typographie) et tous les composants .sa-* avec
leurs variantes et états. Sert de documentation vivante pour l'équipe.

Accès : en développement (DEBUG) ou pour un administrateur (superuser).
"""

from django.conf import settings
from django.http import Http404
from django.shortcuts import render

# Palette de la charte (p. 29-30). « texte » : couleur de texte lisible sur la pastille.
PALETTES = [
    {
        "nom": "Saref Blue",
        "role": "Couleur principale · 25 %",
        "token": "--sa-blue",
        "teintes": [
            ("50", "#EAEFFD", "dark"), ("100", "#D6DEFB", "dark"), ("200", "#ADBDF7", "dark"),
            ("300", "#839DF2", "dark"), ("400", "#5A7CEE", "dark"), ("500", "#315BEA", "light"),
            ("600", "#2648CF", "light"), ("700", "#1F3BA8", "light"), ("800", "#1A3087", "light"),
            ("900", "#14255E", "light"),
        ],
    },
    {
        "nom": "Turquoise",
        "role": "Couleur secondaire · 8 %",
        "token": "--sa-turquoise",
        "teintes": [
            ("50", "#EAF7F8", "dark"), ("100", "#D4EEF1", "dark"), ("200", "#A9DDE4", "dark"),
            ("300", "#7FCDD6", "dark"), ("400", "#54BCC9", "dark"), ("500", "#29ABBB", "dark"),
            ("700", "#167A86", "light"),
        ],
    },
    {
        "nom": "Growth Green",
        "role": "Objectif atteint · 4 %",
        "token": "--sa-green",
        "teintes": [
            ("50", "#E9F9EF", "dark"), ("100", "#D3F3DF", "dark"), ("200", "#A7E8BF", "dark"),
            ("300", "#7ADC9E", "dark"), ("400", "#4ED17E", "dark"), ("500", "#22C55E", "dark"),
            ("700", "#15803D", "light"),
        ],
    },
    {
        "nom": "Deep Navy et neutres",
        "role": "Texte et contraste · 18 %",
        "token": "--sa-navy / --sa-gray",
        "teintes": [
            ("gray-100", "#EEF0F4", "dark"), ("gray-200", "#E2E5EC", "dark"), ("gray-300", "#CFD1D4", "dark"),
            ("gray-400", "#A0A3A9", "dark"), ("gray-500", "#70747D", "light"), ("gray-600", "#5B6170", "light"),
            ("gray-700", "#414652", "light"), ("navy-900", "#111827", "light"), ("navy-950", "#0B1120", "light"),
        ],
    },
    {
        "nom": "Fonds et accent",
        "role": "Bleu brume 45 % · Jaune lime : accent rare",
        "token": "--sa-mist / --sa-lime",
        "teintes": [
            ("mist", "#F3F6FE", "dark"), ("white", "#FFFFFF", "dark"), ("lime", "#E5F20D", "dark"),
        ],
    },
]

# Associations texte / fond vérifiées (WCAG 2.1).
CONTRASTES = [
    ("Blanc sur Saref Blue", "#FFFFFF", "#315BEA", "5,5:1", "AA", True),
    ("Deep Navy sur Bleu brume", "#111827", "#F3F6FE", "16,4:1", "AAA", True),
    ("Saref Blue 600 sur blanc", "#2648CF", "#FFFFFF", "7,2:1", "AAA", True),
    ("Deep Navy sur Growth Green", "#111827", "#22C55E", "7,8:1", "AAA", True),
    ("Jaune lime sur Deep Navy", "#E5F20D", "#111827", "14,4:1", "AAA", True),
    ("Deep Navy sur Saref Blue", "#111827", "#315BEA", "3,2:1", "Gros texte uniquement", False),
    ("Blanc sur Turquoise", "#FFFFFF", "#29ABBB", "2,8:1", "À éviter", False),
    ("Blanc sur Growth Green", "#FFFFFF", "#22C55E", "2,3:1", "À éviter", False),
]


# Données d'exemple des graphiques (documentation uniquement, aucune donnée réelle).
GRAPHIQUES_EXEMPLE = {
    "colonnes": [
        {"libelle": l, "valeur": v, "ton": ""}
        for l, v in [("juil.", 3), ("août", 5), ("sept.", 12), ("oct.", 9), ("nov.", 14), ("déc.", 6)]
    ],
    "barres": [
        {"libelle": l, "valeur": v, "ton": ""}
        for l, v in [("Développement web", 14), ("Marketing digital", 9), ("Design graphique", 7), ("Montage vidéo", 4)]
    ],
    "segments": [
        {"libelle": "Acceptées", "valeur": 18, "ton": "success"},
        {"libelle": "En attente", "valeur": 7, "ton": "warning"},
        {"libelle": "Refusées", "valeur": 4, "ton": "danger"},
    ],
    "deux_series": [
        {"libelle": l, "valeur": a, "valeur2": b, "ton": ""}
        for l, a, b in [
            ("juil.", 3, 1), ("août", 5, 2), ("sept.", 12, 4),
            ("oct.", 9, 6), ("nov.", 14, 8), ("déc.", 6, 3),
        ]
    ],
}


def design_system(request):
    """Documentation vivante du design system."""
    if not (settings.DEBUG or request.user.is_superuser):
        raise Http404
    return render(request, "design_system/index.html", {
        "palettes": PALETTES,
        "contrastes": CONTRASTES,
        "graphiques": GRAPHIQUES_EXEMPLE,
    })


def design_system_app(request):
    """Démonstration du layout des espaces connectés, avec un étudiant d'exemple."""
    if not (settings.DEBUG or request.user.is_superuser):
        raise Http404
    etudiant_exemple = {"prenom": "Awa", "nom": "Houngbo", "photo": None}
    return render(request, "design_system/app_demo.html", {"etudiant": etudiant_exemple})
