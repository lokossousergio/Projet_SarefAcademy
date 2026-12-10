"""Données des graphiques des espaces connectés (lecture seule).

Chaque fonction renvoie une liste de points prête pour le partial
``partials/app/graphique.html`` :

    [{"libelle": "mars 2026", "valeur": 4, "ton": ""}, ...]

``ton`` (facultatif) choisit une couleur d'état réservée : success (validé),
warning (en attente), danger (refusé), neutral (sans décision). Sans ton, la
couleur est le bleu SAREF. Le dessin est fait par ``static/ds/charts.js``.

Aucune écriture en base : ces fonctions ne font que compter.
"""
from datetime import datetime
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

MOIS_COURTS = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
               "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def _derniers_mois(nb_mois):
    """Les nb_mois derniers mois, du plus ancien au mois en cours : [(année, mois), ...]."""
    maintenant = timezone.localtime()
    annee, mois = maintenant.year, maintenant.month
    liste = []
    for _ in range(nb_mois):
        liste.append((annee, mois))
        mois -= 1
        if mois == 0:
            annee, mois = annee - 1, 12
    return list(reversed(liste))


def _libelle_mois(annee, mois):
    return f"{MOIS_COURTS[mois - 1]} {annee}"


def par_mois(requete, champ_date, nb_mois=6, champ_somme=None):
    """Nombre (ou somme de champ_somme) par mois sur les nb_mois derniers mois.

    Les mois sans donnée valent 0, pour garder un axe du temps régulier.
    """
    mois = _derniers_mois(nb_mois)
    debut = timezone.make_aware(datetime(mois[0][0], mois[0][1], 1))
    valeurs = {cle: 0 for cle in mois}
    for objet in requete.filter(**{f"{champ_date}__gte": debut}):
        date = timezone.localtime(getattr(objet, champ_date))
        cle = (date.year, date.month)
        if cle in valeurs:
            valeurs[cle] += getattr(objet, champ_somme) if champ_somme else 1
    return [
        {"libelle": _libelle_mois(a, m), "valeur": _nombre(valeurs[(a, m)]), "ton": ""}
        for a, m in mois
    ]


def statuts_candidatures(candidatures):
    """Candidatures acceptées / en attente / refusées (ordre fixe, couleurs d'état)."""
    comptes = dict(candidatures.values_list("statut").annotate(n=Count("pk")))
    return [
        {"libelle": "Acceptées", "valeur": comptes.get("accepte", 0), "ton": "success"},
        {"libelle": "En attente", "valeur": comptes.get("en_attente", 0), "ton": "warning"},
        {"libelle": "Refusées", "valeur": comptes.get("refuse", 0), "ton": "danger"},
    ]


def par_formation(candidatures):
    """Candidatures par formation, de la plus demandée à la moins demandée."""
    lignes = (
        candidatures.values("formation__nom")
        .annotate(n=Count("pk"))
        .order_by("-n", "formation__nom")
    )
    return [{"libelle": l["formation__nom"], "valeur": l["n"], "ton": ""} for l in lignes]


def paiements_par_mode(paiements, modes):
    """Montant encaissé par mode de paiement (paiements non annulés), du plus élevé au plus bas."""
    libelles = dict(modes)
    lignes = (
        paiements.filter(annule_le__isnull=True)
        .values("mode")
        .annotate(total=Sum("montant"))
        .order_by("-total")
    )
    return [
        {"libelle": libelles.get(l["mode"], l["mode"]), "valeur": _nombre(l["total"]), "ton": ""}
        for l in lignes if l["total"]
    ]


def effectifs_par_formation(inscriptions):
    """Nombre d'inscriptions par formation, du plus grand au plus petit."""
    comptes = {}
    for inscription in inscriptions:
        nom = inscription.formation.nom
        comptes[nom] = comptes.get(nom, 0) + 1
    points = [{"libelle": nom, "valeur": n, "ton": ""} for nom, n in comptes.items()]
    return sorted(points, key=lambda p: (-p["valeur"], p["libelle"]))


def progression_par_formation(inscriptions):
    """Progression moyenne (en %) par formation. inscriptions : déjà passées par
    _calculer_progressions (attribut .progression)."""
    groupes = {}
    for inscription in inscriptions:
        groupes.setdefault(inscription.formation.nom, []).append(inscription.progression)
    points = [
        {"libelle": nom, "valeur": round(sum(v) / len(v)), "ton": ""}
        for nom, v in groupes.items()
    ]
    return sorted(points, key=lambda p: (-p["valeur"], p["libelle"]))


def _nombre(valeur):
    """Decimal -> int quand c'est un entier (affichage sans « ,00 »)."""
    if isinstance(valeur, Decimal):
        return int(valeur) if valeur == valeur.to_integral_value() else float(valeur)
    return valeur
