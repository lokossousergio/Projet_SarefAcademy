"""Données des graphiques des espaces connectés (lecture seule).

Chaque fonction renvoie une liste de points prête pour le partial
``partials/app/graphique.html`` :

    [{"libelle": "mars 2026", "valeur": 4, "ton": ""}, ...]

``ton`` (facultatif) choisit une couleur d'état réservée : success (validé),
warning (en attente), danger (refusé), neutral (sans décision). Sans ton, la
couleur est le bleu SAREF. Le dessin est fait par ``static/ds/charts.js``.

Les graphiques à deux séries (candidatures et chapitres terminés) ajoutent une
clé ``valeur2`` à chaque point : le même axe des valeurs (ce sont deux comptes).

Aucune écriture en base : ces fonctions ne font que compter.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

MOIS_COURTS = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
               "juil.", "août", "sept.", "oct.", "nov.", "déc.")
JOURS_COURTS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")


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


def _mois_jusqu_a(premiere, maintenant):
    """Tous les mois du mois de « premiere » au mois de « maintenant » (inclus)."""
    annee, mois = premiere.year, premiere.month
    liste = []
    while (annee, mois) <= (maintenant.year, maintenant.month):
        liste.append((annee, mois))
        mois += 1
        if mois == 13:
            annee, mois = annee + 1, 1
    return liste


def _libelle_mois(annee, mois):
    return f"{MOIS_COURTS[mois - 1]} {annee}"


def _bornes_mois(mois):
    """1er jour du plus ancien mois de la liste (minuit, heure locale)."""
    annee, numero = mois[0]
    return timezone.make_aware(datetime(annee, numero, 1))


def debut_periode(nb_mois):
    """Début (1er jour du mois) de la période « nb_mois derniers mois ».

    Sert à filtrer les paiements sur la même période que le graphique mensuel.
    """
    return _bornes_mois(_derniers_mois(nb_mois))


def _valeurs_par_mois(requete, champ_date, mois, champ_somme=None):
    """Somme (ou compte) par (année, mois) pour les mois demandés."""
    valeurs = {cle: 0 for cle in mois}
    debut = _bornes_mois(mois)
    for objet in requete.filter(**{f"{champ_date}__gte": debut}):
        date = timezone.localtime(getattr(objet, champ_date))
        cle = (date.year, date.month)
        if cle in valeurs:
            valeurs[cle] += getattr(objet, champ_somme) if champ_somme else 1
    return valeurs


def par_mois(requete, champ_date, nb_mois=6, champ_somme=None):
    """Nombre (ou somme de champ_somme) par mois sur les nb_mois derniers mois.

    nb_mois=None correspond au filtre « Tout » : depuis le premier enregistrement
    jusqu'au mois en cours. Les mois sans donnée valent 0, pour garder un axe
    du temps régulier. Sans aucun enregistrement, la liste est vide.
    """
    if nb_mois is None:
        premiere = requete.order_by(champ_date).values_list(champ_date, flat=True).first()
        if premiere is None:
            return []
        mois = _mois_jusqu_a(timezone.localtime(premiere), timezone.localtime())
    else:
        mois = _derniers_mois(nb_mois)
    valeurs = _valeurs_par_mois(requete, champ_date, mois, champ_somme)
    return [
        {"libelle": _libelle_mois(a, m), "valeur": _nombre(valeurs[(a, m)]), "ton": ""}
        for a, m in mois
    ]


def deux_series_par_mois(requete1, champ_date1, requete2, champ_date2, nb_mois=6):
    """Deux comptes par mois, alignés sur les mêmes mois (un seul axe des valeurs).

    Chaque point porte ``valeur`` (première série) et ``valeur2`` (seconde).
    """
    mois = _derniers_mois(nb_mois)
    serie1 = _valeurs_par_mois(requete1, champ_date1, mois)
    serie2 = _valeurs_par_mois(requete2, champ_date2, mois)
    return [
        {
            "libelle": _libelle_mois(a, m),
            "valeur": _nombre(serie1[(a, m)]),
            "valeur2": _nombre(serie2[(a, m)]),
            "ton": "",
        }
        for a, m in mois
    ]


def par_jour(requete, champ_date, nb_jours=7, champ_distinct=None):
    """Nombre par jour sur les nb_jours derniers jours (aujourd'hui inclus).

    champ_distinct (ex. « candidats__etudiant_id ») compte les valeurs
    différentes chaque jour au lieu du nombre d'enregistrements.
    """
    aujourdhui = timezone.localtime().date()
    jours = [aujourdhui - timedelta(days=i) for i in range(nb_jours - 1, -1, -1)]
    debut = timezone.make_aware(datetime.combine(jours[0], time.min))
    filtre = requete.filter(**{f"{champ_date}__gte": debut})

    if champ_distinct:
        vus = {jour: set() for jour in jours}
        for quand, cle in filtre.values_list(champ_date, champ_distinct):
            jour = timezone.localtime(quand).date()
            if jour in vus:
                vus[jour].add(cle)
        valeurs = {jour: len(cles) for jour, cles in vus.items()}
    else:
        valeurs = {jour: 0 for jour in jours}
        for quand in filtre.values_list(champ_date, flat=True):
            jour = timezone.localtime(quand).date()
            if jour in valeurs:
                valeurs[jour] += 1

    return [
        {
            "libelle": f"{JOURS_COURTS[jour.weekday()]} {jour.day}",
            "valeur": valeurs[jour],
            "ton": "",
        }
        for jour in jours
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
