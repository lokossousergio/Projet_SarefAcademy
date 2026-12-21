"""Vues de SAREF Academy.

Organisation du fichier (dans l'ordre) :
  1. Réglages et petits outils (validation des champs et des fichiers)
  2. Connexions : sessions séparées admin / formateur / étudiant
  3. Règles métier communes (candidatures, vagues, progression, finances)
  4. Pages publiques
  5. Connexion et déconnexion (admin et formateur)
  6. Candidature en ligne
  7. Compte étudiant : connexion, inscription, mot de passe oublié
  8. Espace formateur
  9. Espace étudiant
 10. Administration : vagues, tableau de bord, candidatures, étudiants
 11. Administration : finance et résultats
 12. Administration : formations, modules, chapitres et formateurs
 13. Administration : page d'une vague et dossier d'un apprenant
 14. Administration : mon compte, pages d'erreur

Règles de sécurité appliquées partout :
  - chaque page privée est protégée par un décorateur (etudiant_requis,
    formateur_requis, admin_requis) ;
  - un objet est toujours cherché AVEC son propriétaire (ex. la candidature
    de l'étudiant connecté) : impossible d'agir sur les données d'un autre ;
  - tout ce qui vient d'un formulaire est vérifié côté serveur, même si la
    page le vérifie déjà en JavaScript ;
  - les opérations sensibles (paiement, décision, archivage...) se font dans
    une transaction avec un verrou, pour éviter les doubles enregistrements.
"""

import re
import secrets
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from functools import wraps
from urllib.parse import quote, urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.http import url_has_allowed_host_and_scheme

from . import graphiques
from .emails import EnvoiEmailErreur, envoyer_email
from .phone_numbers import normaliser_telephone
from .models import (
    Admin,
    Archive,
    Candidats,
    ChapitreTermine,
    Chapitres,
    ConfigVague,
    Etudiants,
    Formateurs,
    Formation,
    Modules,
    Notification,
    Paiement,
    Resultat,
)


# =============================================================================
# 1. Réglages et petits outils
# =============================================================================

MO = 1024 * 1024  # un mégaoctet, en octets

TAILLE_MAX_CV = 2 * MO
TAILLE_MAX_PHOTO = 2 * MO
TAILLE_MAX_ATTESTATION = 5 * MO
TAILLE_MAX_SUPPORT_PDF = 20 * MO

# Motivation d'une candidature : nombre de caractères autorisés.
# Années acceptées pour les dates saisies (vagues, paiements).
ANNEE_MIN = 2000
ANNEE_MAX = 2100

MOTIVATION_MIN = 40
MOTIVATION_MAX = 150

# Types d'images acceptés pour les photos (pas de SVG : il peut contenir du code).
TYPES_IMAGES = ("image/jpeg", "image/png", "image/webp", "image/gif")

# Valeurs proposées dans les listes « Niveau d'études » (candidature, modification).
NIVEAUX_ETUDES_FORMULAIRE = (
    "Baccalauréat", "Bac +1", "Bac +2 (BTS, DUT...)", "Licence (Bac +3)",
    "Master (Bac +5)", "Doctorat (Bac +8)", "Autre",
)

# Valeurs reconnues par la liste du profil (dont d'anciennes écritures).
NIVEAUX_ETUDES_RECONNUS = NIVEAUX_ETUDES_FORMULAIRE + (
    "Bac", "Bac +2", "Licence", "Bac +3", "Master", "Bac +5", "Doctorat",
)


def mot_de_passe_valide(valeur):
    """Règle du site : au moins 8 caractères, une lettre et un chiffre."""
    a_une_lettre = any(c.isalpha() for c in valeur)
    a_un_chiffre = any(c.isdigit() for c in valeur)
    return len(valeur) >= 8 and a_une_lettre and a_un_chiffre


# Nom ou prénom d'une personne : lettres (accents compris), espaces,
# apostrophe, point et tiret ; commence par une lettre ; 2 à 100 caractères.
# [^\W\d_] veut dire « une lettre ». Même règle que static/js/form_validation.js.
REGEX_NOM_PERSONNE = re.compile(r"[^\W\d_](?:[^\W\d_]|[ '’.-]){1,99}")


def nom_personne_valide(valeur):
    """True si valeur est un nom ou un prénom acceptable (ex. « N'Dri Jean-Marc »)."""
    return bool(REGEX_NOM_PERSONNE.fullmatch(valeur or ""))


def _afficher_erreurs(request, erreurs):
    """Affiche chaque erreur dans la modale de messages."""
    for erreur in erreurs:
        messages.error(request, erreur)


def _lire_entier(texte):
    """Retourne le nombre entier écrit dans texte, ou None s'il n'est pas valide.

    Sert à lire un identifiant envoyé par un formulaire (ex. « 12 »). On
    n'accepte que des chiffres : pas de signe, pas d'espace, pas de lettre.
    """
    texte = str(texte or "").strip()
    if re.fullmatch(r"[0-9]{1,18}", texte):
        return int(texte)
    return None


def _lire_prix(texte):
    """Lit un montant positif (ex. « 150 000 » ou « 99,50 »), ou retourne None.

    Les espaces sont retirés et la virgule devient un point. On contrôle le
    format avant la conversion, car Decimal accepterait aussi « NaN » ou « 1e3 ».
    """
    texte = re.sub(r"\s", "", texte or "").replace(",", ".")
    if re.fullmatch(r"[0-9]{1,8}(\.[0-9]{1,2})?", texte):
        return Decimal(texte)
    return None


def _fcfa(montant):
    """Écrit un montant lisiblement : 150000 -> « 150 000 »."""
    return f"{montant:,.0f}".replace(",", " ")


def _nettoyer_motivation(texte):
    """Remplace les espaces et retours à la ligne en trop par un seul espace."""
    return " ".join((texte or "").split())


def _erreur_motivation(motivation):
    """Message d'erreur si la motivation est trop courte ou trop longue, sinon None."""
    if len(motivation) < MOTIVATION_MIN:
        return f"Présentez votre motivation en {MOTIVATION_MIN} caractères minimum."
    if len(motivation) > MOTIVATION_MAX:
        return f"Votre motivation ne doit pas dépasser {MOTIVATION_MAX} caractères."
    return None


def _erreur_pdf(fichier, taille_max, nom="Le fichier"):
    """Vérifie un fichier PDF envoyé. Retourne un message d'erreur, ou None s'il est valide.

    On contrôle l'extension ET le début du fichier : un vrai PDF contient
    « %PDF » dans ses premiers octets. Un fichier renommé en .pdf est refusé.
    """
    if fichier.size > taille_max:
        return f"{nom} ne doit pas dépasser {taille_max // MO} Mo."
    debut = fichier.read(1024)
    fichier.seek(0)  # on revient au début pour que Django enregistre tout le fichier
    if not fichier.name.lower().endswith(".pdf") or b"%PDF" not in debut:
        return f"{nom} doit être un fichier PDF."
    return None


def _lire_lien_video(texte):
    """Lit le lien vidéo d'un chapitre. Retourne (lien ou None, message d'erreur ou None).

    Seuls les liens http:// ou https:// sont acceptés : un lien « javascript:… »
    serait exécuté chez l'admin ou l'étudiant qui ouvre le chapitre.
    """
    lien = (texte or "").strip()
    if not lien:
        return None, None
    morceaux = urlparse(lien)
    if morceaux.scheme.lower() not in ("http", "https") or not morceaux.netloc or len(lien) > 500:
        return None, "Le lien vidéo doit être une adresse web commençant par http:// ou https:// (500 caractères maximum)."
    return lien, None


def _erreur_image(fichier, nom="L’image"):
    """Vérifie une photo envoyée (JPG, PNG, WEBP ou GIF, 2 Mo maximum)."""
    if fichier.content_type not in TYPES_IMAGES:
        return f"{nom} doit être au format JPG, PNG, WEBP ou GIF."
    if fichier.size > TAILLE_MAX_PHOTO:
        return f"{nom} ne doit pas dépasser 2 Mo."
    return None


def _lien_next(request):
    """Adresse de retour après connexion (?next=...), seulement si elle est sur notre site.

    Sans ce contrôle, un pirate pourrait envoyer un lien de connexion qui
    redirige ensuite vers son propre site.
    """
    lien = request.POST.get("next") or request.GET.get("next")
    if lien and url_has_allowed_host_and_scheme(lien, allowed_hosts={request.get_host()}):
        return lien
    return None


def _lien_whatsapp(telephone, message="", indicatif_par_defaut=""):
    """Construit un lien wa.me à partir d'un numéro saisi librement.

    - seuls les chiffres sont gardés (« +229 90 00 » -> « 2299000 ») ;
    - le préfixe international « 00 » est retiré ;
    - indicatif_par_defaut est ajouté devant un numéro local (ex. « 229 »).
    Retourne "" si le numéro est trop court pour être valable.
    """
    chiffres = "".join(c for c in telephone if c.isdigit())
    if chiffres.startswith("00"):
        chiffres = chiffres[2:]
    elif indicatif_par_defaut and not chiffres.startswith(indicatif_par_defaut) and len(chiffres) <= 10:
        chiffres = indicatif_par_defaut + chiffres
    if len(chiffres) < 8:
        return ""
    lien = f"https://wa.me/{chiffres}"
    if message:
        lien += f"?text={quote(message)}"
    return lien


def _supprimer_fichier_apres_enregistrement(fichier):
    """Efface un ancien fichier du disque, une fois la transaction validée.

    Si l'enregistrement en base échoue, le fichier est gardé. Si l'effacement
    échoue, l'enregistrement reste valable (robust=True).
    """
    if fichier:
        stockage, nom = fichier.storage, fichier.name
        transaction.on_commit(lambda: stockage.delete(nom), robust=True)


# =============================================================================
# 2. Connexions : sessions séparées admin / formateur / étudiant
#
# Django ne permet qu'un seul utilisateur connecté par navigateur (login()).
# Pour qu'un admin, un formateur et un étudiant puissent être connectés en
# même temps dans le même navigateur :
#   - l'admin utilise la connexion Django classique (request.user) ;
#   - le formateur est mémorisé dans ses propres clés de session ;
#   - l'étudiant est mémorisé dans la clé « etudiant_id ».
# Chaque déconnexion ne retire que les clés de son espace.
# =============================================================================

SESSION_ETUDIANT_ID = "etudiant_id"
# Empreinte du mot de passe de l'étudiant au moment de la connexion : si le mot
# de passe change, les autres sessions ouvertes sur ce compte sont fermées.
SESSION_ETUDIANT_HASH = "etudiant_auth_hash"
SESSION_FORMATEUR_ID = "formateur_user_id"
SESSION_FORMATEUR_HASH = "formateur_auth_hash"
# Clés à conserver quand l'admin se connecte ou se déconnecte (login() et
# logout() de Django vident la session).
CLES_AUTRES_ESPACES = (SESSION_ETUDIANT_ID, SESSION_ETUDIANT_HASH, SESSION_FORMATEUR_ID, SESSION_FORMATEUR_HASH)


def _conserver_autres_espaces(request, action):
    """Exécute login()/logout() de Django sans déconnecter le formateur ni l'étudiant."""
    sauvegarde = {}
    for cle in CLES_AUTRES_ESPACES:
        if cle in request.session:
            sauvegarde[cle] = request.session[cle]
    action()
    for cle, valeur in sauvegarde.items():
        request.session[cle] = valeur


def _deconnecter_formateur(request):
    """Retire uniquement la connexion formateur de la session."""
    request.session.pop(SESSION_FORMATEUR_ID, None)
    request.session.pop(SESSION_FORMATEUR_HASH, None)


def _formateur_connecte(request):
    """Retourne le profil du formateur connecté, ou None.

    Le compte doit exister, être actif, et son mot de passe ne doit pas avoir
    changé depuis la connexion (l'empreinte enregistrée en session sert à ça).
    """
    user_id = request.session.get(SESSION_FORMATEUR_ID)
    if not user_id:
        return None
    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return None
    if request.session.get(SESSION_FORMATEUR_HASH) != user.get_session_auth_hash():
        return None
    formateur = getattr(user, "profil_formateur", None)
    if formateur is None or not formateur.actif:
        return None
    return formateur


def _etudiant_connecte(request):
    """Retourne l'étudiant connecté (compte non supprimé), ou None."""
    etudiant_id = request.session.get(SESSION_ETUDIANT_ID)
    if not etudiant_id:
        return None
    etudiant = Etudiants.actifs.filter(pk=etudiant_id).first()
    # Compte supprimé, ou mot de passe changé depuis la connexion (réinitialisation,
    # changement dans le profil) : on retire seulement la connexion étudiant.
    empreinte = request.session.get(SESSION_ETUDIANT_HASH, "")
    if etudiant is None or not constant_time_compare(empreinte, _empreinte_etudiant(etudiant)):
        _deconnecter_etudiant(request)
        return None
    return etudiant


def _empreinte_etudiant(etudiant):
    """Empreinte secrète du mot de passe (haché) de l'étudiant, gardée en session."""
    return salted_hmac("saref.session_etudiant", etudiant.mot_de_passe or "").hexdigest()


def _deconnecter_etudiant(request):
    """Retire la connexion étudiant (admin et formateur restent connectés)."""
    request.session.pop(SESSION_ETUDIANT_ID, None)
    request.session.pop(SESSION_ETUDIANT_HASH, None)


def _vers_connexion(nom_url, request):
    """Redirige vers une page de connexion, avec retour sur la page demandée."""
    return redirect(f"{reverse(nom_url)}?next={quote(request.get_full_path())}")


def etudiant_requis(vue):
    """Décorateur : la page n'est accessible qu'à un étudiant connecté.

    L'étudiant est ensuite disponible dans la vue avec request.etudiant.
    """
    @wraps(vue)
    def verification(request, *args, **kwargs):
        if not request.session.get(SESSION_ETUDIANT_ID):
            if "candidature" in request.get_full_path():
                messages.info(request, "Connectez-vous ou créez votre compte pour postuler.")
            else:
                messages.error(request, "Connectez-vous pour accéder à votre espace étudiant.")
            return _vers_connexion("connexion-etudiant", request)
        etudiant = _etudiant_connecte(request)
        if etudiant is None:
            messages.error(request, "Votre session a expiré. Reconnectez-vous pour continuer.")
            return _vers_connexion("connexion-etudiant", request)
        request.etudiant = etudiant
        return vue(request, *args, **kwargs)
    return verification


def formateur_requis(vue):
    """Décorateur : la page n'est accessible qu'à un formateur connecté et actif."""
    @wraps(vue)
    def verification(request, *args, **kwargs):
        formateur = _formateur_connecte(request)
        if formateur is None:
            _deconnecter_formateur(request)
            messages.error(request, "Votre session a expiré ou votre accès a changé. Reconnectez-vous ; en cas de problème, contactez l’administration.")
            return _vers_connexion("connexion-formateur", request)
        request.formateur = formateur
        return vue(request, *args, **kwargs)
    return verification


def admin_requis(vue):
    """Décorateur : réservé aux administrateurs (comptes « superuser » de Django)."""
    @wraps(vue)
    def verification(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, "Connectez-vous pour accéder à l’administration.")
            return _vers_connexion("connexion-admin", request)
        if not request.user.is_superuser:
            _conserver_autres_espaces(request, lambda: logout(request))
            messages.error(request, "Ce compte n’a pas accès à l’administration.")
            return redirect("connexion-admin")
        return vue(request, *args, **kwargs)
    return verification


# =============================================================================
# 3. Règles métier communes
# =============================================================================

# --- Vagues -------------------------------------------------------------------

def _vague_courante():
    """La vague en cours (candidatures ouvertes), ou None."""
    return ConfigVague.objects.filter(est_courante=True).first()


def _est_archivee(vague):
    """Indique si la vague est archivée.

    L'archivage fige les candidatures, les dates et les décisions finales, mais
    jamais les paiements : un étudiant doit toujours pouvoir solder sa formation.
    """
    return Archive.objects.filter(configVague=vague).exists()


def _ids_vagues_archivees():
    """Identifiants de toutes les vagues archivées."""
    return set(Archive.objects.values_list("configVague_id", flat=True))


def _verrouiller_vague(vague_id):
    """Verrouille une vague jusqu'à la fin de la transaction, puis la retourne.

    Pourquoi : deux paiements envoyés en même temps ne doivent pas dépasser le
    prix, deux décisions ne doivent pas se croiser, etc. Avec SQLite,
    select_for_update() ne fait rien : c'est une écriture « vide » (nom = nom)
    qui bloque les autres écritures. À appeler en premier dans la transaction.
    Retourne None si la vague n'existe plus.
    """
    if not ConfigVague.objects.filter(pk=vague_id).update(nom=F("nom")):
        return None
    return ConfigVague.objects.get(pk=vague_id)


def _lire_dates_vague(texte_debut, texte_fin, annee_academique):
    """Valide les dates d'une vague. Retourne (début, fin, liste d'erreurs).

    La période va du début du premier jour à la fin du dernier jour.
    """
    try:
        debut = datetime.strptime(texte_debut, "%Y-%m-%d").date()
        fin = datetime.strptime(texte_fin, "%Y-%m-%d").date()
    except ValueError:
        return None, None, ["Choisissez une date d’ouverture et une date de clôture valides."]
    # Années hors de 2000-2100 refusées : une date en l'an 1 fait planter la
    # conversion de fuseau horaire (erreur 500).
    if not (ANNEE_MIN <= debut.year <= ANNEE_MAX and ANNEE_MIN <= fin.year <= ANNEE_MAX):
        return None, None, [f"Les dates doivent être comprises entre {ANNEE_MIN} et {ANNEE_MAX}."]

    erreurs = []
    if fin < debut:
        erreurs.append("La date de clôture doit être égale ou postérieure à la date d’ouverture.")
    annee = re.fullmatch(r"(\d{4})-(\d{4})", annee_academique or "")
    if annee and debut.year not in (int(annee.group(1)), int(annee.group(2))):
        erreurs.append(f"La date d’ouverture ne correspond pas à l’année académique {annee_academique}.")

    date_debut = timezone.make_aware(datetime.combine(debut, datetime.min.time()))
    date_fin = timezone.make_aware(datetime.combine(fin, datetime.max.time()))
    return date_debut, date_fin, erreurs


def _vague_selectionnee(request):
    """Vague affichée sur Finance et Résultats : ?vague=<id>, sinon la vague en cours."""
    vague_id = _lire_entier(request.GET.get("vague") or request.POST.get("vague"))
    vague = ConfigVague.objects.filter(pk=vague_id).first() if vague_id else None
    return vague or _vague_courante()


def _redirection_vague(nom_url, vague):
    """Redirige vers une page admin en gardant la vague choisie."""
    return redirect(f"{reverse(nom_url)}?vague={vague.pk}")


# --- Candidatures -------------------------------------------------------------

def _sans_attentes_supprimees(candidatures):
    """Retire les candidatures en attente dont l'étudiant a supprimé son compte.

    Il n'y a plus de décision à prendre. Elles restent en base et visibles
    dans la fiche de l'étudiant, côté administration.
    """
    return candidatures.exclude(statut="en_attente", etudiant__supprime_le__isnull=False)


def _candidatures_a_gerer(vague_courante):
    """Candidatures à traiter par l'admin.

    = toutes celles de la vague en cours
    + celles encore en attente dans les vagues en suivi (non archivées).
    """
    en_attente_en_suivi = Q(statut="en_attente") & ~Q(configVague_id__in=_ids_vagues_archivees())
    if vague_courante:
        filtre = en_attente_en_suivi | Q(configVague=vague_courante)
    else:
        filtre = en_attente_en_suivi
    return _sans_attentes_supprimees(Candidats.objects.filter(filtre))


def _formation_en_cours(etudiant, exclure_candidature_id=None):
    """Inscription acceptée la plus récente, sans résultat final valable (ou None).

    Une admission suspendue pour impayé ne termine pas la formation.
    """
    inscriptions = (
        Candidats.objects.filter(etudiant=etudiant, statut="accepte")
        .select_related("formation")
        .order_by("-date_candidature")
    )
    if exclure_candidature_id is not None:
        inscriptions = inscriptions.exclude(pk=exclure_candidature_id)
    for inscription in _ajouter_resultats(inscriptions):
        if inscription.dernier_resultat is None:
            return inscription
    return None


def _candidature_en_attente(etudiant, exclure_candidature_id=None):
    """Candidature en attente la plus récente de l'étudiant, toutes vagues confondues."""
    candidatures = Candidats.objects.filter(
        etudiant=etudiant, statut="en_attente", resultat__isnull=True,
    ).select_related("formation")
    if exclure_candidature_id is not None:
        candidatures = candidatures.exclude(pk=exclure_candidature_id)
    return candidatures.order_by("-date_candidature").first()


def _motif_blocage_candidature(etudiant):
    """Explique pourquoi l'étudiant ne peut pas postuler, ou retourne None.

    Pas de candidature si le compte est bloqué, si une formation est en cours
    ou si une autre candidature est déjà en attente.
    """
    if etudiant.est_bloque:
        return "Votre compte est bloqué : vous ne pouvez pas postuler. Contactez l’administration."
    en_cours = _formation_en_cours(etudiant)
    if en_cours:
        return (
            f"Vous suivez actuellement la formation « {en_cours.formation.nom} ». "
            "Terminez-la avant de candidater à une autre formation."
        )
    en_attente = _candidature_en_attente(etudiant)
    if en_attente:
        return (
            f"Votre candidature à « {en_attente.formation.nom} » est déjà en attente. "
            "Annulez-la depuis « Mes candidatures » pour pouvoir postuler à une autre formation."
        )
    return None


def _deja_postule(etudiant, formation):
    """True si l'étudiant a déjà une candidature non refusée à cette formation."""
    return Candidats.objects.filter(etudiant=etudiant, formation=formation).exclude(statut="refuse").exists()


# --- Progression dans les cours -----------------------------------------------

def _calculer_progressions(inscriptions):
    """Ajoute à chaque inscription sa progression, comptée en modules terminés.

    Attributs ajoutés :
      - modules_termines : modules terminés par l'étudiant ;
      - modules_total    : modules prévus (ou créés, s'il y en a plus) ;
      - progression      : pourcentage, entre 0 et 100.

    Un module est terminé s'il est publié, si tous ses chapitres sont publiés
    et si l'étudiant les a tous terminés.
    """
    inscriptions = list(inscriptions)
    ids_formations = {i.formation_id for i in inscriptions}
    ids_inscriptions = [i.pk for i in inscriptions]

    # 1. Modules de chaque formation, et chapitres à terminer par module complet.
    nb_modules = {}         # formation_id -> nombre de modules créés
    chapitres_requis = {}   # formation_id -> liste d'ensembles d'identifiants de chapitres
    modules = Modules.objects.filter(formation_id__in=ids_formations).prefetch_related("chapitres")
    for module in modules:
        nb_modules[module.formation_id] = nb_modules.get(module.formation_id, 0) + 1
        chapitres = list(module.chapitres.all())
        module_complet = module.est_active and chapitres and all(c.est_active for c in chapitres)
        if module_complet:
            chapitres_requis.setdefault(module.formation_id, []).append({c.pk for c in chapitres})

    # 2. Chapitres terminés par chaque inscription.
    termines = {}  # inscription_id -> ensemble d'identifiants de chapitres
    for fait in ChapitreTermine.objects.filter(candidats_id__in=ids_inscriptions):
        termines.setdefault(fait.candidats_id, set()).add(fait.chapitre_id)

    # 3. Calcul pour chaque inscription.
    for inscription in inscriptions:
        faits = termines.get(inscription.pk, set())
        inscription.modules_termines = 0
        for chapitres_du_module in chapitres_requis.get(inscription.formation_id, []):
            if chapitres_du_module <= faits:  # tous les chapitres du module sont faits
                inscription.modules_termines += 1
        prevus = inscription.formation.nb_modules_prevus or 0
        total = max(prevus, nb_modules.get(inscription.formation_id, 0))
        inscription.modules_total = total
        inscription.progression = round(inscription.modules_termines * 100 / total) if total else 0
    return inscriptions


def _ajouter_suivi_chapitres(inscriptions):
    """Ajoute le suivi des chapitres et le point de reprise de chaque inscription.

    À appeler après _calculer_progressions (qui fournit modules_total) et avec des
    inscriptions dont la formation est chargée. Une seule requête pour les modules.

    Attributs ajoutés :
      - nb_chapitres_total / nb_chapitres_termines / nb_chapitres_restants :
        comptes sur les chapitres publiés des modules publiés ;
      - module_reprendre / chapitre_reprendre : premier chapitre publié non
        terminé, dans l'ordre des modules et des chapitres (ou None) ;
      - repartition_modules : liste de points {libelle, valeur, ton} pour la
        barre segmentée Terminé / En cours / À faire ;
      - derniere_activite : date du dernier chapitre terminé (ou None).
    """
    inscriptions = list(inscriptions)
    if not inscriptions:
        return inscriptions

    ids_formations = {i.formation_id for i in inscriptions}
    modules_par_formation = {}
    for module in (
        Modules.objects.filter(formation_id__in=ids_formations)
        .prefetch_related("chapitres").order_by("formation_id", "ordre", "pk")
    ):
        modules_par_formation.setdefault(module.formation_id, []).append(module)

    ids_inscriptions = [i.pk for i in inscriptions]
    faits_par_inscription = {}
    derniere_par_inscription = {}
    for inscription_id, chapitre_id, quand in ChapitreTermine.objects.filter(
        candidats_id__in=ids_inscriptions
    ).values_list("candidats_id", "chapitre_id", "date"):
        faits_par_inscription.setdefault(inscription_id, set()).add(chapitre_id)
        if inscription_id not in derniere_par_inscription or quand > derniere_par_inscription[inscription_id]:
            derniere_par_inscription[inscription_id] = quand

    for inscription in inscriptions:
        faits = faits_par_inscription.get(inscription.pk, set())
        modules_actifs = [
            m for m in modules_par_formation.get(inscription.formation_id, []) if m.est_active
        ]
        chapitres_publies = []
        termines = 0
        en_cours = 0
        module_reprendre = None
        chapitre_reprendre = None

        for module in modules_actifs:
            chapitres = list(module.chapitres.all())
            visibles = [c for c in chapitres if c.est_active]
            chapitres_publies.extend(visibles)
            if not visibles:
                continue
            module_complet = (
                all(c.est_active for c in chapitres)
                and all(c.pk in faits for c in chapitres)
            )
            if module_complet:
                termines += 1
            elif any(c.pk in faits for c in visibles):
                en_cours += 1
            if chapitre_reprendre is None:
                for chapitre in visibles:
                    if chapitre.pk not in faits:
                        chapitre_reprendre = chapitre
                        module_reprendre = module
                        break

        total = len(chapitres_publies)
        nb_termines = len([c for c in chapitres_publies if c.pk in faits])
        modules_total = getattr(inscription, "modules_total", None) or len(modules_actifs)
        a_faire = max(modules_total - termines - en_cours, 0)

        inscription.nb_chapitres_total = total
        inscription.nb_chapitres_termines = nb_termines
        inscription.nb_chapitres_restants = max(total - nb_termines, 0)
        inscription.module_reprendre = module_reprendre
        inscription.chapitre_reprendre = chapitre_reprendre
        inscription.repartition_modules = [
            {"libelle": "Terminé", "valeur": termines, "ton": "success"},
            {"libelle": "En cours", "valeur": en_cours, "ton": ""},
            {"libelle": "À faire", "valeur": a_faire, "ton": "neutral"},
        ]
        inscription.derniere_activite = derniere_par_inscription.get(inscription.pk)
    return inscriptions


# --- Finances -----------------------------------------------------------------

def _situation_financiere(candidat, total_paye):
    """Résumé financier d'une inscription : prix, payé, reste, pourcentage, soldé."""
    prix = candidat.prix or Decimal("0")
    total_paye = total_paye or Decimal("0")
    reste = max(prix - total_paye, Decimal("0"))
    if prix:
        pourcentage = min(round(total_paye * 100 / prix), 100)
    else:
        pourcentage = 100
    return {
        "prix": prix,
        "total_paye": total_paye,
        "reste": reste,
        "pourcentage": pourcentage,
        "solde": reste == 0,
    }


def _total_paye(candidat):
    """Total versé pour une inscription (les paiements annulés ne comptent pas)."""
    total = Decimal("0")
    for paiement in candidat.paiements.filter(annule_le__isnull=True):
        total += paiement.montant
    return total


def _ajouter_finances(inscriptions):
    """Ajoute à chaque inscription : total_paye, nb_paiements et finances (voir ci-dessus).

    Une seule requête pour toutes les inscriptions. Les inscriptions doivent
    avoir leur formation chargée (select_related("formation")).
    """
    inscriptions = list(inscriptions)
    totaux = {}   # inscription_id -> montant payé
    nombres = {}  # inscription_id -> nombre de paiements valides
    paiements = Paiement.objects.filter(
        candidats_id__in=[i.pk for i in inscriptions], annule_le__isnull=True,
    )
    for paiement in paiements:
        totaux[paiement.candidats_id] = totaux.get(paiement.candidats_id, Decimal("0")) + paiement.montant
        nombres[paiement.candidats_id] = nombres.get(paiement.candidats_id, 0) + 1

    for inscription in inscriptions:
        inscription.total_paye = totaux.get(inscription.pk, Decimal("0"))
        inscription.nb_paiements = nombres.get(inscription.pk, 0)
        inscription.finances = _situation_financiere(inscription, inscription.total_paye)
    return inscriptions


def _ajouter_resultats(inscriptions):
    """Ajoute à chaque inscription ses finances et son résultat.

    Règle : sans paiement complet, pas de statut « Admis » ni d'attestation.
    Elle est recalculée à chaque affichage, donc elle vaut aussi si un
    paiement est annulé après coup.

    Attributs ajoutés (en plus de ceux de _ajouter_finances) :
      - resultat_saisi      : dernier résultat enregistré par l'administration ;
      - reste_a_payer       : montant encore dû ;
      - admission_suspendue : « Admis » est enregistré, mais il reste un impayé ;
      - dernier_resultat    : résultat valable (None si l'admission est suspendue).
        C'est le seul à utiliser dans l'espace étudiant.
    """
    inscriptions = _ajouter_finances(inscriptions)

    # Du plus ancien au plus récent : le dernier résultat remplace les précédents.
    resultats = {}
    for resultat in Resultat.objects.filter(candidats_id__in=[i.pk for i in inscriptions]).order_by("pk"):
        resultats[resultat.candidats_id] = resultat

    for inscription in inscriptions:
        saisi = resultats.get(inscription.pk)
        inscription.resultat_saisi = saisi
        inscription.reste_a_payer = inscription.finances["reste"]
        inscription.admission_suspendue = (
            saisi is not None and saisi.decision == "admis" and inscription.reste_a_payer > 0
        )
        inscription.dernier_resultat = None if inscription.admission_suspendue else saisi
    return inscriptions


def _inscription_de_la_vague(vague, identifiant):
    """Inscription (candidature acceptée) de cette vague, ou None.

    Le filtre sur la vague empêche d'agir sur un étudiant d'une autre vague.
    """
    pk = _lire_entier(identifiant)
    if pk is None:
        return None
    return (
        Candidats.objects.filter(pk=pk, configVague=vague, statut="accepte")
        .select_related("etudiant", "formation")
        .first()
    )


# =============================================================================
# 4. Pages publiques
# =============================================================================

def index(request):
    return render(request, "index.html")


# Sujets proposés dans le formulaire de contact de la page d'accueil.
SUJETS_CONTACT = ("Renseignement sur une formation", "Question administrative", "Partenariat", "Autre")


def contact(request):
    """Formulaire de contact de l'accueil : vérifié puis envoyé par e-mail à l'équipe (POST)."""
    retour = f"{reverse('index')}#contacts"
    if request.method != "POST":
        return redirect(retour)
    nom = request.POST.get("nom", "").strip()
    email = request.POST.get("email", "").strip().lower()
    sujet = request.POST.get("sujet", "").strip()
    message = request.POST.get("message", "").strip()
    telephone, erreur_telephone = normaliser_telephone(
        request.POST.get("telephone", ""), request.POST.get("telephone_region", "BJ")
    )  # facultatif : vide -> pas d'erreur

    erreurs = []
    if not nom_personne_valide(nom):
        erreurs.append("Saisissez un nom valide (lettres, espaces, apostrophes ou tirets).")
    try:
        validate_email(email)
    except ValidationError:
        erreurs.append("Saisissez une adresse e-mail valide.")
    if erreur_telephone:
        erreurs.append(erreur_telephone)
    if sujet not in SUJETS_CONTACT:
        erreurs.append("Choisissez un sujet dans la liste.")
    if not message or len(message) > 2000:
        erreurs.append("Écrivez votre message (2 000 caractères maximum).")
    if erreurs:
        _afficher_erreurs(request, erreurs)
        return redirect(retour)

    envoye = _envoyer_demande_publique(request, f"Message de contact : {sujet}", [
        ("Nom", nom), ("E-mail", email), ("Téléphone", telephone or "—"),
        ("Sujet", sujet), ("Message", message),
    ])
    if envoye:
        messages.success(request, "Votre message a bien été envoyé. Nous vous répondons sous 24 à 48 heures ouvrées.")
    return redirect(retour)


def Marketing_digital(request):
    return render(request, "formations/formation_marketing_digital.html")


def Design_graphique(request):
    return render(request, "formations/formation_design_graphique.html")


def Montage_video(request):
    return render(request, "formations/formation_montage_video.html")


def Developpement_web(request):
    return render(request, "formations/formation_developpement_web.html")


def Archivage_numerique(request):
    return render(request, "formations/formation_archivage_numerique.html")


def Journalisme_web(request):
    return render(request, "formations/formation_Journalisme_web.html")


def _envoyer_demande_publique(request, titre, lignes):
    """Envoie une demande (formulaire de contact) par e-mail à Saref Academy.

    lignes : liste de (libellé, valeur) affichée dans l'e-mail.
    Retourne True si l'e-mail est parti.
    """
    try:
        envoyer_email(
            destinataire=getattr(settings, "BREVO_SENDER_EMAIL", "") or "sarefacademy@gmail.com",
            sujet=f"{titre} — Saref Academy",
            template="emails/demande_publique",
            contexte={"titre": titre, "lignes": lignes},
        )
    except EnvoiEmailErreur as erreur:
        messages.error(request, str(erreur))
        return False
    return True


# =============================================================================
# 5. Connexion et déconnexion (admin et formateur)
# =============================================================================

def _authentifier(request):
    """Vérifie l'identifiant (nom d'utilisateur OU e-mail) et le mot de passe saisis.

    Retourne le compte Django si tout est correct, sinon None.
    """
    identifiant = request.POST.get("email", "").strip()
    mot_de_passe = request.POST.get("password", "")
    compte = get_user_model().objects.filter(
        Q(username__iexact=identifiant) | Q(email__iexact=identifiant)
    ).first()
    nom_utilisateur = compte.username if compte else identifiant
    return authenticate(request, username=nom_utilisateur, password=mot_de_passe)


def connexion_formateur(request):
    """Connexion des formateurs (comptes créés par l'administrateur).

    Le formateur est mémorisé dans ses propres clés de session (pas avec
    login()), pour ne pas déconnecter un admin connecté dans le même navigateur.
    """
    lien_retour = _lien_next(request)
    if _formateur_connecte(request):
        return redirect(lien_retour or "formateur_dashboard")

    if request.method == "POST":
        user = _authentifier(request)
        formateur = getattr(user, "profil_formateur", None) if user else None
        if formateur is not None and formateur.actif:
            request.session.cycle_key()  # nouvel identifiant de session (sécurité)
            request.session[SESSION_FORMATEUR_ID] = user.pk
            request.session[SESSION_FORMATEUR_HASH] = user.get_session_auth_hash()
            return redirect(lien_retour or "formateur_dashboard")
        # Même message dans tous les cas : on ne dit pas si le compte existe.
        messages.error(request, "Identifiant ou mot de passe incorrect.", extra_tags="auth")
        url_connexion = reverse("connexion-formateur")
        if lien_retour:
            url_connexion += f"?next={quote(lien_retour)}"
        return redirect(url_connexion)

    return render(request, "connexion_formateur.html", {"next": lien_retour or ""})


def connexion_admin(request):
    """Connexion des administrateurs (comptes créés avec createsuperuser)."""
    lien_retour = _lien_next(request)
    if request.method == "POST":
        user = _authentifier(request)
        if user is not None and user.is_superuser:
            # login() vide la session : on garde le formateur et l'étudiant connectés.
            _conserver_autres_espaces(request, lambda: login(request, user))
            if not _vague_courante():
                messages.warning(
                    request,
                    "Aucune vague n’est en cours : les candidatures sont fermées. "
                    "Vous pouvez en configurer une depuis « Configurer une vague ».",
                )
            return redirect(lien_retour or "admin_dashboard")
        messages.error(request, "Identifiant ou mot de passe incorrect.", extra_tags="auth")
        url_connexion = reverse("connexion-admin")
        if lien_retour:
            url_connexion += f"?next={quote(lien_retour)}"
        return redirect(url_connexion)

    return render(request, "connexion_admin.html", {"next": lien_retour or ""})


def deconnexion_formateur(request):
    """Déconnecte uniquement le formateur (admin et étudiant restent connectés)."""
    _deconnecter_formateur(request)
    return redirect("connexion-formateur")


def deconnexion_admin(request):
    """Déconnecte uniquement l'admin (formateur et étudiant restent connectés)."""
    _conserver_autres_espaces(request, lambda: logout(request))
    return redirect("connexion-admin")


@formateur_requis
def changer_mot_de_passe(request):
    """Ancienne adresse : renvoie vers le tableau de bord du formateur.

    Le formateur ne change pas lui-même son mot de passe : c'est
    l'administrateur qui le définit (fiche du formateur).
    """
    return redirect("formateur_dashboard")


# =============================================================================
# 6. Candidature en ligne
#
# Deux cas :
#   - étudiant connecté : son compte est utilisé, le formulaire ne redemande
#     pas ses informations ;
#   - visiteur : le formulaire demande aussi ses informations, et le compte
#     est créé en même temps que la candidature.
# =============================================================================

def _retour_candidature(request, donnees, erreurs):
    """Affiche les erreurs et revient au formulaire en gardant les réponses.

    Le CV n'est pas gardé : un navigateur ne permet pas de le remettre.
    """
    _afficher_erreurs(request, erreurs)
    request.session["candidature_form_data"] = donnees
    return redirect("candidature-formation")


def _erreurs_candidature(request, donnees, formation, etudiant):
    """Liste des erreurs du formulaire de candidature (vide si tout est bon)."""
    erreurs = []

    # Informations du compte : seulement pour un visiteur.
    if not etudiant:
        champs_obligatoires = [
            ("nom", "nom"), ("prenom", "prénom"),
            ("email", "adresse e-mail"), ("telephone", "numéro de téléphone"),
        ]
        for champ, libelle in champs_obligatoires:
            if not donnees[champ]:
                erreurs.append(f"Renseignez votre {libelle}.")
        if donnees["nom"] and not nom_personne_valide(donnees["nom"]):
            erreurs.append("Le nom ne doit contenir que des lettres, espaces, apostrophes ou tirets.")
        if donnees["prenom"] and not nom_personne_valide(donnees["prenom"]):
            erreurs.append("Le prénom ne doit contenir que des lettres, espaces, apostrophes ou tirets.")
        if donnees["email"]:
            try:
                validate_email(donnees["email"])
                if Etudiants.actifs.filter(email__iexact=donnees["email"]).exists():
                    erreurs.append("Un compte existe déjà avec cette adresse e-mail. Connectez-vous pour postuler.")
            except ValidationError:
                erreurs.append("Saisissez une adresse e-mail valide.")
        if donnees["telephone"]:
            telephone, erreur_telephone = normaliser_telephone(
                donnees["telephone"], donnees.get("telephone_region")
            )
            if erreur_telephone:
                erreurs.append(erreur_telephone)
            else:
                donnees["telephone"] = telephone
        mot_de_passe = request.POST.get("password", "")
        if not mot_de_passe_valide(mot_de_passe):
            erreurs.append("Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre.")
        if mot_de_passe != request.POST.get("password_confirmation", ""):
            erreurs.append("Les deux mots de passe ne correspondent pas.")

    if not _vague_courante():
        erreurs.append("Les candidatures ne sont pas disponibles pour le moment.")
    if formation is None:
        erreurs.append("Cette formation n’est pas disponible.")
    if not donnees["niveau_etudes"]:
        erreurs.append("Choisissez votre niveau d’études dans la liste.")
    elif donnees["niveau_etudes"] not in NIVEAUX_ETUDES_RECONNUS:
        erreurs.append("Choisissez votre niveau d’études dans la liste.")
    erreur = _erreur_motivation(donnees["motivation"])
    if erreur:
        erreurs.append(erreur)

    # CV : un seul fichier PDF, obligatoire.
    fichiers = request.FILES.getlist("cv")
    if len(fichiers) != 1:
        erreurs.append("Ajoutez votre CV : un seul fichier PDF.")
    else:
        erreur = _erreur_pdf(fichiers[0], TAILLE_MAX_CV, "Le CV")
        if erreur:
            erreurs.append(erreur)

    if etudiant and formation and _deja_postule(etudiant, formation):
        erreurs.append("Vous avez déjà postulé à cette formation. Une deuxième candidature n’est pas autorisée.")
    return erreurs


def _envoyer_candidature(request, etudiant):
    """Traite l'envoi du formulaire de candidature (POST)."""
    # Le formulaire était affiché à un étudiant connecté, mais sa session a
    # expiré : il doit se reconnecter. Ses réponses sont gardées.
    if request.POST.get("compte_connecte") == "1" and not etudiant:
        request.session["candidature_form_data"] = {
            champ: request.POST.get(champ, "").strip() for champ in ("formation", "motivation", "niveau_etudes")
        }
        messages.warning(
            request,
            "Votre session a expiré. Reconnectez-vous, puis ajoutez à nouveau votre CV "
            "pour envoyer votre candidature.",
        )
        return redirect(f"{reverse('connexion-etudiant')}?next={quote(reverse('candidature-formation'))}")

    if etudiant:
        motif = _motif_blocage_candidature(etudiant)
        if motif:
            messages.error(request, motif)
            return redirect("candidature-formation")

    donnees = {
        "formation": request.POST.get("formation", "").strip(),
        "motivation": _nettoyer_motivation(request.POST.get("motivation")),
        "niveau_etudes": request.POST.get("niveau_etudes", "").strip(),
        "nom": request.POST.get("nom", "").strip(),
        "prenom": request.POST.get("prenom", "").strip(),
        "email": request.POST.get("email", "").strip().lower(),
        "telephone": request.POST.get("telephone", "").strip(),
        "telephone_region": request.POST.get("telephone_region", "BJ").strip(),
    }
    formation_id = _lire_entier(donnees["formation"])
    formation = Formation.objects.filter(pk=formation_id, statut="active").first() if formation_id else None

    erreurs = _erreurs_candidature(request, donnees, formation, etudiant)
    if erreurs:
        return _retour_candidature(request, donnees, erreurs)

    try:
        with transaction.atomic():
            # Verrou : deux envois en même temps (double clic) passent l'un après
            # l'autre. Puis tout est revérifié, car la situation a pu changer.
            ConfigVague.objects.filter(est_courante=True).update(nom=F("nom"))
            vague = _vague_courante()
            if vague is None:
                return _retour_candidature(request, donnees, ["Les candidatures viennent de fermer : votre candidature n’a pas été envoyée."])

            if etudiant:
                etudiant = Etudiants.actifs.select_for_update().filter(pk=etudiant.pk).first()
                if etudiant is None:  # compte supprimé dans un autre onglet
                    _deconnecter_etudiant(request)
                    messages.error(request, "Ce compte n’existe plus. Votre candidature n’a pas été envoyée.")
                    return redirect("connexion-etudiant")
                motif = _motif_blocage_candidature(etudiant)
                if motif:
                    return _retour_candidature(request, donnees, [motif])
                etudiant.niveau_etudes = donnees["niveau_etudes"]
                etudiant.save(update_fields=["niveau_etudes"])
            else:
                if Etudiants.actifs.filter(email__iexact=donnees["email"]).exists():
                    return _retour_candidature(request, donnees, ["Un compte existe déjà avec cette adresse e-mail. Connectez-vous pour postuler."])
                etudiant = Etudiants.objects.create(
                    nom=donnees["nom"],
                    prenom=donnees["prenom"],
                    email=donnees["email"],
                    telephone=donnees["telephone"],
                    niveau_etudes=donnees["niveau_etudes"],
                    mot_de_passe=make_password(request.POST.get("password", "")),
                )

            if _deja_postule(etudiant, formation):
                return _retour_candidature(request, donnees, ["Vous avez déjà postulé à cette formation."])

            Candidats.objects.create(
                configVague=vague,
                formation=formation,
                etudiant=etudiant,
                motif_inscription=donnees["motivation"],
                cv=request.FILES["cv"],
            )
    except IntegrityError:
        # La base a refusé un doublon (même e-mail ou même formation) envoyé au même moment.
        return _retour_candidature(request, donnees, ["Vous avez peut-être déjà envoyé cette candidature. Connectez-vous pour la retrouver dans « Mes candidatures »."])

    # Le visiteur est connecté seulement une fois tout enregistré.
    if not _etudiant_connecte(request):
        _connecter_etudiant(request, etudiant)
    messages.success(request, "Votre candidature a été envoyée à l’équipe pédagogique.")
    return redirect("etudiant_dashboard")


def candidature_formation(request):
    """Formulaire de candidature : affichage (GET) et envoi (POST)."""
    etudiant = _etudiant_connecte(request)
    if request.method == "POST":
        return _envoyer_candidature(request, etudiant)

    vague_courante = _vague_courante()
    if not vague_courante:
        messages.info(request, "Les candidatures ne sont pas disponibles pour le moment. Revenez bientôt !")

    # Formations déjà choisies (candidature non refusée) : plus proposées.
    # Une formation refusée reste proposée : l'étudiant peut postuler à nouveau.
    formations_postulees_ids = []
    if etudiant:
        formations_postulees_ids = list(
            Candidats.objects.filter(etudiant=etudiant)
            .exclude(statut="refuse")
            .values_list("formation_id", flat=True)
        )
    toutes_les_formations = Formation.objects.filter(statut="active").order_by("nom")
    formations_disponibles = toutes_les_formations.exclude(pk__in=formations_postulees_ids)

    return render(request, "bourse_postule/candidature.html", {
        "etudiant": etudiant,
        "vague_courante": vague_courante,
        "toutes_les_formations": toutes_les_formations,
        "formations_postulees_ids": formations_postulees_ids,
        "formations_disponibles": formations_disponibles,
        "formations_deja_choisies": Formation.objects.filter(pk__in=formations_postulees_ids).order_by("nom"),
        "toutes_postulees": toutes_les_formations.exists() and not formations_disponibles.exists(),
        "donnees": request.session.pop("candidature_form_data", None),
        "formation_en_cours": _formation_en_cours(etudiant) if etudiant else None,
        "candidature_en_attente": _candidature_en_attente(etudiant) if etudiant else None,
        "niveau_etudes_etudiant": etudiant.niveau_etudes if etudiant else "",
    })


# =============================================================================
# 7. Compte étudiant : connexion, inscription, mot de passe oublié
# =============================================================================

def _connecter_etudiant(request, etudiant):
    """Ouvre la session de l'étudiant (avec un nouvel identifiant de session)."""
    request.session.cycle_key()
    request.session[SESSION_ETUDIANT_ID] = etudiant.pk
    request.session[SESSION_ETUDIANT_HASH] = _empreinte_etudiant(etudiant)


def connexion_etudiant(request):
    """Connexion d'un étudiant avec son e-mail et son mot de passe."""
    lien_retour = _lien_next(request)
    if _etudiant_connecte(request):
        return redirect(lien_retour or "etudiant_dashboard")

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        mot_de_passe = request.POST.get("password", "")
        etudiant = Etudiants.actifs.filter(email__iexact=email).first()
        if etudiant and etudiant.mot_de_passe and check_password(mot_de_passe, etudiant.mot_de_passe):
            _connecter_etudiant(request, etudiant)
            messages.success(request, f"Connexion réussie. Bon retour, {etudiant.prenom} !")
            return redirect(lien_retour or "etudiant_dashboard")
        # Même message dans tous les cas : on ne dit pas si le compte existe.
        messages.error(request, "Adresse e-mail ou mot de passe incorrect. Vérifiez votre saisie ou utilisez « Mot de passe oublié ? ».")
        url_connexion = reverse("connexion-etudiant")
        if lien_retour:
            url_connexion += f"?next={quote(lien_retour)}"
        return redirect(url_connexion)

    return render(request, "Espace_etudiants/connexion.html", {"next": lien_retour})


def inscription_etudiant(request):
    """Création d'un compte étudiant (sans candidature)."""
    lien_retour = _lien_next(request)
    if _etudiant_connecte(request):
        return redirect(lien_retour or "etudiant_dashboard")

    if request.method == "POST":
        nom = request.POST.get("nom", "").strip()
        prenom = request.POST.get("prenom", "").strip()
        email = request.POST.get("email", "").strip().lower()
        mot_de_passe = request.POST.get("password", "")
        telephone_saisi = request.POST.get("telephone", "").strip()
        telephone, erreur_telephone = normaliser_telephone(
            telephone_saisi, request.POST.get("telephone_region", "BJ")
        )
        try:
            validate_email(email)
            email_valide = True
        except ValidationError:
            email_valide = False

        # Une seule erreur à la fois, dans l'ordre du formulaire.
        if not nom_personne_valide(nom):
            messages.error(request, "Saisissez un nom valide (lettres, espaces, apostrophes ou tirets).")
        elif not nom_personne_valide(prenom):
            messages.error(request, "Saisissez un prénom valide (lettres, espaces, apostrophes ou tirets).")
        elif not email_valide:
            messages.error(request, "Saisissez une adresse e-mail valide.")
        elif not telephone_saisi:
            messages.error(request, "Saisissez votre numéro de téléphone.")
        elif erreur_telephone:
            messages.error(request, erreur_telephone)
        elif request.POST.get("niveau_etudes", "").strip() not in ("",) + NIVEAUX_ETUDES_RECONNUS:
            messages.error(request, "Choisissez votre niveau d’études dans la liste.")
        elif Etudiants.actifs.filter(email__iexact=email).exists():
            messages.error(request, "Un compte existe déjà avec cette adresse e-mail. Connectez-vous ou réinitialisez votre mot de passe.")
        elif not mot_de_passe_valide(mot_de_passe):
            messages.error(request, "Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre.")
        elif mot_de_passe != request.POST.get("password_confirmation", ""):
            messages.error(request, "Les deux mots de passe ne correspondent pas.")
        else:
            try:
                # atomic : si la base refuse un doublon, seule cette création est annulée.
                with transaction.atomic():
                    etudiant = Etudiants.objects.create(
                        nom=request.POST.get("nom", "").strip(),
                        prenom=request.POST.get("prenom", "").strip(),
                        email=email,
                        telephone=telephone,
                        niveau_etudes=request.POST.get("niveau_etudes", "").strip() or "Non renseigné",
                        mot_de_passe=make_password(mot_de_passe),
                    )
            except IntegrityError:  # deux inscriptions au même moment (double clic)
                messages.error(request, "Un compte existe déjà avec cette adresse e-mail. Connectez-vous ou réinitialisez votre mot de passe.")
            else:
                _connecter_etudiant(request, etudiant)
                messages.success(request, "Votre compte a été créé. Bienvenue sur Saref Academy !")
                return redirect(lien_retour or "etudiant_dashboard")

        request.session["inscription_etudiant_form_data"] = {
            champ: request.POST.get(champ, "").strip()
            for champ in ("nom", "prenom", "email", "telephone", "telephone_region")
        }
        url_inscription = reverse("inscription-etudiant")
        if lien_retour:
            url_inscription += f"?next={quote(lien_retour)}"
        return redirect(url_inscription)

    return render(request, "Espace_etudiants/inscription.html", {
        "next": lien_retour,
        "donnees": request.session.pop("inscription_etudiant_form_data", {}),
    })


def deconnexion_etudiant(request):
    """Déconnecte uniquement l'étudiant."""
    _deconnecter_etudiant(request)
    messages.success(request, "Vous êtes déconnecté(e).")
    return redirect("connexion-etudiant")


def dashboard_etudiant(request):
    """Ancienne adresse du tableau de bord étudiant."""
    return redirect("etudiant_dashboard")


# --- Mot de passe oublié : code à 6 chiffres envoyé par e-mail ----------------
#
# Le code n'est jamais gardé en clair : la session contient seulement son
# empreinte (HMAC). Il expire après 10 minutes et 5 erreurs maximum.

RESET_DUREE_MINUTES = 10   # durée de validité du code
RESET_MAX_TENTATIVES = 5   # essais autorisés avant de devoir redemander un code
RESET_DELAI_RENVOI = 60    # secondes minimum entre deux envois
RESET_MAX_ENVOIS_HEURE = 5  # codes envoyés au maximum par heure à une même adresse

# Les limites (délai, envois, essais) sont comptées PAR ADRESSE E-MAIL dans le
# cache de Django, et non dans la session : ouvrir plusieurs navigateurs ne
# permet donc ni d'envoyer des codes en rafale, ni de multiplier les essais.
RESET_CLES_SESSION = ("reset_email", "reset_code_hash", "reset_expiration", "reset_envoye_le")


def _empreinte_code(code):
    """Empreinte secrète du code (calculée avec la SECRET_KEY du site)."""
    return salted_hmac("saref.reset_code", code).hexdigest()


def _vider_session_reset(request):
    for cle in RESET_CLES_SESSION:
        request.session.pop(cle, None)


def _cle_reset(type_compteur, email):
    """Nom de la case du cache pour une adresse (ex. « reset:essais:jean@x.com »)."""
    return f"reset:{type_compteur}:{(email or '').lower()}"


def _secondes_avant_renvoi(request, email):
    """Secondes à attendre avant de pouvoir renvoyer un code à cette adresse (0 si possible)."""
    envoye_le = cache.get(_cle_reset("envoi", email))
    if not envoye_le:
        return 0
    ecoule = (timezone.now() - datetime.fromisoformat(envoye_le)).total_seconds()
    return max(0, int(RESET_DELAI_RENVOI - ecoule))


def _trop_de_codes(email):
    """True si cette adresse a déjà reçu le nombre maximum de codes dans l'heure."""
    return cache.get(_cle_reset("envois_heure", email), 0) >= RESET_MAX_ENVOIS_HEURE


def _envoyer_code_reset(request, etudiant):
    """Crée un code, l'envoie par e-mail, puis le mémorise en session.

    Le code est mémorisé seulement si l'e-mail est parti. Retourne True si c'est le cas.
    """
    code = f"{secrets.randbelow(1_000_000):06d}"  # tirage sûr, ex. « 042917 »
    try:
        envoyer_email(
            destinataire=etudiant.email,
            nom_destinataire=f"{etudiant.prenom} {etudiant.nom}".strip(),
            sujet="Code de vérification — Saref Academy",
            template="emails/code_verification",
            contexte={
                "code": code,
                "prenom": etudiant.prenom,
                "duree": RESET_DUREE_MINUTES,
                "support_email": getattr(settings, "BREVO_SENDER_EMAIL", "sarefacademy@gmail.com"),
            },
        )
    except EnvoiEmailErreur as erreur:
        messages.error(request, str(erreur))
        return False

    maintenant = timezone.now()
    request.session["reset_email"] = etudiant.email
    request.session["reset_code_hash"] = _empreinte_code(code)
    request.session["reset_expiration"] = (maintenant + timedelta(minutes=RESET_DUREE_MINUTES)).isoformat()
    request.session["reset_envoye_le"] = maintenant.isoformat()
    # Compteurs par adresse : délai avant renvoi, codes envoyés dans l'heure, essais du code.
    email = etudiant.email
    cache.set(_cle_reset("envoi", email), maintenant.isoformat(), RESET_DELAI_RENVOI)
    cache.set(_cle_reset("envois_heure", email), cache.get(_cle_reset("envois_heure", email), 0) + 1, 3600)
    cache.set(_cle_reset("essais", email), 0, RESET_DUREE_MINUTES * 60)
    return True


def mot_de_passe_oublie(request):
    """Étape 1 : l'étudiant saisit son e-mail et reçoit un code."""
    page = "Espace_etudiants/mot_de_passe_oublie.html"
    if request.method != "POST":
        return render(request, page, {"email_saisi": request.session.pop("reset_email_saisi", "")})

    email = request.POST.get("email", "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        messages.error(request, "Saisissez une adresse e-mail valide.")
        request.session["reset_email_saisi"] = email
        return redirect("mot-de-passe-oublie")

    etudiant = Etudiants.actifs.filter(email__iexact=email).first()
    if not etudiant:
        messages.error(request, "Aucun compte n’est associé à cette adresse e-mail. Vérifiez-la ou créez un compte.")
        request.session["reset_email_saisi"] = email
        return redirect("mot-de-passe-oublie")

    # Anti-spam : un envoi par minute et 5 par heure pour la même adresse.
    deja_en_cours = request.session.get("reset_email", "").lower() == etudiant.email.lower()
    if _trop_de_codes(etudiant.email):
        messages.error(request, "Trop de codes ont été demandés pour cette adresse. Réessayez dans une heure.")
        return redirect("verifier_code_etudiant" if deja_en_cours else "mot-de-passe-oublie")
    attente = _secondes_avant_renvoi(request, etudiant.email)
    if attente:
        messages.warning(request, f"Un code vient déjà d’être envoyé. Patientez {attente} s avant d’en demander un nouveau.")
        return redirect("verifier_code_etudiant" if deja_en_cours else "mot-de-passe-oublie")

    if not _envoyer_code_reset(request, etudiant):
        request.session["reset_email_saisi"] = email
        return redirect("mot-de-passe-oublie")
    messages.success(request, f"Un code de vérification a été envoyé à {etudiant.email}.")
    return redirect("verifier_code_etudiant")


def renvoyer_code_etudiant(request):
    """Renvoie un nouveau code à l'adresse déjà saisie (POST uniquement)."""
    email = request.session.get("reset_email")
    if request.method != "POST" or not email:
        return redirect("mot-de-passe-oublie")

    if _trop_de_codes(email):
        messages.error(request, "Trop de codes ont été demandés pour cette adresse. Réessayez dans une heure.")
        return redirect("verifier_code_etudiant")
    attente = _secondes_avant_renvoi(request, email)
    if attente:
        messages.warning(request, f"Patientez encore {attente} s avant de demander un nouveau code.")
        return redirect("verifier_code_etudiant")

    etudiant = Etudiants.actifs.filter(email__iexact=email).first()
    if not etudiant:
        _vider_session_reset(request)
        messages.error(request, "Ce compte n’existe plus. Recommencez la procédure.")
        return redirect("mot-de-passe-oublie")

    if _envoyer_code_reset(request, etudiant):
        messages.success(request, f"Un nouveau code a été envoyé à {etudiant.email}.")
    return redirect("verifier_code_etudiant")


def verifier_code_etudiant(request):
    """Étape 2 : vérification du code, puis enregistrement du nouveau mot de passe."""
    if not request.session.get("reset_code_hash"):
        messages.info(request, "Saisissez d’abord votre adresse e-mail pour recevoir un code.")
        return redirect("mot-de-passe-oublie")

    if request.method == "POST":
        code = request.POST.get("code", "").strip()
        mot_de_passe = request.POST.get("password", "")
        # Essais comptés par adresse (voir _cle_reset) : 5 au maximum pour un code.
        cle_essais = _cle_reset("essais", request.session.get("reset_email", ""))
        tentatives = cache.get(cle_essais, 0)

        if timezone.now() > datetime.fromisoformat(request.session["reset_expiration"]):
            _vider_session_reset(request)
            messages.error(request, "Le code a expiré. Demandez-en un nouveau.")
            return redirect("mot-de-passe-oublie")

        if tentatives >= RESET_MAX_TENTATIVES:
            messages.error(request, "Trop de tentatives incorrectes. Demandez un nouveau code.")
        elif not re.fullmatch(r"\d{6}", code):
            messages.error(request, "Le code doit contenir exactement 6 chiffres.")
        # constant_time_compare : la comparaison prend toujours le même temps,
        # on ne peut donc pas deviner le code en mesurant la réponse.
        elif not constant_time_compare(_empreinte_code(code), request.session["reset_code_hash"]):
            tentatives += 1
            cache.set(cle_essais, tentatives, RESET_DUREE_MINUTES * 60)
            restantes = RESET_MAX_TENTATIVES - tentatives
            if restantes:
                messages.error(request, f"Le code saisi est incorrect. Il vous reste {restantes} tentative(s).")
            else:
                messages.error(request, "Trop de tentatives incorrectes. Demandez un nouveau code.")
        elif not mot_de_passe_valide(mot_de_passe):
            messages.error(request, "Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre.")
        elif mot_de_passe != request.POST.get("password2", ""):
            messages.error(request, "Les deux mots de passe ne correspondent pas.")
        else:
            etudiant = Etudiants.actifs.filter(email__iexact=request.session["reset_email"]).first()
            _vider_session_reset(request)  # code à usage unique
            if not etudiant:
                messages.error(request, "Aucun compte n’est associé à cette demande. Recommencez la procédure « Mot de passe oublié ».")
                return redirect("mot-de-passe-oublie")
            etudiant.mot_de_passe = make_password(mot_de_passe)
            etudiant.save(update_fields=["mot_de_passe"])
            messages.success(request, "Votre mot de passe a été modifié. Vous pouvez maintenant vous connecter.")
            return redirect("connexion-etudiant")

        return redirect("verifier_code_etudiant")

    return render(request, "Espace_etudiants/verifier_code.html", {
        "delai_renvoi": _secondes_avant_renvoi(request, request.session.get("reset_email", "")),
    })


# =============================================================================
# 8. Espace formateur
# =============================================================================

@formateur_requis
def formateur_dashboard(request):
    formateur = request.formateur
    formations = formateur.formations.prefetch_related("modules")
    # Graphiques (lecture seule) : étudiants de la vague en cours dans ses formations.
    vague_courante = _vague_courante()
    inscriptions = []
    if vague_courante:
        inscriptions = _calculer_progressions(
            Candidats.objects.filter(
                configVague=vague_courante, statut="accepte",
                formation__in=formateur.formations.all(), etudiant__supprime_le__isnull=True,
            ).select_related("formation")
        )
    return render(request, "formateur/dashboard.html", {
        "vague_courante": vague_courante,
        "graph_progression": graphiques.progression_par_formation(inscriptions),
        "graph_effectifs": graphiques.effectifs_par_formation(inscriptions),
        "formateur": formateur,
        "formations": formations,
        "nb_formations": formations.count(),
        "stats_formateur": {
            "etudiants": len(inscriptions),
            "progression_moyenne": round(sum(i.progression for i in inscriptions) / len(inscriptions)) if inscriptions else 0,
            "termines": len([i for i in inscriptions if i.progression >= 100]),
        },
    })


def _formateur_modifier_profil(request, formateur):
    """Action « modifier_profil » : coordonnées du formateur connecté.

    Les formations, l'activation du compte et le mot de passe restent gérés
    par l'administration : le formateur ne modifie que ses informations.
    """
    donnees = {
        "prenom": request.POST.get("prenom", "").strip(),
        "nom": request.POST.get("nom", "").strip(),
        "email": request.POST.get("email", "").strip().lower(),
        "telephone": request.POST.get("telephone", "").strip(),
    }
    telephone, erreur_telephone = normaliser_telephone(
        donnees["telephone"], request.POST.get("telephone_region", "BJ")
    )
    if not all(donnees.values()):
        messages.error(request, "Le prénom, le nom, l’adresse e-mail et le téléphone sont obligatoires.")
        return False
    if not nom_personne_valide(donnees["prenom"]) or not nom_personne_valide(donnees["nom"]):
        messages.error(request, "Le prénom et le nom doivent contenir au moins 2 caractères (lettres, espaces, apostrophes ou tirets).")
        return False
    if erreur_telephone:
        messages.error(request, erreur_telephone)
        return False
    try:
        validate_email(donnees["email"])
    except ValidationError:
        messages.error(request, "Saisissez une adresse e-mail valide.")
        return False
    if _email_deja_pris(donnees["email"], formateur):
        messages.error(request, "Cette adresse e-mail est déjà utilisée par un autre compte.")
        return False

    try:
        with transaction.atomic():
            formateur.prenom = donnees["prenom"]
            formateur.nom = donnees["nom"]
            formateur.email = donnees["email"]
            formateur.telephone = telephone
            user = formateur.user
            if user is not None:
                # L'adresse e-mail sert aussi d'identifiant de connexion.
                user.username = donnees["email"]
                user.email = donnees["email"]
                user.save(update_fields=["username", "email"])
            formateur.save()
    except IntegrityError:
        messages.error(request, "Impossible d’enregistrer le profil : cette adresse e-mail est déjà utilisée.")
        return False

    messages.success(request, "Vos informations ont été mises à jour.")
    return True


@formateur_requis
def formateur_profil(request):
    """Profil du formateur connecté : coordination et formations assignées.

    POST (champ action) : modifier_profil (prenom, nom, email, telephone,
    telephone_region). Le mot de passe reste défini par l'administration.
    """
    formateur = request.formateur
    if request.method == "POST":
        if request.POST.get("action") == "modifier_profil":
            _formateur_modifier_profil(request, formateur)
        return redirect("formateur_profil")
    return render(request, "formateur/profil.html", {
        "formateur": formateur,
        "formations": formateur.formations.order_by("nom"),
    })


@formateur_requis
def formateur_etudiants(request):
    """Étudiants inscrits dans les formations du formateur, dans un tableau.

    Onglets (?onglet=) : « en_cours » (vague en cours) ou « archives » (une
    ancienne vague choisie avec ?vague=<id>, la plus récente par défaut).
    Filtres : ?formation=<id>, ?q=<recherche>, ?tri=nom|progression_desc|progression_asc.
    """
    formateur = request.formateur
    formations = formateur.formations.order_by("nom")
    onglet = request.GET.get("onglet", "en_cours")
    if onglet not in ("en_cours", "archives"):
        onglet = "en_cours"
    vague_courante = _vague_courante()

    # Anciennes vagues où le formateur a eu au moins un étudiant inscrit.
    vagues_passees = ConfigVague.objects.filter(
        candidats__formation__in=formations,
        candidats__statut="accepte",
        candidats__etudiant__supprime_le__isnull=True,
    ).distinct().order_by("-date_debut")
    if vague_courante:
        vagues_passees = vagues_passees.exclude(pk=vague_courante.pk)
    vagues_passees = list(vagues_passees)

    # Vague affichée.
    if onglet == "en_cours":
        vague = vague_courante
    else:
        vague_id = _lire_entier(request.GET.get("vague"))
        vague = next((v for v in vagues_passees if v.pk == vague_id), None)
        if vague is None and vagues_passees:
            vague = vagues_passees[0]

    # Filtres : une formation qui n'est pas au formateur est ignorée.
    q = request.GET.get("q", "").strip()
    filtre_formation = request.GET.get("formation", "")
    if not any(str(f.pk) == filtre_formation for f in formations):
        filtre_formation = ""
    tri = request.GET.get("tri", "nom")
    if tri not in ("nom", "progression_desc", "progression_asc"):
        tri = "nom"

    inscriptions = []
    if vague:
        # Les coordonnées d'un compte supprimé ne sont plus montrées au formateur.
        requete = Candidats.objects.filter(
            configVague=vague, formation__in=formations, statut="accepte",
            etudiant__supprime_le__isnull=True,
        ).select_related("etudiant", "formation", "configVague").order_by("etudiant__nom", "etudiant__prenom")
        if filtre_formation:
            requete = requete.filter(formation_id=filtre_formation)
        if q:
            requete = requete.filter(
                Q(etudiant__nom__icontains=q) | Q(etudiant__prenom__icontains=q) | Q(etudiant__email__icontains=q)
            )
        inscriptions = _calculer_progressions(requete)

    # Indicateurs des étudiants affichés.
    total = len(inscriptions)
    stats = {
        "total": total,
        "moyenne": round(sum(i.progression for i in inscriptions) / total) if total else 0,
        "termines": len([i for i in inscriptions if i.progression >= 100]),
    }

    if tri == "progression_desc":
        inscriptions.sort(key=lambda i: i.progression, reverse=True)
    elif tri == "progression_asc":
        inscriptions.sort(key=lambda i: i.progression)

    # Export PDF de la liste affichée (mêmes filtres, toutes les pages).
    if request.GET.get("export") == "pdf":
        lignes = [[
            i.etudiant.nom, i.etudiant.prenom, i.etudiant.email, i.etudiant.telephone, i.formation.nom,
        ] for i in inscriptions]
        nom_formation = next((f.nom for f in formations if str(f.pk) == filtre_formation), "")
        return _reponse_pdf(
            "mes_etudiants.pdf", "Mes étudiants",
            ["Nom", "Prénom", "Email", "Téléphone", "Formation"],
            lignes,
            _texte_filtres(
                f"formation « {nom_formation} »" if nom_formation else "",
                f"recherche « {q} »" if q else "",
            ),
            vague=vague,  # vague affichée, avec son année académique, dans l'en-tête
        )

    return render(request, "formateur/etudiants.html", {
        "formateur": formateur,
        "formations": formations,
        "onglet": onglet,
        "vague": vague,
        "vague_courante": vague_courante,
        "vagues_passees": vagues_passees,
        "page_obj": Paginator(inscriptions, 20).get_page(request.GET.get("page")),
        "stats": stats,
        "filtre_q": q,
        "filtre_formation": filtre_formation,
        "tri": tri,
    })


@formateur_requis
def formateur_formations(request):
    formateur = request.formateur
    return render(request, "formateur/formations.html", {
        "formateur": formateur,
        "formations": formateur.formations.prefetch_related("modules", "candidats").order_by("nom"),
    })


@formateur_requis
def formateur_formation_detail(request, formation_id):
    """Contenu d'une formation du formateur : modules et chapitres."""
    formateur = request.formateur
    # Cherchée parmi SES formations : une autre formation donne une erreur 404.
    formation = get_object_or_404(formateur.formations, pk=formation_id)

    if request.method == "POST":
        _gerer_contenu_formation(request, formation)
        return redirect("formateur_formation_detail", formation_id=formation.pk)

    return render(request, "formateur/formation_detail.html", {
        "formateur": formateur,
        "formation": formation,
        "nb_inscrits": formation.candidats.filter(statut="accepte", etudiant__supprime_le__isnull=True).count(),
        **_infos_contenu_formation(formation),
    })


@formateur_requis
def formateur_chapitre_detail(request, formation_id, chapitre_id):
    """Modification d'un chapitre d'une formation du formateur."""
    formateur = request.formateur
    formation = get_object_or_404(formateur.formations, pk=formation_id)
    chapitre = get_object_or_404(Chapitres, pk=chapitre_id, modules__formation=formation)

    if request.method == "POST":
        _modifier_chapitre(request, chapitre)
        return redirect("formateur_chapitre_detail", formation_id=formation.pk, chapitre_id=chapitre.pk)

    return render(request, "formateur/chapitre_detail.html", {
        "formateur": formateur,
        "formation": formation,
        "formation_id": formation.pk,
        "module": chapitre.modules,
        "chapitre": chapitre,
        "chapitres": chapitre.modules.chapitres.all(),
    })


# =============================================================================
# 9. Espace étudiant
# =============================================================================

def _candidatures_de(etudiant):
    """Toutes les candidatures de l'étudiant, les plus récentes d'abord, avec résultats."""
    return _ajouter_resultats(
        etudiant.candidats.select_related("formation", "configVague").order_by("-date_candidature")
    )


@etudiant_requis
def etudiant_dashboard(request):
    etudiant = request.etudiant
    candidatures = _candidatures_de(etudiant)
    # Formations en cours : accès ouvert et pas encore de résultat final.
    candidatures_acceptees = [c for c in candidatures if c.a_acces and not c.dernier_resultat]
    _calculer_progressions(candidatures_acceptees)
    _ajouter_suivi_chapitres(candidatures_acceptees)
    parcours_principal = candidatures_acceptees[0] if candidatures_acceptees else None

    # Activité des 7 derniers jours : affichée seulement s'il y a des chapitres terminés.
    debut_semaine = timezone.now() - timedelta(days=7)
    termines_semaine = ChapitreTermine.objects.filter(
        candidats__etudiant=etudiant, candidats__statut="accepte", date__gte=debut_semaine,
    )
    nb_activite_semaine = termines_semaine.count()
    graph_activite_semaine = (
        graphiques.par_jour(termines_semaine, "date", 7) if nb_activite_semaine else []
    )

    return render(request, "etudiant/dashboard.html", {
        "etudiant": etudiant,
        "candidatures": candidatures,
        "candidatures_acceptees": candidatures_acceptees,
        "parcours_principal": parcours_principal,
        "candidature_en_attente": _candidature_en_attente(etudiant),
        "nb_activite_semaine": nb_activite_semaine,
        "graph_activite_semaine": graph_activite_semaine,
    })


@etudiant_requis
def etudiant_formations(request):
    """Formations suivies (acceptées ou terminées) et formations où postuler.

    Les candidatures en attente et refusées sont dans « Mes candidatures ».
    """
    etudiant = request.etudiant
    candidatures = _candidatures_de(etudiant)
    inscriptions = [c for c in candidatures if c.statut == "accepte" or c.dernier_resultat]
    # On ne propose pas une formation déjà choisie (sauf après un refus).
    deja_choisies = {c.formation_id for c in candidatures if c.statut != "refuse"}
    return render(request, "etudiant/formations.html", {
        "etudiant": etudiant,
        "candidatures": inscriptions,
        "formations_disponibles": Formation.objects.filter(statut="active").exclude(pk__in=deja_choisies),
        # Servent à remplacer les boutons « Postuler » quand la règle l'interdit.
        "formation_en_cours": _formation_en_cours(etudiant),
        "candidature_en_attente": _candidature_en_attente(etudiant),
    })


@etudiant_requis
def etudiant_candidatures(request):
    """Historique de toutes les candidatures de l'étudiant, refus compris."""
    etudiant = request.etudiant
    candidatures = _candidatures_de(etudiant)
    vagues_archivees = _ids_vagues_archivees()

    compteurs = {"total": len(candidatures), "en_attente": 0, "accepte": 0, "refuse": 0}
    for candidature in candidatures:
        compteurs[candidature.statut] += 1
        # Modifiable (et annulable) : en attente, sans résultat, vague non archivée.
        candidature.modifiable = (
            candidature.statut == "en_attente"
            and not candidature.dernier_resultat
            and candidature.configVague_id not in vagues_archivees
        )

    return render(request, "etudiant/candidatures.html", {
        "etudiant": etudiant,
        "candidatures": candidatures,
        "compteurs": compteurs,
        # Servent à masquer le bouton « Nouvelle candidature » quand la règle l'interdit.
        "formation_en_cours": _formation_en_cours(etudiant),
        "candidature_en_attente": _candidature_en_attente(etudiant),
    })


@etudiant_requis
def etudiant_modifier_candidature(request, pk):
    """Modifie la motivation, le niveau d'études et (facultatif) le CV d'une candidature.

    POST uniquement. Seule une candidature encore en attente, dans une vague
    non archivée, peut être modifiée. Le niveau d'études est enregistré sur le
    compte : il change donc aussi dans le profil.
    """
    if request.method != "POST":
        return redirect("etudiant_candidatures")

    motivation = _nettoyer_motivation(request.POST.get("motivation"))
    niveau_etudes = request.POST.get("niveau_etudes", "").strip()
    fichiers = request.FILES.getlist("cv")
    nouveau_cv = fichiers[0] if fichiers else None

    erreurs = []
    erreur = _erreur_motivation(motivation)
    if erreur:
        erreurs.append(erreur)
    if niveau_etudes not in NIVEAUX_ETUDES_FORMULAIRE:
        erreurs.append("Choisissez votre niveau d’études dans la liste.")
    if len(fichiers) > 1:
        erreurs.append("Ajoutez un seul CV au format PDF.")
    elif nouveau_cv:
        erreur = _erreur_pdf(nouveau_cv, TAILLE_MAX_CV, "Le CV")
        if erreur:
            erreurs.append(erreur)
    if erreurs:
        _afficher_erreurs(request, erreurs)
        return redirect("etudiant_candidatures")

    with transaction.atomic():
        # Même verrou que la décision de l'admin : les deux ne peuvent pas se croiser.
        etudiant = Etudiants.objects.select_for_update().get(pk=request.etudiant.pk)
        # Le filtre sur l'étudiant empêche de modifier la candidature d'un autre.
        candidat = (
            Candidats.objects.select_for_update()
            .select_related("formation", "configVague")
            .filter(pk=pk, etudiant=etudiant)
            .first()
        )
        if candidat is None:
            messages.error(request, "Cette candidature n’existe pas ou a été annulée.")
            return redirect("etudiant_candidatures")
        if candidat.statut != "en_attente":
            messages.error(request, "Cette candidature a déjà été traitée : elle ne peut plus être modifiée.")
            return redirect("etudiant_candidatures")
        if _est_archivee(candidat.configVague):
            messages.error(request, "Cette vague est terminée : votre candidature ne peut plus être modifiée.")
            return redirect("etudiant_candidatures")

        candidat.motif_inscription = motivation
        champs_modifies = ["motif_inscription"]
        if nouveau_cv:
            _supprimer_fichier_apres_enregistrement(candidat.cv)  # l'ancien CV
            candidat.cv = nouveau_cv
            champs_modifies.append("cv")
        candidat.save(update_fields=champs_modifies)

        etudiant.niveau_etudes = niveau_etudes
        etudiant.save(update_fields=["niveau_etudes"])

    messages.success(request, f"Votre candidature à « {candidat.formation.nom} » a été mise à jour.")
    return redirect("etudiant_candidatures")


@etudiant_requis
def etudiant_annuler_candidature(request, pk):
    """Annule (supprime) une candidature en attente de l'étudiant connecté.

    POST uniquement. Une candidature déjà traitée, ou qui a déjà un paiement,
    un résultat ou des cours suivis, n'est jamais supprimée.
    """
    if request.method != "POST":
        return redirect("etudiant_candidatures")

    with transaction.atomic():
        etudiant = Etudiants.objects.select_for_update().get(pk=request.etudiant.pk)
        candidat = Candidats.objects.select_for_update().filter(pk=pk, etudiant=etudiant).first()
        if candidat is None:
            messages.error(request, "Cette candidature n’existe pas ou a déjà été annulée.")
            return redirect("etudiant_candidatures")
        if candidat.statut != "en_attente":
            messages.error(request, "Cette candidature a déjà été traitée : elle ne peut plus être annulée.")
            return redirect("etudiant_candidatures")
        a_un_suivi = (
            candidat.paiements.exists()
            or candidat.resultat.exists()
            or candidat.chapitres_termines.exists()
        )
        if a_un_suivi:  # ancienne inscription remise en attente : on protège son historique
            messages.error(
                request,
                "Cette candidature contient déjà un suivi (paiement, résultat ou cours). "
                "Contactez l’administration pour l’annuler.",
            )
            return redirect("etudiant_candidatures")

        nom_formation = candidat.formation.nom
        _supprimer_fichier_apres_enregistrement(candidat.cv)
        candidat.delete()

    messages.success(
        request,
        f"Votre candidature à « {nom_formation} » a été annulée. "
        "Vous pourrez postuler à nouveau lorsque les candidatures seront ouvertes.",
    )
    return redirect("etudiant_candidatures")


@etudiant_requis
def etudiant_formation_detail(request, pk):
    """Page d'une formation de l'étudiant (pk = identifiant de la candidature)."""
    etudiant = request.etudiant
    # Cherchée avec l'étudiant : la candidature d'un autre donne une erreur 404.
    candidat = get_object_or_404(Candidats.objects.select_related("formation"), pk=pk, etudiant=etudiant)
    formation = candidat.formation

    # Modules affichés selon la situation de l'étudiant.
    if candidat.est_bloque:
        modules = Modules.objects.none()  # accès bloqué par l'administration
    elif candidat.a_acces:
        modules = formation.modules.prefetch_related("chapitres").filter(est_active=True)
    elif candidat.resultat.exists():
        modules = Modules.objects.none()  # formation terminée
    else:
        modules = formation.modules.prefetch_related("chapitres")  # aperçu (cours verrouillés)

    _ajouter_resultats([candidat])
    _calculer_progressions([candidat])
    return render(request, "etudiant/formation_detail.html", {
        "etudiant": etudiant,
        "candidat": candidat,
        "formation": formation,
        "modules": modules,
        "resultat": candidat.dernier_resultat,  # None si l'admission est suspendue (impayé)
    })


@etudiant_requis
def etudiant_module_detail(request, pk):
    """Lecture d'un module : chapitre affiché (?chapitre=<id>) et « marquer comme terminé »."""
    etudiant = request.etudiant
    module = get_object_or_404(Modules, pk=pk)
    # Il peut y avoir d'anciens refus pour cette formation : on prend la
    # candidature non refusée, sinon un ancien refus bloquerait les cours.
    candidat = (
        Candidats.objects.filter(etudiant=etudiant, formation=module.formation)
        .exclude(statut="refuse")
        .first()
    )
    if candidat is None or not candidat.a_acces or not module.est_active:
        if candidat is not None and candidat.est_bloque:
            messages.error(request, "Votre accès à cette formation a été bloqué par l’administration.")
        else:
            messages.error(request, "Ce module n’est pas accessible. Retournez à « Mes formations » pour choisir un autre module.")
        return redirect("etudiant_formations")

    chapitres = module.chapitres.filter(est_active=True)
    chapitre_id = _lire_entier(request.GET.get("chapitre"))
    if chapitre_id:
        chapitre = get_object_or_404(chapitres, pk=chapitre_id)
    else:
        chapitre = chapitres.first()

    if request.method == "POST":
        if chapitre and request.POST.get("action") == "terminer":
            _, nouveau = ChapitreTermine.objects.get_or_create(candidats=candidat, chapitre=chapitre)
            if nouveau:
                messages.success(request, f"Le chapitre « {chapitre.nom} » est marqué comme terminé.")
            return redirect(f"{request.path}?chapitre={chapitre.pk}")
        messages.error(request, "Une erreur est survenue. Rechargez la page, puis réessayez.")
        return redirect(request.path)

    return render(request, "etudiant/chapitre_detail.html", {
        "etudiant": etudiant,
        "candidat": candidat,
        "module": module,
        "chapitre": chapitre,
        "chapitres": chapitres,
        "chapitres_termines": set(candidat.chapitres_termines.values_list("chapitre_id", flat=True)),
    })


@etudiant_requis
def etudiant_paiements(request):
    """Paiements de l'étudiant, avec le payé et le reste de chaque formation.

    Seules les candidatures acceptées comptent. Le reste est calculé formation
    par formation : un trop-perçu sur l'une ne réduit pas ce qui est dû ailleurs.
    """
    etudiant = request.etudiant
    inscriptions = _ajouter_finances(
        etudiant.candidats.filter(statut="accepte")
        .select_related("formation", "configVague")
        .order_by("-date_candidature")
    )
    return render(request, "etudiant/paiements.html", {
        "etudiant": etudiant,
        "candidatures_acceptees": inscriptions,
        # L'historique est complet : les paiements annulés y sont signalés.
        "paiements": Paiement.objects.filter(candidats__etudiant=etudiant)
                     .select_related("formation", "candidats").order_by("-date", "-pk"),
        "montant_du": sum((i.finances["prix"] for i in inscriptions), Decimal("0")),
        "total_paye": sum((i.finances["total_paye"] for i in inscriptions), Decimal("0")),
        "reste_a_payer": sum((i.finances["reste"] for i in inscriptions), Decimal("0")),
    })


def _supprimer_compte_etudiant(etudiant_id):
    """Ferme définitivement le compte (suppression « logique »).

    Rien n'est effacé, sauf le mot de passe : le dossier reste disponible pour
    l'administration. L'étudiant peut revenir avec la même adresse, mais avec
    un nouveau compte vide.
    """
    with transaction.atomic():
        etudiant = Etudiants.actifs.select_for_update().filter(pk=etudiant_id).first()
        if etudiant is None:
            return  # déjà supprimé : on garde la première date
        etudiant.supprime_le = timezone.now()
        etudiant.mot_de_passe = ""
        etudiant.save(update_fields=["supprime_le", "mot_de_passe"])


def _profil_modifier_infos(request, etudiant):
    """Action « modifier_profil ». Retourne True si c'est enregistré."""
    nom = request.POST.get("nom", "").strip()
    prenom = request.POST.get("prenom", "").strip()
    photo = request.FILES.get("photo")
    telephone, erreur_telephone = normaliser_telephone(
        request.POST.get("telephone", ""), request.POST.get("telephone_region", "BJ")
    )
    erreurs = []
    if not nom_personne_valide(nom):
        erreurs.append("Saisissez un nom valide (lettres, espaces, apostrophes ou tirets).")
    if not nom_personne_valide(prenom):
        erreurs.append("Saisissez un prénom valide (lettres, espaces, apostrophes ou tirets).")
    if not request.POST.get("telephone", "").strip():
        erreurs.append("Saisissez votre numéro de téléphone.")
    elif erreur_telephone:
        erreurs.append(erreur_telephone)
    niveau = request.POST.get("niveau_etudes", "").strip()
    if niveau and niveau not in NIVEAUX_ETUDES_RECONNUS:
        erreurs.append("Choisissez votre niveau d’études dans la liste.")
    if photo:
        erreur = _erreur_image(photo, "La photo")
        if erreur:
            erreurs.append(erreur)
    if erreurs:
        _afficher_erreurs(request, erreurs)
        return False

    etudiant.nom = nom
    etudiant.prenom = prenom
    etudiant.telephone = telephone
    niveau = request.POST.get("niveau_etudes", "").strip()
    if niveau:  # sans nouveau choix, on garde le niveau déjà enregistré
        etudiant.niveau_etudes = niveau
    # update_fields : on n'écrase jamais est_bloque ni supprime_le, qui ont pu
    # être modifiés par l'administration pendant ce temps.
    champs = ["nom", "prenom", "telephone", "niveau_etudes"]
    if photo:
        etudiant.photo = photo
        champs.append("photo")
    etudiant.save(update_fields=champs)
    messages.success(request, "Vos informations ont été mises à jour.")
    return True


def _profil_changer_mot_de_passe(request, etudiant):
    """Action « changer_mot_de_passe ». Retourne True si c'est enregistré."""
    nouveau = request.POST.get("nouveau_mot_de_passe", "")
    if not check_password(request.POST.get("ancien_mot_de_passe", ""), etudiant.mot_de_passe):
        messages.error(request, "Le mot de passe actuel est incorrect.")
    elif not mot_de_passe_valide(nouveau):
        messages.error(request, "Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre.")
    elif nouveau != request.POST.get("confirmation_mot_de_passe", ""):
        messages.error(request, "Les deux nouveaux mots de passe ne correspondent pas.")
    else:
        etudiant.mot_de_passe = make_password(nouveau)
        etudiant.save(update_fields=["mot_de_passe"])
        # Nouvelle empreinte pour CETTE session : l'étudiant reste connecté ici,
        # ses autres sessions (autre appareil, autre personne) sont fermées.
        request.session[SESSION_ETUDIANT_HASH] = _empreinte_etudiant(etudiant)
        messages.success(request, "Mot de passe modifié avec succès. Vos autres connexions ont été fermées.")
        return True
    return False


@etudiant_requis
def etudiant_profil(request):
    """Profil de l'étudiant. Actions POST : modifier_profil, changer_mot_de_passe, supprimer_compte."""
    etudiant = request.etudiant
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "modifier_profil":
            if _profil_modifier_infos(request, etudiant):
                return redirect("etudiant_profil")
        elif action == "changer_mot_de_passe":
            if _profil_changer_mot_de_passe(request, etudiant):
                return redirect("etudiant_profil")
        elif action == "supprimer_compte":
            # Les confirmations sont revérifiées ici : le contrôle de la page ne suffit pas.
            if request.POST.get("confirmation_suppression", "").strip() != "SUPPRIMER":
                messages.error(request, "Saisissez SUPPRIMER pour confirmer la suppression du compte.")
            elif not check_password(request.POST.get("mot_de_passe", ""), etudiant.mot_de_passe):
                messages.error(request, "Le mot de passe est incorrect. Votre compte n’a pas été supprimé.")
            else:
                _supprimer_compte_etudiant(etudiant.pk)
                # On retire seulement la session étudiant (admin et formateur restent connectés).
                _deconnecter_etudiant(request)
                request.session.pop("candidature_form_data", None)
                _vider_session_reset(request)
                messages.success(request, "Votre compte a été supprimé.")
                return redirect("connexion-etudiant")
            return redirect("etudiant_profil")

        return redirect("etudiant_profil")

    # Un niveau absent de la liste est ajouté aux choix : sinon le navigateur
    # afficherait le premier choix à sa place.
    niveau_hors_liste = ""
    if etudiant.niveau_etudes not in ("", "Non renseigné") + NIVEAUX_ETUDES_RECONNUS:
        niveau_hors_liste = etudiant.niveau_etudes
    return render(request, "etudiant/profil.html", {
        "etudiant": etudiant,
        "candidatures": etudiant.candidats.select_related("formation", "configVague").order_by("-date_candidature"),
        "niveau_hors_liste": niveau_hors_liste,
    })


# =============================================================================
# 10. Administration : vagues, tableau de bord, candidatures, étudiants
# =============================================================================

@admin_requis
def admin_configuration_initiale(request):
    if request.method == "POST":
        donnees = {
            "nom": request.POST.get("nom", "").strip(),
            "date_debut": request.POST.get("date_debut", "").strip(),
            "date_fin": request.POST.get("date_fin", "").strip(),
            "annee_academique": request.POST.get("annee_academique", "").strip(),
        }
        erreurs = []
        if not donnees["nom"] or len(donnees["nom"]) > 100:
            erreurs.append("Le nom de la vague est invalide.")
        elif ConfigVague.objects.filter(nom__iexact=donnees["nom"]).exists():
            erreurs.append("Ce nom de vague est déjà utilisé.")

        annee = re.fullmatch(r"(\d{4})-(\d{4})", donnees["annee_academique"])
        if not annee or int(annee.group(2)) != int(annee.group(1)) + 1:
            erreurs.append("L’année académique est invalide.")

        # Même lecture des dates que pour les autres vagues : du début du premier
        # jour à la fin du dernier jour, années entre 2000 et 2100.
        debut, fin, erreurs_dates = _lire_dates_vague(
            donnees["date_debut"], donnees["date_fin"], donnees["annee_academique"] if annee else ""
        )
        erreurs += erreurs_dates

        if erreurs:
            _afficher_erreurs(request, erreurs)
            request.session["configuration_initiale_data"] = donnees
            return redirect("admin_configuration_initiale")

        try:
            ConfigVague.objects.create(
                nom=donnees["nom"],
                date_debut=debut,
                date_fin=fin,
                annee_academique=donnees["annee_academique"],
                est_courante=True,
            )
        except IntegrityError:
            _afficher_erreurs(request, ["La vague n’a pas pu être créée. Vérifiez son nom et son état."])
            request.session["configuration_initiale_data"] = donnees
            return redirect("admin_configuration_initiale")

        messages.success(request, "La première vague a été créée.")
        return redirect("admin_dashboard")

    return render(request, "administration/configuration_initiale.html", {
        "donnees": request.session.pop("configuration_initiale_data", {}),
    })


def _erreurs_nouvelle_vague(donnees):
    """Erreurs du formulaire « Configurer une vague ». Retourne (erreurs, début, fin)."""
    erreurs = []
    nom = donnees["nom"]
    if not nom:
        erreurs.append("Le nom de la vague est obligatoire.")
    elif len(nom) > 100:
        erreurs.append("Le nom de la vague ne doit pas dépasser 100 caractères.")
    elif ConfigVague.objects.filter(nom__iexact=nom).exists():
        erreurs.append("Ce nom de vague est déjà utilisé. Choisissez un autre nom.")

    # Année académique : deux années qui se suivent, ex. « 2026-2027 ».
    annee = re.fullmatch(r"(\d{4})-(\d{4})", donnees["annee_academique"])
    if not annee or int(annee.group(2)) != int(annee.group(1)) + 1:
        erreurs.append("L’année doit être au format AAAA-AAAA, par exemple 2026-2027.")

    date_debut, date_fin, erreurs_dates = _lire_dates_vague(
        donnees["date_debut"], donnees["date_fin"], donnees["annee_academique"]
    )
    return erreurs + erreurs_dates, date_debut, date_fin


@admin_requis
def admin_configuration_vague(request):
    """Création d'une vague. Si elle devient la vague en cours, l'ancienne passe en suivi.

    Remplacer la vague en cours demande une confirmation (case cochée).
    """
    if request.method == "POST":
        donnees = {
            "nom": request.POST.get("nom", "").strip(),
            "annee_academique": request.POST.get("annee_academique", "").strip(),
            "date_debut": request.POST.get("date_debut", "").strip(),
            "date_fin": request.POST.get("date_fin", "").strip(),
            "est_active": request.POST.get("est_active") == "on",
        }
        erreurs, date_debut, date_fin = _erreurs_nouvelle_vague(donnees)
        if erreurs:
            _afficher_erreurs(request, erreurs)
            request.session["configuration_vague_data"] = donnees
            return redirect("admin_configuration_vague")

        confirmation = request.POST.get("confirmer_remplacement") == "1"
        try:
            with transaction.atomic():
                vague_actuelle = ConfigVague.objects.select_for_update().filter(est_courante=True).first()
                if donnees["est_active"] and vague_actuelle and not confirmation:
                    # On redemande à l'admin de confirmer le remplacement.
                    request.session["configuration_vague_data"] = donnees
                    request.session["confirmation_remplacement_vague"] = True
                    return redirect("admin_configuration_vague")
                if donnees["est_active"] and vague_actuelle:
                    # L'ancienne vague passe en suivi (pas archivée : paiements et résultats continuent).
                    vague_actuelle.est_courante = False
                    vague_actuelle.save(update_fields=["est_courante"])
                ConfigVague.objects.create(
                    nom=donnees["nom"],
                    annee_academique=donnees["annee_academique"],
                    date_debut=date_debut,
                    date_fin=date_fin,
                    est_courante=donnees["est_active"],
                )
        except IntegrityError:  # même nom créé au même moment
            messages.error(request, "Ce nom de vague est déjà utilisé. Choisissez un autre nom.")
            request.session["configuration_vague_data"] = donnees
            return redirect("admin_configuration_vague")

        messages.success(request, f"La vague « {donnees['nom']} » a été enregistrée.")
        return redirect("admin_dashboard")

    return render(request, "administration/configuration_vague.html", {
        "donnees": request.session.pop("configuration_vague_data", None),
        "vague_courante": _vague_courante(),
        "confirmation_remplacement": request.session.pop("confirmation_remplacement_vague", False),
        "noms_vagues": list(ConfigVague.objects.values_list("nom", flat=True)),
    })


def _suite_valeurs(points):
    """Valeurs d'une série, séparées par des virgules (pour dessiner une sparkline)."""
    return ",".join(str(point["valeur"]) for point in points)


@admin_requis
def admin_dashboard(request):
    """Tableau de bord : chiffres clés, activité mensuelle, complétion et à traiter.

    Toutes les données sont calculées en lecture seule à partir des
    candidatures, chapitres terminés et paiements enregistrés.
    """
    vague_courante = _vague_courante()
    toutes = _sans_attentes_supprimees(Candidats.objects.all())
    if vague_courante:
        candidatures = _sans_attentes_supprimees(Candidats.objects.filter(configVague=vague_courante))
        perimetre = candidatures
        libelle_perimetre = vague_courante.nom
    else:
        candidatures = toutes
        perimetre = toutes
        libelle_perimetre = "Toutes les vagues"

    nb_candidatures = perimetre.count()
    nb_etudiants = len(set(perimetre.values_list("etudiant_id", flat=True)))
    candidatures_recentes = (
        perimetre.select_related("etudiant", "formation").order_by("-date_candidature")[:5]
    )

    # Inscriptions acceptées (hors comptes supprimés) : progression et finances.
    inscriptions = _ajouter_finances(
        _calculer_progressions(
            perimetre.filter(statut="accepte", etudiant__supprime_le__isnull=True)
            .select_related("formation")
        )
    )
    nb_inscriptions_a_encaisser = len([i for i in inscriptions if i.finances["reste"] > 0])
    reste_a_encaisser = sum((i.finances["reste"] for i in inscriptions), Decimal("0"))

    # Complétion par formation : effectif, progression moyenne, formation terminée.
    par_formation = {}
    for inscription in inscriptions:
        ligne = par_formation.setdefault(inscription.formation_id, {
            "formation": inscription.formation, "nb": 0, "somme": 0, "termines": 0,
        })
        ligne["nb"] += 1
        ligne["somme"] += inscription.progression
        if inscription.progression >= 100:
            ligne["termines"] += 1
    completion_formations = [
        {
            "formation": ligne["formation"],
            "nb": ligne["nb"],
            "progression_moyenne": round(ligne["somme"] / ligne["nb"]),
            "termines": ligne["termines"],
            "part_termines": round(ligne["termines"] * 100 / ligne["nb"]),
        }
        for ligne in par_formation.values()
    ]
    completion_formations.sort(key=lambda ligne: (-ligne["nb"], ligne["formation"].nom))

    # Activité des 7 derniers jours : même définition que la liste des étudiants
    # (compte créé ou chapitre terminé cette semaine-là).
    maintenant = timezone.localtime()
    une_semaine = timezone.now() - timedelta(days=7)
    debut_mois = timezone.make_aware(datetime(maintenant.year, maintenant.month, 1))
    termines = ChapitreTermine.objects.filter(candidats__etudiant__supprime_le__isnull=True)
    nb_etudiants_actifs = Etudiants.actifs.filter(
        Q(date_inscription__gte=une_semaine) | Q(candidats__chapitres_termines__date__gte=une_semaine)
    ).distinct().count()
    # Série quotidienne (7 jours) des étudiants actifs : compte créé ou chapitre terminé.
    jours_semaine = [maintenant.date() - timedelta(days=i) for i in range(6, -1, -1)]
    actifs_par_jour = {jour: set() for jour in jours_semaine}
    for quand, etudiant_id in Etudiants.actifs.filter(
        date_inscription__gte=une_semaine
    ).values_list("date_inscription", "id"):
        jour = timezone.localtime(quand).date()
        if jour in actifs_par_jour:
            actifs_par_jour[jour].add(etudiant_id)
    for quand, etudiant_id in termines.filter(date__gte=une_semaine).values_list(
        "date", "candidats__etudiant_id"
    ):
        jour = timezone.localtime(quand).date()
        if jour in actifs_par_jour and etudiant_id:
            actifs_par_jour[jour].add(etudiant_id)
    spark_etudiants_actifs = ",".join(str(len(actifs_par_jour[jour])) for jour in jours_semaine)
    graph_chapitres_mois = graphiques.par_mois(termines, "date")
    nb_chapitres_ce_mois = termines.filter(date__gte=debut_mois).count()

    # Encaissements : vague en cours, ou toutes les vagues s'il n'y en a pas.
    paiements = Paiement.objects.filter(annule_le__isnull=True)
    if vague_courante:
        paiements = paiements.filter(configVague=vague_courante)
    encaisse = paiements.aggregate(total=Sum("montant"))["total"] or Decimal("0")
    graph_encaissement = graphiques.par_mois(paiements, "date", champ_somme="montant")

    # Graphiques (lecture seule) : évolution, statuts, formations.
    graph_mois = graphiques.par_mois(toutes, "date_candidature")
    graph_duo = graphiques.deux_series_par_mois(toutes, "date_candidature", termines, "date")

    return render(request, "administration/dashboard.html", {
        "graph_duo": graph_duo,
        "graph_statuts": graphiques.statuts_candidatures(perimetre),
        "graph_formations": graphiques.par_formation(perimetre),
        "completion_formations": completion_formations,
        "vague_courante": vague_courante,
        "libelle_perimetre": libelle_perimetre,
        "nb_candidatures": nb_candidatures,
        # Inclut les candidatures en attente des vagues en suivi, encore à traiter.
        "nb_candidatures_attente": _candidatures_a_gerer(vague_courante).filter(statut="en_attente").count(),
        "nb_etudiants": nb_etudiants,
        "nb_etudiants_actifs": nb_etudiants_actifs,
        "nb_chapitres_termines": termines.count(),
        "nb_chapitres_ce_mois": nb_chapitres_ce_mois,
        "nb_inscriptions_a_encaisser": nb_inscriptions_a_encaisser,
        "reste_a_encaisser": reste_a_encaisser,
        "encaisse": encaisse,
        "candidatures_recentes": candidatures_recentes,
        "nb_formations": Formation.objects.count(),
        "nb_formations_actives": Formation.objects.filter(statut="active").count(),
        "nb_formateurs_actifs": Formateurs.objects.filter(actif=True).count(),
        # Séries des sparklines (valeurs séparées par des virgules).
        "spark_candidatures": _suite_valeurs(graph_mois),
        "spark_etudiants_actifs": spark_etudiants_actifs,
        "spark_chapitres": _suite_valeurs(graph_chapitres_mois),
        "spark_encaissement": _suite_valeurs(graph_encaissement),
    })


def _nom_vague(vague):
    """Nom de la vague avec son année académique, ex. « Vague 3 (2025-2026) »."""
    if vague is None:
        return "Aucune vague en cours"
    return f"{vague.nom} ({vague.annee_academique})" if vague.annee_academique else vague.nom


def _reponse_pdf(nom_fichier, titre, entetes, lignes, filtres="", vague=None):
    """Fichier PDF à télécharger : tableau en A4 paysage.

    Sur chaque page : un bandeau bleu (logo, titre, vague et année académique,
    date d'export) et un pied de page (« Page 2 / 5 »).
    entetes : titres des colonnes ; lignes : liste de listes de textes ;
    vague : la vague concernée (affichée avec son année académique).
    La bibliothèque reportlab est importée ici : si elle manque sur le serveur,
    seul l'export échoue, le reste du site continue de marcher.
    """
    from io import BytesIO

    from django.utils.html import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    bleu = colors.HexColor("#335CEC")
    vert = colors.HexColor("#22C55E")
    gris = colors.HexColor("#64748B")
    largeur, hauteur = landscape(A4)
    marge = 1.5 * cm
    hauteur_bandeau = 2.6 * cm
    logo = settings.BASE_DIR / "SarefAcademy" / "static" / "images" / "logo-saref-512x512.png"
    exporte_le = timezone.localtime().strftime("%d/%m/%Y à %H:%M")
    texte_vague = _nom_vague(vague)

    # --- Bandeau du haut et pied de page, dessinés sur chaque page ---
    def decor(canvas, numero, total):
        canvas.saveState()
        # Bandeau bleu (une seule couleur) avec un liseré vert : couleurs du logo.
        canvas.setFillColor(bleu)
        canvas.rect(0, hauteur - hauteur_bandeau, largeur, hauteur_bandeau, stroke=0, fill=1)
        canvas.setFillColor(vert)
        canvas.rect(0, hauteur - hauteur_bandeau - 0.12 * cm, largeur, 0.12 * cm, stroke=0, fill=1)
        # Logo dans un carré blanc arrondi.
        haut_logo = hauteur - 0.55 * cm - 1.5 * cm
        canvas.setFillColor(colors.white)
        canvas.roundRect(marge, haut_logo, 1.5 * cm, 1.5 * cm, 0.3 * cm, stroke=0, fill=1)
        if logo.exists():
            canvas.drawImage(str(logo), marge + 0.15 * cm, haut_logo + 0.15 * cm, 1.2 * cm, 1.2 * cm, mask="auto")
        # Nom de l'école et titre du document.
        gauche = marge + 1.9 * cm
        canvas.setFillColor(colors.HexColor("#DBE4FF"))
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.drawString(gauche, hauteur - 1.05 * cm, "SAREF ACADEMY")
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 19)
        canvas.drawString(gauche, hauteur - 1.85 * cm, titre)
        # À droite : vague, année académique et date d'export.
        droite = largeur - marge
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#C7D3FF"))
        canvas.drawRightString(droite, hauteur - 0.95 * cm, "VAGUE")
        canvas.setFont("Helvetica-Bold", 12)
        canvas.setFillColor(colors.white)
        canvas.drawRightString(droite, hauteur - 1.5 * cm, texte_vague)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#C7D3FF"))
        canvas.drawRightString(droite, hauteur - 2.05 * cm, f"Exporté le {exporte_le}")
        # Pied de page : trait fin, mention et numéro de page.
        canvas.setStrokeColor(colors.HexColor("#DBE2EC"))
        canvas.setLineWidth(0.6)
        canvas.line(marge, 1.25 * cm, largeur - marge, 1.25 * cm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(gris)
        canvas.drawString(marge, 0.8 * cm, "Saref Academy · document généré depuis l’espace en ligne")
        canvas.drawRightString(largeur - marge, 0.8 * cm, f"Page {numero} / {total}")
        canvas.restoreState()

    class CanevasNumerote(Canvas):
        """Garde les pages en mémoire pour écrire « Page 2 / 5 » (le total est connu à la fin)."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for numero, etat in enumerate(self._pages, start=1):
                self.__dict__.update(etat)
                decor(self, numero, total)
                super().showPage()
            super().save()

    # --- Tableau ---
    texte = ParagraphStyle("texte", fontName="Helvetica", fontSize=8.5, leading=11, textColor=colors.black)
    entete = ParagraphStyle("entete", parent=texte, fontName="Helvetica-Bold", textColor=colors.black)
    resume = ParagraphStyle("resume", parent=texte, fontSize=9, textColor=colors.HexColor("#334155"))

    # Paragraph : le texte long passe à la ligne dans sa cellule.
    # escape : un nom contenant « < » ou « & » ne casse pas la mise en page.
    # Première colonne « N° » : numéro de la ligne (1, 2, 3...).
    donnees = [[Paragraph("N°", entete)] + [Paragraph(escape(t), entete) for t in entetes]]
    donnees += [
        [Paragraph(str(numero), texte)] + [Paragraph(escape(str(v)), texte) for v in ligne]
        for numero, ligne in enumerate(lignes, start=1)
    ]
    if not lignes:
        donnees.append(["", Paragraph("Aucune donnée pour ces filtres.", texte)] + [""] * (len(entetes) - 1))

    # Colonne « N° » étroite ; les autres se partagent le reste de la largeur.
    largeur_utile = largeur - 2 * marge
    largeur_numero = 1.1 * cm
    largeurs = [largeur_numero] + [(largeur_utile - largeur_numero) / len(entetes)] * len(entetes)
    tableau = Table(donnees, colWidths=largeurs, repeatRows=1)  # en-tête répété sur chaque page
    tableau.setStyle(TableStyle([
        # Tableau en noir, blanc et gris : en-tête gris clair, lignes blanches,
        # grille grise complète (on voit les séparations des lignes et des colonnes).
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5E7EB")),
        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#9CA3AF")),
        ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#4B5563")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("SPAN", (1, 1), (-1, 1)) if not lignes else ("LEFTPADDING", (0, 0), (0, -1), 7),
    ]))

    # Au-dessus du tableau : seulement les filtres appliqués (s'il y en a).
    contenu = [tableau]
    if filtres:
        contenu = [Paragraph(f"<b>Filtres :</b> {escape(filtres)}", resume), Spacer(1, 8), tableau]

    tampon = BytesIO()
    document = SimpleDocTemplate(
        tampon, pagesize=landscape(A4), title=f"{titre} - Saref Academy",
        leftMargin=marge, rightMargin=marge,
        topMargin=hauteur_bandeau + 0.7 * cm, bottomMargin=1.8 * cm,
    )
    document.build(contenu, canvasmaker=CanevasNumerote)

    reponse = HttpResponse(tampon.getvalue(), content_type="application/pdf")
    reponse["Content-Disposition"] = f'attachment; filename="{nom_fichier}"'
    return reponse


def _texte_filtres(*morceaux):
    """Résumé lisible des filtres pour l'en-tête du PDF (les vides sont ignorés)."""
    return " · ".join(m for m in morceaux if m)


@admin_requis
def admin_candidatures(request):
    """Candidatures à gérer : filtres (statut, recherche, formation), tri, export CSV."""
    vague_courante = _vague_courante()
    candidatures = _candidatures_a_gerer(vague_courante).select_related("etudiant", "formation", "configVague")

    # Compteurs avant les filtres.
    nb_total = candidatures.count()
    nb_attente = candidatures.filter(statut="en_attente").count()
    nb_accepte = candidatures.filter(statut="accepte").count()
    nb_refuse = candidatures.filter(statut="refuse").count()

    statut = request.GET.get("statut", "").strip()
    if statut in ("attente", "en_attente"):
        candidatures = candidatures.filter(statut="en_attente")
    elif statut in ("accepte", "refuse"):
        candidatures = candidatures.filter(statut=statut)

    q = request.GET.get("q", "").strip()
    if q:
        candidatures = candidatures.filter(
            Q(etudiant__nom__icontains=q) | Q(etudiant__prenom__icontains=q) | Q(etudiant__email__icontains=q)
        )

    # Filtre par identifiant exact : « Développement web » n'inclut pas
    # « Développement web avancé ». Un identifiant invalide est ignoré.
    formation_choisie = Formation.objects.filter(pk=_lire_entier(request.GET.get("formation"))).first()
    formation_filtre = str(formation_choisie.pk) if formation_choisie else ""
    if formation_choisie:
        candidatures = candidatures.filter(formation=formation_choisie)

    tri = request.GET.get("tri", "").strip()
    if tri in ("nom", "Nom (A–Z)"):
        candidatures = candidatures.order_by("etudiant__nom", "etudiant__prenom")
    else:
        candidatures = candidatures.order_by("-date_candidature")

    # Export PDF de la liste filtrée (toutes les pages, pas seulement la page affichée).
    if request.GET.get("export") == "pdf":
        lignes = []
        for c in candidatures:
            lignes.append([
                c.etudiant.nom, c.etudiant.prenom, c.etudiant.email, c.etudiant.telephone,
                c.formation.nom, _nom_vague(c.configVague), c.get_statut_display(),
                timezone.localtime(c.date_candidature).strftime("%d/%m/%Y %H:%M"),
            ])
        return _reponse_pdf(
            "candidatures.pdf", "Candidatures",
            ["Nom", "Prénom", "Email", "Téléphone", "Formation", "Vague (année)", "Statut", "Date de candidature"],
            lignes,
            _texte_filtres(
                {"attente": "en attente", "en_attente": "en attente", "accepte": "acceptées", "refuse": "refusées"}.get(statut, ""),
                f"formation « {formation_choisie.nom} »" if formation_choisie else "",
                f"recherche « {q} »" if q else "",
            ),
            vague=vague_courante,
        )

    page_obj = Paginator(candidatures, 15).get_page(request.GET.get("page"))
    return render(request, "administration/candidatures.html", {
        "candidatures": page_obj,
        "page_obj": page_obj,
        "paginator": page_obj.paginator,
        "vague_courante": vague_courante,
        "formations": Formation.objects.order_by("nom"),
        "nb_total": nb_total,
        "nb_attente": nb_attente,
        "nb_accepte": nb_accepte,
        "nb_refuse": nb_refuse,
        "filtre_statut": statut,
        "filtre_q": q,
        "filtre_formation": formation_filtre,
        "filtre_tri": tri,
    })


# --- Décision sur une candidature (accepter, refuser, remettre en attente) ------

def _decision_autorisee(candidature):
    """L'état de la vague permet-il de décider ?

    Vague en cours : oui. Vague en suivi : seulement si la candidature est en
    attente. Vague archivée : non (il faut d'abord rouvrir son suivi).
    """
    vague = candidature.configVague
    if _est_archivee(vague):
        return False
    return vague.est_courante or candidature.statut == "en_attente"


def _acceptation_verrouillee(candidature):
    """Une acceptation ne peut plus être retirée s'il y a un paiement valide ou un résultat."""
    if candidature.statut != "accepte":
        return False
    a_paye = candidature.paiements.filter(annule_le__isnull=True).exists()
    return a_paye or candidature.resultat.exists()


def _a_repostule(candidature):
    """L'étudiant a-t-il une autre candidature non refusée à la même formation ?"""
    return (
        Candidats.objects.filter(etudiant_id=candidature.etudiant_id, formation_id=candidature.formation_id)
        .exclude(pk=candidature.pk)
        .exclude(statut="refuse")
        .exists()
    )


def _probleme_decision(candidat, nouveau_statut):
    """Vérifie si la décision demandée est permise. Retourne (niveau, message) ou None.

    niveau vaut messages.WARNING (rien à faire) ou messages.ERROR (règle non respectée).
    """
    if candidat.etudiant.supprime_le is not None:
        return messages.WARNING, "L’étudiant a supprimé son compte : aucune décision n’a été enregistrée."
    if not _decision_autorisee(candidat):
        return messages.WARNING, "La situation de cette vague a changé : aucune décision n’a été enregistrée."

    # Accepter / refuser : seulement une candidature en attente (double clic, page restée ouverte...).
    if nouveau_statut in ("accepte", "refuse") and candidat.statut != "en_attente":
        return messages.WARNING, (
            f"Une décision a déjà été prise ({candidat.get_statut_display().lower()}) : rien n’a été modifié. "
            "Pour la changer, ouvrez la candidature et utilisez « Corriger une erreur »."
        )

    if nouveau_statut == "en_attente":
        if _acceptation_verrouillee(candidat):
            return messages.ERROR, (
                "Impossible de retirer cette acceptation : l’étudiant a déjà un paiement ou un "
                "résultat enregistré. S’il arrête la formation, enregistrez le résultat « Abandon »."
            )
        if _a_repostule(candidat):
            return messages.ERROR, (
                "Impossible de remettre cette candidature en attente : l’étudiant a déjà "
                "une autre candidature pour cette formation."
            )
        if candidat.statut != "en_attente":
            # Ne pas contourner la règle : ni autre formation en cours, ni autre attente.
            autre = (
                _formation_en_cours(candidat.etudiant, exclure_candidature_id=candidat.pk)
                or _candidature_en_attente(candidat.etudiant, exclure_candidature_id=candidat.pk)
            )
            if autre:
                return messages.ERROR, (
                    "Impossible de remettre cette candidature en attente : l’étudiant a déjà une "
                    f"formation en cours ou une candidature en attente (« {autre.formation.nom} »)."
                )

    if nouveau_statut == "accepte":
        # Une seule formation à la fois.
        autre = _formation_en_cours(candidat.etudiant, exclure_candidature_id=candidat.pk)
        if autre:
            return messages.ERROR, (
                f"Impossible d’accepter cette candidature : l’étudiant suit déjà la formation "
                f"« {autre.formation.nom} ». Il pourra être accepté dans une autre formation "
                "après l’enregistrement de son résultat final."
            )
    return None


def _enregistrer_decision(request, candidat):
    """Accepte, refuse ou remet en attente une candidature, ou enregistre la note interne.

    Utilisé par la page de la candidature et par la page de la vague.
    Retourne False si la candidature n'existe plus (annulée par l'étudiant), True sinon.
    """
    if candidat.etudiant.supprime_le is not None:
        messages.warning(request, "L’étudiant a supprimé son compte : aucune décision ne peut être enregistrée.")
        return True
    if not _decision_autorisee(candidat):
        messages.warning(
            request,
            "Cette candidature est consultable mais ne peut plus être modifiée : "
            "sa vague est archivée, ou en suivi avec une décision déjà prise.",
        )
        return True

    nouveau_statut = request.POST.get("statut", "").strip()

    with transaction.atomic():
        # Verrous : la vague (comme les paiements) puis l'étudiant (comme ses
        # propres actions). Ensuite on relit la candidature : elle a pu changer.
        _verrouiller_vague(candidat.configVague_id)
        Etudiants.objects.select_for_update().filter(pk=candidat.etudiant_id).first()
        candidat = (
            Candidats.objects.select_for_update()
            .select_related("etudiant", "formation", "configVague")
            .filter(pk=candidat.pk)
            .first()
        )
        if candidat is None:
            messages.warning(request, "L’étudiant a annulé cette candidature : aucune décision n’a été enregistrée.")
            return False

        probleme = _probleme_decision(candidat, nouveau_statut)
        if probleme:
            niveau, texte = probleme
            messages.add_message(request, niveau, texte)
            return True

        if nouveau_statut == "accepte" and candidat.statut != "accepte":
            # Le prix est figé à l'acceptation : un changement de tarif ne touche
            # pas les inscrits (sauf s'il n'y a encore aucun paiement).
            a_paye = candidat.paiements.filter(annule_le__isnull=True).exists()
            if candidat.prix_inscription is None or not a_paye:
                candidat.prix_inscription = candidat.formation.prix
        if nouveau_statut in ("accepte", "refuse"):
            candidat.statut = nouveau_statut
            candidat.date_decision = timezone.now()
        elif nouveau_statut == "en_attente":
            candidat.statut = "en_attente"
            candidat.date_decision = None
        if "commentaire_admin" in request.POST:  # note interne, si le formulaire la contient
            candidat.commentaire_admin = request.POST["commentaire_admin"].strip()
        # update_fields : une candidature supprimée entre-temps n'est jamais recréée.
        candidat.save(update_fields=["statut", "date_decision", "commentaire_admin", "prix_inscription"])

        if nouveau_statut in ("accepte", "refuse"):
            texte = "acceptée" if nouveau_statut == "accepte" else "refusée"
            Notification.objects.create(
                etudiant=candidat.etudiant,
                message=f"Votre candidature pour la formation « {candidat.formation.nom} » a été {texte}.",
                lien="/etudiant/formations/",
            )

    if nouveau_statut in ("accepte", "refuse"):
        messages.success(request, f"La candidature de {candidat.etudiant} a été {'acceptée' if nouveau_statut == 'accepte' else 'refusée'}.")
    elif nouveau_statut == "en_attente":
        messages.success(request, f"La candidature de {candidat.etudiant} est en attente de décision.")
    else:
        messages.success(request, "La note interne a été enregistrée.")
    return True


@admin_requis
def admin_candidature_detail(request, pk):
    """Fiche d'une candidature : décision, correction, note interne."""
    candidat = get_object_or_404(Candidats.objects.select_related("etudiant", "formation", "configVague"), pk=pk)

    if request.method == "POST":
        if _enregistrer_decision(request, candidat):
            return redirect("admin_candidature_detail", pk=pk)
        return redirect("admin_candidatures")

    compte_supprime = candidat.etudiant.supprime_le is not None
    decision_possible = not compte_supprime and _decision_autorisee(candidat)
    # Décision déjà prise, qui peut encore être corrigée en cas d'erreur.
    decision_corrigeable = (
        decision_possible
        and candidat.statut != "en_attente"
        and not _acceptation_verrouillee(candidat)
        and not _a_repostule(candidat)
    )
    return render(request, "administration/candidature_detail.html", {
        "candidat": candidat,
        "autres_candidatures": Candidats.objects.filter(etudiant=candidat.etudiant)
                               .exclude(pk=candidat.pk).select_related("formation", "configVague")
                               .order_by("-date_candidature"),
        "decision_possible": decision_possible,
        "decision_corrigeable": decision_corrigeable,
        "compte_supprime": compte_supprime,
        # Simple rappel : anciens comptes supprimés avec la même adresse e-mail.
        "anciens_comptes": Etudiants.objects.filter(email__iexact=candidat.etudiant.email, supprime_le__isnull=False)
                           .exclude(pk=candidat.etudiant_id).order_by("-supprime_le"),
        "pk": pk,
    })


@admin_requis
def admin_etudiants(request):
    """Liste des comptes étudiants : filtres, recherche, export CSV.

    ?type= : « avec » / « sans » candidature, ou « supprimes » (comptes fermés).
    """
    # Statistiques (comptes non supprimés).
    total_etudiants = Etudiants.actifs.count()
    avec_candidature_count = Etudiants.actifs.filter(candidats__isnull=False).distinct().count()
    une_semaine = timezone.now() - timedelta(days=7)
    # Actifs cette semaine : inscrits récemment ou ayant terminé un chapitre.
    actifs_semaine = Etudiants.actifs.filter(
        Q(date_inscription__gte=une_semaine) | Q(candidats__chapitres_termines__date__gte=une_semaine)
    ).distinct().count()

    filtre_type = request.GET.get("type", "").strip()
    if filtre_type == "supprimes":
        etudiants = Etudiants.objects.filter(supprime_le__isnull=False)
    else:
        etudiants = Etudiants.actifs.all()
    if filtre_type == "avec":
        etudiants = etudiants.filter(candidats__isnull=False)
    elif filtre_type == "sans":
        etudiants = etudiants.filter(candidats__isnull=True)

    q = request.GET.get("q", "").strip()
    if q:
        etudiants = etudiants.filter(
            Q(nom__icontains=q) | Q(prenom__icontains=q) | Q(email__icontains=q) | Q(telephone__icontains=q)
        )
    # Filtre par identifiant exact (voir admin_candidatures).
    formation_choisie = Formation.objects.filter(pk=_lire_entier(request.GET.get("formation"))).first()
    formation_filtre = str(formation_choisie.pk) if formation_choisie else ""
    if formation_choisie:
        etudiants = etudiants.filter(candidats__formation=formation_choisie)
    statut_filtre = request.GET.get("statut", "").strip().lower()
    if statut_filtre in ("bloqué", "bloque"):
        etudiants = etudiants.filter(est_bloque=True)
    elif statut_filtre == "actif":
        etudiants = etudiants.filter(est_bloque=False)

    # distinct : un étudiant avec plusieurs candidatures n'apparaît qu'une fois.
    # nb_candidatures : nombre de candidatures de chaque étudiant (affiché dans la liste).
    etudiants = etudiants.distinct().annotate(
        nb_candidatures=Count("candidats", distinct=True)
    ).order_by("-date_inscription")

    # Export PDF de la liste filtrée (toutes les pages, pas seulement la page affichée).
    if request.GET.get("export") == "pdf":
        lignes = []
        for e in etudiants:
            lignes.append([
                e.nom, e.prenom, e.email, e.telephone, e.niveau_etudes, e.nb_candidatures,
                timezone.localtime(e.date_inscription).strftime("%d/%m/%Y"),
                "Bloqué" if e.est_bloque else "Actif",
            ])
        return _reponse_pdf(
            f"etudiants_{filtre_type or 'tous'}.pdf", "Étudiants",
            ["Nom", "Prénom", "Email", "Téléphone", "Niveau d'études", "Candidatures",
             "Inscrit le", "Statut"],
            lignes,
            _texte_filtres(
                {"avec": "avec candidature", "sans": "sans candidature", "supprimes": "comptes supprimés"}.get(filtre_type, ""),
                f"formation « {formation_choisie.nom} »" if formation_choisie else "",
                {"actif": "actifs", "bloque": "bloqués", "bloqué": "bloqués"}.get(statut_filtre, ""),
                f"recherche « {q} »" if q else "",
            ),
            vague=_vague_courante(),
        )

    page_obj = Paginator(etudiants, 15).get_page(request.GET.get("page"))
    return render(request, "administration/etudiants.html", {
        "etudiants": page_obj,
        "page_obj": page_obj,
        "paginator": page_obj.paginator,
        "formations": Formation.objects.order_by("nom"),
        "total_etudiants": total_etudiants,
        "avec_candidature_count": avec_candidature_count,
        "sans_candidature_count": total_etudiants - avec_candidature_count,
        "actifs_semaine": actifs_semaine,
        "bloques_count": Etudiants.actifs.filter(est_bloque=True).count(),
        "supprimes_count": Etudiants.objects.filter(supprime_le__isnull=False).count(),
        "filtre_type": filtre_type,
        "filtre_q": q,
        "filtre_formation": formation_filtre,
        "filtre_statut": statut_filtre,
    })


@admin_requis
def admin_etudiant_detail(request, pk):
    """Fiche d'un étudiant. POST : bloque ou débloque son accès à toutes ses formations."""
    etudiant = get_object_or_404(Etudiants, pk=pk)

    if request.method == "POST":
        # L'action est envoyée par le formulaire (et non « inverser l'état ») :
        # un double clic, ou deux admins en même temps, donnent le même résultat.
        action = request.POST.get("action")
        if action not in ("bloquer", "debloquer"):
            messages.error(request, "Action impossible. Rechargez la page, puis réessayez.")
            return redirect("admin_etudiant_detail", pk=etudiant.pk)
        etudiant.est_bloque = action == "bloquer"
        etudiant.save(update_fields=["est_bloque"])
        if etudiant.est_bloque:
            messages.warning(request, f"L’accès de {etudiant.prenom} {etudiant.nom} a été bloqué.")
        else:
            messages.success(request, f"L’accès de {etudiant.prenom} {etudiant.nom} a été rétabli.")
        return redirect("admin_etudiant_detail", pk=etudiant.pk)

    parcours = _ajouter_suivi_chapitres(_calculer_progressions(list(
        etudiant.candidats.filter(statut="accepte").select_related("formation")
    )))
    candidatures = list(etudiant.candidats.select_related("formation", "configVague").order_by("-date_candidature"))
    # Même calcul que Finance et l'espace étudiant : seulement les inscriptions acceptées.
    inscriptions = _ajouter_resultats(parcours)
    inscriptions_en_cours = [i for i in inscriptions if i.dernier_resultat is None]
    suivi_par_pk = {i.pk: i for i in inscriptions}
    for candidature in candidatures:
        candidature.suivi = suivi_par_pk.get(candidature.pk)
    derniere_activite = (
        ChapitreTermine.objects.filter(candidats__etudiant=etudiant)
        .select_related("chapitre").order_by("-date").first()
    )
    return render(request, "administration/etudiant_detail.html", {
        "etudiant": etudiant,
        "est_bloque": etudiant.est_bloque,
        "candidatures": candidatures,
        "nb_candidatures": len(candidatures),
        "nb_acceptees": len(inscriptions),
        "inscriptions": inscriptions,
        "paiements": Paiement.objects.filter(candidats__etudiant=etudiant)
                     .select_related("formation", "candidats").order_by("-date", "-pk"),
        "total_paye": sum((i.finances["total_paye"] for i in inscriptions), Decimal("0")),
        "total_du": sum((i.finances["prix"] for i in inscriptions), Decimal("0")),
        "reste_a_payer": sum((i.finances["reste"] for i in inscriptions), Decimal("0")),
        # Inscriptions non soldées, y compris dans une vague archivée.
        "inscriptions_a_payer": [i for i in inscriptions if i.finances["reste"] > 0],
        "derniere_activite": derniere_activite,
        "chapitres_restants": sum(i.nb_chapitres_restants for i in inscriptions_en_cours),
        "whatsapp_url": _lien_whatsapp(etudiant.telephone, indicatif_par_defaut="229") or "#",
    })


# =============================================================================
# 11. Administration : finance et résultats (toujours pour une vague)
# =============================================================================

def _erreurs_paiement(request, candidat):
    """Vérifie le formulaire de paiement. Retourne (erreurs, montant, date du paiement)."""
    erreurs = []
    if candidat is None:
        erreurs.append("Choisissez un étudiant inscrit à cette vague.")

    # Montant : en francs entiers, sauf pour solder un reste avec centimes.
    montant = _lire_prix(request.POST.get("montant"))
    if not montant:
        erreurs.append("Le montant doit être un nombre valide, supérieur à 0.")
    elif candidat:
        reste = _situation_financiere(candidat, _total_paye(candidat))["reste"]
        if montant > reste:
            erreurs.append(f"Le montant dépasse le reste à payer ({_fcfa(reste)} FCFA).")
        elif montant != montant.to_integral_value() and montant != reste:
            erreurs.append("Le montant doit être en francs entiers, sans centimes.")

    if request.POST.get("mode", "") not in dict(Paiement.MODE_CHOICES):
        erreurs.append("Choisissez un mode de paiement.")

    # Date : aujourd'hui par défaut, jamais dans le futur.
    date_paiement = timezone.now()
    date_texte = request.POST.get("date", "")
    if date_texte:
        try:
            jour = datetime.strptime(date_texte, "%Y-%m-%d")
            if jour.date() > timezone.localdate():
                erreurs.append("La date du paiement ne peut pas être dans le futur.")
            elif jour.year < ANNEE_MIN:  # évite l'erreur 500 d'une date en l'an 1
                erreurs.append(f"La date du paiement doit être postérieure à {ANNEE_MIN}.")
            else:
                date_paiement = timezone.make_aware(jour)
        except ValueError:
            erreurs.append("La date du paiement n’est pas valide.")
    return erreurs, montant, date_paiement


def _enregistrer_paiement(request, vague, candidat_id=None):
    """Enregistre un paiement (Finance, page de la vague, dossier de l'apprenant).

    candidat_id impose l'inscription (dans le dossier). Le verrou sur la vague
    est pris avant de calculer le reste : deux paiements envoyés en même temps
    ne peuvent pas dépasser le prix.
    """
    # Jeton unique du formulaire : un même formulaire envoyé deux fois (double
    # clic, page rechargée) n'enregistre qu'un seul paiement.
    try:
        jeton = uuid.UUID(request.POST.get("jeton", ""))
    except ValueError:
        messages.error(request, "Le formulaire n’est plus valable. Rechargez la page et réessayez.")
        return

    with transaction.atomic():
        vague = _verrouiller_vague(vague.pk)
        if vague is None:
            messages.error(request, "Cette vague n’existe plus. Choisissez-en une autre dans « Vagues & années ».")
            return
        if Paiement.objects.filter(jeton=jeton).exists():
            messages.info(request, "Ce paiement a déjà été enregistré : il n’a pas été ajouté une deuxième fois.")
            return

        candidat = _inscription_de_la_vague(vague, candidat_id or request.POST.get("candidat"))
        erreurs, montant, date_paiement = _erreurs_paiement(request, candidat)
        if erreurs:
            _afficher_erreurs(request, erreurs)
            return

        # Ce paiement solde-t-il une formation dont l'admission était suspendue ?
        _ajouter_resultats([candidat])
        admission_retablie = candidat.admission_suspendue and montant == candidat.reste_a_payer

        Paiement.objects.create(
            candidats=candidat,
            configVague=vague,
            formation=candidat.formation,
            montant=montant,
            date=date_paiement,
            mode=request.POST["mode"],
            jeton=jeton,
        )

    message = f"Paiement de {_fcfa(montant)} FCFA enregistré pour {candidat.etudiant}."
    if admission_retablie:
        message += " La formation est soldée : son statut « Admis » est rétabli."
    messages.success(request, message)


def _statut_finance(inscription):
    """« solde » (tout payé), « partiel » (au moins un versement) ou « aucun »."""
    if inscription.finances["solde"]:
        return "solde"
    if inscription.finances["total_paye"] > 0:
        return "partiel"
    return "aucun"


def _recherche_dans(inscriptions, q):
    """Garde les inscriptions dont l'étudiant ou la formation contient le texte cherché."""
    if not q:
        return inscriptions
    q = q.lower()
    resultat = []
    for i in inscriptions:
        texte = f"{i.etudiant.prenom} {i.etudiant.nom} {i.etudiant.email} {i.formation.nom}".lower()
        if q in texte:
            resultat.append(i)
    return resultat


# Périodes proposées pour les encaissements de Finance (valeur => libellé).
PERIODES_FINANCE = (
    ("1", "1 mois"),
    ("3", "3 mois"),
    ("6", "6 mois"),
    ("12", "12 mois"),
    ("tout", "Tout"),
)


@admin_requis
def admin_finance(request):
    """Paiements des apprenants d'une vague.

    GET : indicateurs, tarifs et liste des inscriptions avec payé / reste.
          Filtres : ?formation=<id>, ?statut=solde|partiel|aucun, ?q=<recherche>.
          Période des encaissements (graphiques) : ?periode=1|3|6|12|tout.
    POST : enregistrement d'un paiement (possible même si la vague est archivée).
    """
    vague = _vague_selectionnee(request)
    if request.method == "POST" and vague:
        _enregistrer_paiement(request, vague)
        return _redirection_vague("admin_finance", vague)
    if request.method == "POST":
        messages.error(request, "Aucune vague n’est sélectionnée. Le paiement n’a pas été enregistré.")
        return redirect("admin_finance")

    # Toutes les inscriptions de la vague, avec leur situation financière.
    inscriptions_vague = []
    if vague:
        inscriptions_vague = _ajouter_finances(
            Candidats.objects.filter(configVague=vague, statut="accepte")
            .select_related("etudiant", "formation")
            .order_by("etudiant__nom", "etudiant__prenom")
        )
    for inscription in inscriptions_vague:
        inscription.statut_finance = _statut_finance(inscription)

    # Formations de la vague (pour le select), puis filtre par formation.
    formations_vague = sorted({i.formation for i in inscriptions_vague}, key=lambda f: f.nom)
    filtre_formation = request.GET.get("formation", "")
    if not any(str(f.pk) == filtre_formation for f in formations_vague):
        filtre_formation = ""
    if filtre_formation:
        inscriptions = [i for i in inscriptions_vague if str(i.formation_id) == filtre_formation]
    else:
        inscriptions = inscriptions_vague

    # Indicateurs : ils suivent la formation choisie (pas le statut ni la recherche).
    stats = {
        "total": len(inscriptions),
        "encaisse": sum((i.finances["total_paye"] for i in inscriptions), Decimal("0")),
        "reste": sum((i.finances["reste"] for i in inscriptions), Decimal("0")),
        "attendu": sum((i.finances["prix"] for i in inscriptions), Decimal("0")),
        "solde": len([i for i in inscriptions if i.statut_finance == "solde"]),
        "partiel": len([i for i in inscriptions if i.statut_finance == "partiel"]),
        "aucun": len([i for i in inscriptions if i.statut_finance == "aucun"]),
    }
    # Part de l'objectif déjà encaissée (jamais au-delà de 100 %).
    stats["taux_encaissement"] = (
        min(round(stats["encaisse"] * 100 / stats["attendu"]), 100) if stats["attendu"] else 0
    )
    stats["taux_solde"] = round(stats["solde"] * 100 / stats["total"]) if stats["total"] else 0

    # Détail par statut : effectif, part des inscriptions, montants encaissé et restant.
    detail_situation = []
    for statut, libelle, ton in (
        ("solde", "Soldées", "success"),
        ("partiel", "Paiement partiel", "brand"),
        ("aucun", "Aucun paiement", "danger"),
    ):
        lignes = [i for i in inscriptions if i.statut_finance == statut]
        detail_situation.append({
            "libelle": libelle,
            "ton": ton,
            "nb": len(lignes),
            "part": round(len(lignes) * 100 / stats["total"]) if stats["total"] else 0,
            "encaisse": sum((i.finances["total_paye"] for i in lignes), Decimal("0")),
            "reste": sum((i.finances["reste"] for i in lignes), Decimal("0")),
        })

    # Tarif et nombre d'inscrits de chaque formation de la vague.
    tarifs = []
    for formation in formations_vague:
        nb = len([i for i in inscriptions_vague if i.formation_id == formation.pk])
        tarifs.append({"formation": formation, "nb_inscrits": nb})

    # Inscriptions qui peuvent encore recevoir un paiement (formulaire) : toute la vague.
    a_encaisser = [i for i in inscriptions_vague if not i.finances["solde"]]
    # ?payer=<id> : ouvre directement le formulaire pour cet étudiant.
    payer_id = _lire_entier(request.GET.get("payer"))
    payer = payer_id if any(i.pk == payer_id for i in a_encaisser) else None

    # Liste affichée : filtre de statut puis recherche.
    filtre_statut = request.GET.get("statut", "")
    q = request.GET.get("q", "").strip()
    liste = inscriptions
    if filtre_statut in ("solde", "partiel", "aucun"):
        liste = [i for i in liste if i.statut_finance == filtre_statut]
    liste = _recherche_dans(liste, q)
    page_obj = Paginator(liste, 20).get_page(request.GET.get("page"))

    # Graphiques (lecture seule) : situation des inscriptions, encaissements de la vague.
    paiements_vague = Paiement.objects.filter(configVague=vague) if vague else Paiement.objects.none()
    graph_situation = [
        {"libelle": "Soldées", "valeur": stats["solde"], "ton": "success"},
        {"libelle": "Paiement partiel", "valeur": stats["partiel"], "ton": "warning"},
        {"libelle": "Aucun paiement", "valeur": stats["aucun"], "ton": "neutral"},
    ]

    # Période des encaissements : 1, 3, 6 ou 12 derniers mois, ou tout l'historique.
    periode = request.GET.get("periode", "6")
    if periode not in dict(PERIODES_FINANCE):
        periode = "6"
    paiements_valides = paiements_vague.filter(annule_le__isnull=True)
    if periode == "tout":
        nb_mois = None
        paiements_periode = paiements_valides
        libelle_periode = "toutes périodes"
    else:
        nb_mois = int(periode)
        paiements_periode = paiements_valides.filter(date__gte=graphiques.debut_periode(nb_mois))
        libelle_periode = f"{nb_mois} dernier{'s' if nb_mois > 1 else ''} mois"

    return render(request, "administration/finance.html", {
        "graph_situation": graph_situation,
        "graph_encaisse_mois": graphiques.par_mois(
            paiements_valides, "date", nb_mois=nb_mois, champ_somme="montant"
        ),
        "graph_modes": graphiques.paiements_par_mode(paiements_periode, Paiement.MODE_CHOICES),
        "detail_situation": detail_situation,
        "periodes": PERIODES_FINANCE,
        "periode": periode,
        "libelle_periode": libelle_periode,
        "vague": vague,
        "est_archivee": bool(vague) and _est_archivee(vague),
        "inscriptions": page_obj,
        "page_obj": page_obj,
        "tarifs": tarifs,
        "stats": stats,
        "a_encaisser": a_encaisser,
        "payer": payer,
        "modes": Paiement.MODE_CHOICES,
        "jeton": uuid.uuid4(),  # identifiant unique de ce formulaire (anti-doublon)
        "filtre_statut": filtre_statut,
        "filtre_q": q,
        "formations": formations_vague,
        "filtre_formation": filtre_formation,
        "aujourdhui": timezone.localdate(),
    })


def _resultat_modifiable(inscription, est_archivee):
    """Dans une vague archivée, une décision finale valable est protégée.

    Un résultat manquant ou une attestation restent possibles.
    À appeler après _ajouter_resultats().
    """
    # resultat_saisi (et non dernier_resultat) : un « Admis » suspendu pour
    # impayé reste une décision enregistrée, qu'on ne change pas sans rouvrir.
    resultat = inscription.resultat_saisi
    return not est_archivee or resultat is None or resultat.decision == "admis"


def _erreurs_resultat(candidat, decision, attestation, vague):
    """Vérifie un résultat avant de l'enregistrer. Retourne la liste des erreurs."""
    erreurs = []
    if candidat is None:
        erreurs.append("Choisissez un étudiant inscrit à cette vague.")
    if decision not in dict(Resultat.DECISION_CHOICES):
        erreurs.append("Choisissez une décision.")
    elif candidat and decision == "admis":
        # « Admis » (et l'attestation) seulement si tout est payé.
        reste = _situation_financiere(candidat, _total_paye(candidat))["reste"]
        if reste > 0:
            erreurs.append(
                f"Impossible d’enregistrer « Admis » ou une attestation : {candidat.etudiant} "
                f"doit encore {_fcfa(reste)} FCFA."
            )
    if candidat and _est_archivee(vague):
        _ajouter_resultats([candidat])
        # resultat_saisi : même un « Admis » suspendu (impayé après une annulation
        # de paiement ou une hausse du prix) ne peut pas être changé sans rouvrir.
        if candidat.resultat_saisi and candidat.resultat_saisi.decision != decision:
            erreurs.append(
                "Cette vague est archivée : la décision finale déjà enregistrée ne peut pas "
                "être changée. Si c’est une erreur, rouvrez d’abord le suivi de la vague."
            )
    if attestation:
        erreur = _erreur_pdf(attestation, TAILLE_MAX_ATTESTATION, "L’attestation")
        if erreur:
            erreurs.append(erreur)
        if decision != "admis":
            erreurs.append("Une attestation ne peut être déposée que pour un étudiant admis.")
    return erreurs


def _enregistrer_resultat(request, vague, candidat_id=None):
    """Enregistre le résultat final d'un apprenant (+ attestation PDF facultative).

    Utilisé par Résultats, la page de la vague et le dossier (candidat_id
    impose alors l'inscription). Même verrou que les paiements : la situation
    financière ne peut pas changer entre le contrôle et l'enregistrement.
    """
    decision = request.POST.get("decision", "")
    attestation = request.FILES.get("attestation")

    with transaction.atomic():
        vague = _verrouiller_vague(vague.pk)
        if vague is None:
            messages.error(request, "Cette vague n’existe plus. Choisissez-en une autre dans « Vagues & années ».")
            return
        candidat = _inscription_de_la_vague(vague, candidat_id or request.POST.get("candidat"))
        erreurs = _erreurs_resultat(candidat, decision, attestation, vague)
        if erreurs:
            _afficher_erreurs(request, erreurs)
            return

        # Un seul résultat par inscription : on modifie celui qui existe déjà.
        resultat = candidat.resultat.order_by("-pk").first()
        if resultat is None:
            resultat = Resultat(candidats=candidat, configVague=vague)
        resultat.decision = decision
        ancienne_attestation = resultat.attestation
        if attestation:
            _supprimer_fichier_apres_enregistrement(ancienne_attestation)
            resultat.attestation = attestation
        elif decision != "admis":
            _supprimer_fichier_apres_enregistrement(ancienne_attestation)
            resultat.attestation = None  # plus d'attestation si l'étudiant n'est plus admis
        resultat.save()

        Notification.objects.create(
            etudiant=candidat.etudiant,
            message=f"Votre résultat pour « {candidat.formation.nom} » est disponible : {resultat.get_decision_display()}.",
            lien="/etudiant/formations/",
        )
    messages.success(request, f"Résultat enregistré pour {candidat.etudiant} : {resultat.get_decision_display()}.")


@admin_requis
def admin_resultats(request):
    """Résultats finaux et attestations des apprenants d'une vague.

    GET : progression, décision et attestation de chaque inscription.
          Filtres : ?statut=attente|admis|non_admis|abandon, ?q=<recherche>.
    POST : saisie ou modification d'un résultat.
    """
    vague = _vague_selectionnee(request)
    est_archivee = bool(vague) and _est_archivee(vague)
    if request.method == "POST" and vague:
        _enregistrer_resultat(request, vague)
        return _redirection_vague("admin_resultats", vague)
    if request.method == "POST":
        messages.error(request, "Aucune vague n’est sélectionnée. Le résultat n’a pas été enregistré.")
        return redirect("admin_resultats")

    inscriptions = []
    if vague:
        inscriptions = _ajouter_resultats(_calculer_progressions(
            Candidats.objects.filter(configVague=vague, statut="accepte")
            .select_related("etudiant", "formation")
            .order_by("formation__nom", "etudiant__nom", "etudiant__prenom")
        ))
    for inscription in inscriptions:
        if inscription.dernier_resultat:
            inscription.statut_resultat = inscription.dernier_resultat.decision
        else:
            inscription.statut_resultat = "attente"
        inscription.resultat_modifiable = _resultat_modifiable(inscription, est_archivee)

    def nombre(statut):
        return len([i for i in inscriptions if i.statut_resultat == statut])

    stats = {
        "total": len(inscriptions),
        "admis": nombre("admis"),
        "non_admis": nombre("non_admis"),
        "abandon": nombre("abandon"),
        "attente": nombre("attente"),
        "attestations_manquantes": len([
            i for i in inscriptions if i.statut_resultat == "admis" and not i.dernier_resultat.attestation
        ]),
    }

    filtre_statut = request.GET.get("statut", "")
    q = request.GET.get("q", "").strip()
    liste = inscriptions
    if filtre_statut in ("attente", "admis", "non_admis", "abandon"):
        liste = [i for i in liste if i.statut_resultat == filtre_statut]
    liste = _recherche_dans(liste, q)
    page_obj = Paginator(liste, 20).get_page(request.GET.get("page"))

    return render(request, "administration/resultats.html", {
        # Graphique (lecture seule) : répartition des résultats de la vague.
        "graph_resultats": [
            {"libelle": "Admis", "valeur": stats["admis"], "ton": "success"},
            {"libelle": "Non admis", "valeur": stats["non_admis"], "ton": "danger"},
            {"libelle": "Abandon", "valeur": stats["abandon"], "ton": "neutral"},
            {"libelle": "À saisir", "valeur": stats["attente"], "ton": "warning"},
        ],
        "vague": vague,
        "est_archivee": est_archivee,
        "inscriptions": page_obj,
        "page_obj": page_obj,
        "inscriptions_modifiables": [i for i in inscriptions if i.resultat_modifiable],
        "stats": stats,
        "decisions": Resultat.DECISION_CHOICES,
        "filtre_statut": filtre_statut,
        "filtre_q": q,
    })


# =============================================================================
# 12. Administration : formations, modules, chapitres et formateurs
# =============================================================================

def _lire_nb_modules_prevus(valeur, nb_modules_crees=0):
    """Valide le nombre de modules prévus. Retourne (nombre, message d'erreur ou None)."""
    nombre = _lire_entier(valeur)
    if nombre is None:
        return None, "Indiquez le nombre de modules prévus (nombre entier)."
    if not 1 <= nombre <= 100:
        return None, "Le nombre de modules prévus doit être compris entre 1 et 100."
    if nombre < nb_modules_crees:
        return None, (
            f"Cette formation contient déjà {nb_modules_crees} modules : "
            "le nombre de modules prévus ne peut pas être inférieur."
        )
    return nombre, None


def _message_module_ajoute(formation):
    """Message après l'ajout d'un module (admin et formateur).

    Au-delà du nombre prévu, la progression des étudiants peut baisser : on
    prévient pour que l'administration corrige ce nombre.
    """
    message = "Le module a été ajouté à cette formation."
    prevus = formation.nb_modules_prevus
    nb_crees = formation.modules.count()
    if prevus and nb_crees > prevus:
        message += (
            f" Attention : la formation compte maintenant {nb_crees} modules pour {prevus} prévu(s). "
            "La progression des étudiants peut baisser : le nombre de modules prévus doit être "
            "mis à jour par l’administration."
        )
    return message


def _infos_contenu_formation(formation):
    """Données communes des pages « contenu d'une formation » (admin et formateur)."""
    modules = formation.modules.prefetch_related("chapitres").all()
    nb_modules = modules.count()
    nb_modules_actifs = modules.filter(est_active=True).count()
    dernier_module = modules.last()
    return {
        "modules": modules,
        "nb_modules": nb_modules,
        "nb_modules_actifs": nb_modules_actifs,
        "prochain_ordre_module": dernier_module.ordre + 1 if dernier_module else 1,
        "pourcentage_modules_actifs": round(nb_modules_actifs * 100 / nb_modules) if nb_modules else 0,
        "nb_chapitres": Chapitres.objects.filter(modules__formation=formation).count(),
    }


def _enregistrer_module(request, module):
    """Enregistre un module (nouveau ou modifié). Retourne True si c'est fait."""
    if not module.titre:
        messages.error(request, "Le titre du module est obligatoire.")
        return False
    try:
        # atomic : si l'ordre est déjà pris (doublon refusé par la base), rien n'est gardé.
        with transaction.atomic():
            module.save()
    except IntegrityError:
        messages.error(request, "Un autre module a déjà cet ordre. Choisissez un autre numéro.")
        return False
    return True


def _ajouter_chapitre(request, formation):
    """Action « ajouter_chapitre » : nouveau chapitre (en brouillon) dans un module."""
    module = get_object_or_404(Modules, pk=_lire_entier(request.POST.get("module")), formation=formation)
    nom = request.POST.get("nom", "").strip()
    duree = _lire_entier(request.POST.get("duree"))
    pdf = request.FILES.get("support_pdf")
    lien_video, erreur_video = _lire_lien_video(request.POST.get("support_video_url"))

    erreurs = []
    if not nom:
        erreurs.append("Le nom du chapitre est obligatoire.")
    if not duree:
        erreurs.append("La durée du chapitre doit être un nombre supérieur à zéro.")
    if erreur_video:
        erreurs.append(erreur_video)
    if pdf:
        erreur = _erreur_pdf(pdf, TAILLE_MAX_SUPPORT_PDF, "Le support PDF")
        if erreur:
            erreurs.append(erreur)
    if erreurs:
        _afficher_erreurs(request, erreurs)
        return

    # Ordre : à la suite du plus grand (et pas « nombre + 1 », qui donne un
    # doublon quand un chapitre du milieu a été supprimé).
    dernier = module.chapitres.order_by("-ordre").first()
    Chapitres.objects.create(
        modules=module,
        nom=nom,
        ordre=(dernier.ordre if dernier else 0) + 1,
        duree=duree,
        support_video_url=lien_video,
        support_pdf=pdf,
    )
    messages.success(
        request,
        f"Le chapitre a été ajouté au module « {module.titre} ». "
        "Il est masqué pour l’instant : rendez-le actif lorsqu’il sera prêt.",
    )


def _gerer_contenu_formation(request, formation):
    """Actions POST sur les modules et chapitres d'une formation (admin et formateur).

    Chaque module ou chapitre est cherché DANS cette formation : impossible de
    modifier le contenu d'une autre formation en changeant un identifiant.
    """
    action = request.POST.get("action")

    if action == "ajouter_module":
        module = Modules(
            formation=formation,
            titre=request.POST.get("titre", "").strip(),
            description=request.POST.get("description", "").strip(),
            # Ordre par défaut : à la suite du plus grand (voir _ajouter_chapitre).
            ordre=_lire_entier(request.POST.get("ordre")) or (
                (formation.modules.order_by("-ordre").values_list("ordre", flat=True).first() or 0) + 1
            ),
        )
        if _enregistrer_module(request, module):
            messages.success(request, _message_module_ajoute(formation))

    elif action == "modifier_module":
        module = get_object_or_404(Modules, pk=_lire_entier(request.POST.get("module_id")), formation=formation)
        ordre = _lire_entier(request.POST.get("ordre"))
        if ordre is None:
            messages.error(request, "L’ordre du module doit être un nombre entier.")
            return
        module.titre = request.POST.get("titre", "").strip()
        module.description = request.POST.get("description", "").strip()
        module.ordre = ordre
        module.est_active = request.POST.get("est_active") == "1"
        if _enregistrer_module(request, module):
            messages.success(request, "Le module a été mis à jour.")

    elif action == "supprimer_module":
        module = get_object_or_404(Modules, pk=_lire_entier(request.POST.get("module_id")), formation=formation)
        titre = module.titre
        module.delete()  # ses chapitres sont supprimés avec lui
        messages.success(request, f"Le module « {titre} » et ses chapitres ont été supprimés.")

    elif action == "ajouter_chapitre":
        _ajouter_chapitre(request, formation)

    elif action == "supprimer_chapitre":
        chapitre = get_object_or_404(
            Chapitres, pk=_lire_entier(request.POST.get("chapitre_id")), modules__formation=formation
        )
        nom = chapitre.nom
        chapitre.delete()
        messages.success(request, f"Le chapitre « {nom} » a été supprimé.")


def _modifier_chapitre(request, chapitre):
    """Modifie un chapitre (admin et formateur) : textes, vidéo, PDF, publication."""
    nom = request.POST.get("nom", "").strip()
    duree = _lire_entier(request.POST.get("duree"))
    pdf = request.FILES.get("support_pdf")
    retirer_pdf = request.POST.get("retirer_support_pdf") == "1"
    lien_video, erreur_video = _lire_lien_video(request.POST.get("support_video_url"))

    erreurs = []
    if not nom:
        erreurs.append("Le nom du chapitre est obligatoire.")
    if not duree:
        erreurs.append("La durée du chapitre doit être un nombre supérieur à zéro.")
    if erreur_video:
        erreurs.append(erreur_video)
    if pdf:
        erreur = _erreur_pdf(pdf, TAILLE_MAX_SUPPORT_PDF, "Le support PDF")
        if erreur:
            erreurs.append(erreur)
    if erreurs:
        _afficher_erreurs(request, erreurs)
        return

    ancien_pdf = chapitre.support_pdf
    chapitre.nom = nom
    chapitre.duree = duree
    chapitre.description = request.POST.get("description", "").strip()
    chapitre.support_video_url = lien_video
    chapitre.est_active = request.POST.get("est_active") == "1"
    if pdf:
        chapitre.support_pdf = pdf          # le nouveau fichier remplace l'ancien
    elif retirer_pdf:
        chapitre.support_pdf = None
    with transaction.atomic():
        chapitre.save()
        if pdf or retirer_pdf:
            _supprimer_fichier_apres_enregistrement(ancien_pdf)

    if retirer_pdf and not pdf:
        messages.success(request, "Le chapitre a été mis à jour et son PDF a été retiré.")
    else:
        messages.success(request, "Le chapitre a été mis à jour.")


@admin_requis
def admin_organisation(request):
    """Vue d'ensemble : totaux et formations."""
    formations = Formation.objects.prefetch_related("modules", "formateurs").order_by("nom")
    for formation in formations:
        formation.nombre_chapitres = Chapitres.objects.filter(modules__formation=formation).count()
    return render(request, "administration/organisation.html", {
        "formations": formations,
        "nombre_formations": Formation.objects.count(),
        "nombre_formations_actives": Formation.objects.filter(statut="active").count(),
        "nombre_formations_brouillon": Formation.objects.filter(statut="brouillon").count(),
        "nombre_formateurs": Formateurs.objects.count(),
        # distinct : un formateur de plusieurs formations compte une seule fois.
        "nombre_formateurs_affectes": Formateurs.objects.filter(formations__isnull=False).distinct().count(),
        "nombre_modules": Modules.objects.count(),
        "nombre_chapitres": Chapitres.objects.count(),
    })


def _lire_formulaire_formation(request, nb_modules_crees=0):
    """Lit et vérifie le formulaire d'une formation (création ou modification).

    Retourne (valeurs, erreurs). valeurs contient les champs convertis.
    """
    valeurs = {
        "nom": request.POST.get("nom", "").strip(),
        "description": request.POST.get("description", "").strip(),
        "statut": request.POST.get("statut", "active").strip(),
        "duree": _lire_entier(request.POST.get("duree")),
        "prix": _lire_prix(request.POST.get("prix")),
        "photo": request.FILES.get("photo"),
    }
    erreurs = []
    if len(valeurs["nom"]) < 2:
        erreurs.append("Le nom de la formation doit comporter au moins 2 caractères.")
    if not valeurs["duree"]:
        erreurs.append("La durée doit être un nombre entier d’au moins 1 mois.")
    if valeurs["prix"] is None:
        erreurs.append("Le prix doit être un montant valide (ex. 150000).")
    if valeurs["statut"] not in dict(Formation.STATUT_CHOICES):
        erreurs.append("Choisissez un statut valide pour la formation.")
    valeurs["nb_modules_prevus"], erreur = _lire_nb_modules_prevus(request.POST.get("nb_modules_prevus"), nb_modules_crees)
    if erreur:
        erreurs.append(erreur)
    if valeurs["photo"]:
        erreur = _erreur_image(valeurs["photo"], "L’image de couverture")
        if erreur:
            erreurs.append(erreur)
    return valeurs, erreurs


@admin_requis
def admin_formations(request):
    """Liste des formations et création d'une formation (POST)."""
    if request.method == "POST":
        valeurs, erreurs = _lire_formulaire_formation(request)
        if erreurs:
            _afficher_erreurs(request, erreurs)
            request.session["formation_creation_data"] = {
                champ: request.POST.get(champ, "")
                for champ in ("nom", "duree", "prix", "nb_modules_prevus", "description", "statut")
            }
            request.session["ouvrir_formulaire_formation"] = True
            return redirect("admin_formations")
        else:
            formation = Formation.objects.create(
                nom=valeurs["nom"],
                duree=valeurs["duree"],
                prix=valeurs["prix"],
                nb_modules_prevus=valeurs["nb_modules_prevus"],
                description=valeurs["description"],
                photo=valeurs["photo"],
                statut=valeurs["statut"],
            )
            messages.success(request, f"La formation « {formation.nom} » a été créée.")
            return redirect("admin_formations")

    return render(request, "administration/formations.html", {
        "formations": Formation.objects.order_by("nom"),
        "creation_data": request.session.pop("formation_creation_data", {}),
        "ouvrir_formulaire_creation": request.session.pop("ouvrir_formulaire_formation", False),
    })


def _modifier_formation(request, formation):
    """Action « modifier_formation ». En cas d'erreur, la saisie est gardée en session."""
    cle_session = f"formation_edit_data_{formation.pk}"
    # Champs saisis, remis dans la fenêtre de modification en cas d'erreur.
    request.session[cle_session] = {
        champ: request.POST.get(champ, "").strip()
        for champ in ("nom", "duree", "prix", "nb_modules_prevus", "statut", "description", "lien_whatsapp")
    }
    valeurs, erreurs = _lire_formulaire_formation(request, formation.modules.count())
    if erreurs:
        _afficher_erreurs(request, erreurs)
        return

    ancien_prix = formation.prix
    formation.nom = valeurs["nom"]
    formation.duree = valeurs["duree"]
    formation.prix = valeurs["prix"]
    formation.nb_modules_prevus = valeurs["nb_modules_prevus"]
    formation.statut = valeurs["statut"]
    formation.description = valeurs["description"]
    formation.lien_whatsapp = request.POST.get("lien_whatsapp", "").strip()
    if valeurs["photo"]:
        formation.photo = valeurs["photo"]

    try:
        formation.full_clean()  # vérifie notamment que le lien WhatsApp est une adresse valide
    except ValidationError as erreur:
        _afficher_erreurs(request, [texte for liste in erreur.message_dict.values() for texte in liste])
        return

    with transaction.atomic():
        # Le nouveau tarif ne concerne pas les étudiants déjà inscrits : on
        # fige l'ancien prix pour ceux dont le prix n'était pas encore enregistré.
        if formation.prix != ancien_prix:
            formation.candidats.filter(statut="accepte", prix_inscription__isnull=True).update(
                prix_inscription=ancien_prix
            )
        formation.save()
    request.session.pop(cle_session, None)
    messages.success(request, f"La formation « {formation.nom} » a été modifiée.")


@admin_requis
def admin_formation_detail(request, pk):
    """Page d'une formation : modification, modules et chapitres."""
    formation = get_object_or_404(Formation, pk=pk)

    if request.method == "POST":
        if request.POST.get("action") == "modifier_formation":
            _modifier_formation(request, formation)
        else:
            _gerer_contenu_formation(request, formation)
        return redirect("admin_formation_detail", pk=formation.pk)

    return render(request, "administration/formation_detail.html", {
        "formation": formation,
        "formateurs": formation.formateurs.all(),
        "vague_courante": _vague_courante(),
        "formation_edit_data": request.session.pop(f"formation_edit_data_{pk}", None),
        **_infos_contenu_formation(formation),
    })


@admin_requis
def admin_chapitre_detail(request, formation_id, chapitre_id):
    """Modification d'un chapitre par l'admin."""
    formation = get_object_or_404(Formation, pk=formation_id)
    chapitre = get_object_or_404(Chapitres, pk=chapitre_id, modules__formation=formation)

    if request.method == "POST":
        _modifier_chapitre(request, chapitre)
        return redirect("admin_chapitre_detail", formation_id=formation.pk, chapitre_id=chapitre.pk)

    return render(request, "administration/chapitre_detail.html", {
        "formation": formation,
        "formation_id": formation.pk,
        "module": chapitre.modules,
        "chapitre": chapitre,
        "chapitres": chapitre.modules.chapitres.all(),
    })


# --- Formateurs ---------------------------------------------------------------

def _email_deja_pris(email, formateur=None):
    """L'adresse est-elle déjà utilisée par un autre formateur ou un autre compte ?"""
    autres_formateurs = Formateurs.objects.filter(email__iexact=email)
    autres_comptes = get_user_model().objects.filter(username__iexact=email)
    if formateur is not None:
        autres_formateurs = autres_formateurs.exclude(pk=formateur.pk)
        autres_comptes = autres_comptes.exclude(pk=formateur.user_id)
    return autres_formateurs.exists() or autres_comptes.exists()


def _message_acces_formateur(request, prenom, nom, email, mot_de_passe):
    """Texte envoyé au formateur sur WhatsApp avec ses accès."""
    lien = request.build_absolute_uri(reverse("connexion-formateur"))
    return (
        f"Bonjour {prenom} {nom}, voici vos accès à l’espace formateur SAREF Academy. "
        f"Lien : {lien} Identifiant : {email}. Mot de passe : {mot_de_passe}."
    )


def _creer_formateur(request):
    """Action « create_formateur » : crée le compte de connexion et le profil formateur."""
    donnees = {
        "prenom": request.POST.get("prenom", "").strip(),
        "nom": request.POST.get("nom", "").strip(),
        "email": request.POST.get("email", "").strip().lower(),
        "telephone": request.POST.get("telephone", "").strip(),
        "telephone_region": request.POST.get("telephone_region", "BJ").strip(),
        "formation": request.POST.get("formations", "").strip(),
    }
    mot_de_passe = request.POST.get("password", "").strip()
    formation_id = _lire_entier(donnees["formation"])
    formation = Formation.objects.filter(pk=formation_id).first() if formation_id else None
    telephone, erreur_telephone = normaliser_telephone(
        donnees["telephone"], donnees["telephone_region"]
    )

    erreurs = []
    if not all([donnees["prenom"], donnees["nom"], donnees["email"], donnees["telephone"], mot_de_passe]):
        erreurs.append("Remplissez tous les champs : prénom, nom, e-mail, téléphone et mot de passe.")
    if not nom_personne_valide(donnees["prenom"]) or not nom_personne_valide(donnees["nom"]):
        erreurs.append("Le prénom et le nom doivent contenir au moins 2 caractères (lettres, espaces, apostrophes ou tirets).")
    try:
        validate_email(donnees["email"])
    except ValidationError:
        erreurs.append("Saisissez une adresse email valide.")
    if erreur_telephone:
        erreurs.append(erreur_telephone)
    if not mot_de_passe_valide(mot_de_passe):
        erreurs.append("Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre.")
    if formation is None:
        erreurs.append("Choisissez une formation existante.")
    if donnees["email"] and _email_deja_pris(donnees["email"]):
        erreurs.append("Cette adresse email est déjà utilisée.")
    if erreurs:
        _afficher_erreurs(request, erreurs)
        request.session["formateur_creation_data"] = donnees
        return

    try:
        with transaction.atomic():
            user = get_user_model().objects.create_user(
                username=donnees["email"], email=donnees["email"], password=mot_de_passe,
            )
            formateur = Formateurs.objects.create(
                prenom=donnees["prenom"], nom=donnees["nom"], email=donnees["email"],
                telephone=telephone, actif=True, doit_changer_mot_de_passe=True, user=user,
            )
            formateur.formations.add(formation)
    except IntegrityError:
        request.session["formateur_creation_data"] = donnees
        messages.error(request, "La création a échoué : cet email est déjà associé à un compte.")
        return

    # Accès affichés UNE seule fois à l'admin, pour qu'il les transmette au formateur.
    message = _message_acces_formateur(request, formateur.prenom, formateur.nom, formateur.email, mot_de_passe)
    request.session["formateur_created_access"] = {
        "name": str(formateur),
        "email": formateur.email,
        "password": mot_de_passe,
        "whatsapp_url": _lien_whatsapp(formateur.telephone, message),
    }
    messages.success(request, "Le formateur et son compte ont été créés.")


@admin_requis
def admin_formateurs(request):
    """Liste des formateurs et création d'un formateur (POST)."""
    if request.method == "POST":
        if request.POST.get("action") == "create_formateur":
            _creer_formateur(request)
        return redirect("admin_formateurs")

    formateurs = Formateurs.objects.prefetch_related("formations").order_by("prenom", "nom")
    return render(request, "administration/formateurs.html", {
        "formateurs": formateurs,
        "formateurs_actifs": formateurs.filter(actif=True).count(),
        "formateurs_inactifs": formateurs.filter(actif=False).count(),
        "formations": Formation.objects.order_by("nom"),
        "creation_data": request.session.pop("formateur_creation_data", None),
        "created_access": request.session.pop("formateur_created_access", None),
    })


def _supprimer_formateur(request, formateur):
    """Supprime le profil formateur et son compte de connexion (sauf si c'est un admin)."""
    nom = str(formateur)
    pk = formateur.pk
    user = formateur.user
    with transaction.atomic():
        formateur.delete()
        est_admin = user and (user.is_staff or user.is_superuser or Admin.objects.filter(user=user).exists())
        if user and not est_admin:
            user.delete()
    request.session.pop(f"formateur_profile_data_{pk}", None)
    request.session.pop(f"formateur_profile_access_{pk}", None)
    messages.success(request, f"Le profil de {nom} a été supprimé.")


def _modifier_formateur(request, formateur):
    """Met à jour le profil d'un formateur, ses formations et (si saisi) son mot de passe provisoire."""
    pk = formateur.pk
    donnees = {
        "prenom": request.POST.get("prenom", "").strip(),
        "nom": request.POST.get("nom", "").strip(),
        "email": request.POST.get("email", "").strip().lower(),
        "telephone": request.POST.get("telephone", "").strip(),
        "telephone_region": request.POST.get("telephone_region", "BJ").strip(),
        "formations": request.POST.getlist("formations"),
        "actif": request.POST.get("actif") == "1",
    }
    telephone, erreur_telephone = normaliser_telephone(
        donnees["telephone"], donnees["telephone_region"]
    )
    mot_de_passe = request.POST.get("password_provisoire", "").strip()
    # Saisie gardée pour réafficher le formulaire en cas d'erreur.
    request.session[f"formateur_profile_data_{pk}"] = donnees
    request.session.pop(f"formateur_profile_access_{pk}", None)

    ids_formations = {_lire_entier(i) for i in donnees["formations"]}
    formations = list(Formation.objects.filter(pk__in=[i for i in ids_formations if i]))

    if not all([donnees["prenom"], donnees["nom"], donnees["email"], donnees["telephone"]]):
        messages.error(request, "Le prénom, le nom, l’adresse email et le téléphone sont obligatoires.")
        return
    if not nom_personne_valide(donnees["prenom"]) or not nom_personne_valide(donnees["nom"]):
        messages.error(request, "Le prénom et le nom doivent contenir au moins 2 caractères (lettres, espaces, apostrophes ou tirets).")
        return
    if erreur_telephone:
        messages.error(request, erreur_telephone)
        return
    try:
        validate_email(donnees["email"])
    except ValidationError:
        messages.error(request, "Saisissez une adresse email valide.")
        return
    if _email_deja_pris(donnees["email"], formateur):
        messages.error(request, "Cette adresse email est déjà utilisée par un autre compte.")
        return
    if len(formations) != len(ids_formations):
        messages.error(request, "Une des formations sélectionnées n’existe plus.")
        return
    if mot_de_passe and not mot_de_passe_valide(mot_de_passe):
        messages.error(request, "Le mot de passe doit contenir au moins 8 caractères, une lettre et un chiffre.")
        return

    try:
        with transaction.atomic():
            formateur.prenom = donnees["prenom"]
            formateur.nom = donnees["nom"]
            formateur.email = donnees["email"]
            formateur.telephone = telephone
            formateur.actif = donnees["actif"]
            if mot_de_passe:
                formateur.doit_changer_mot_de_passe = True

            # Compte de connexion : l'identifiant suit l'adresse e-mail.
            user = formateur.user
            if user is None and mot_de_passe:
                user = get_user_model().objects.create_user(
                    username=donnees["email"], email=donnees["email"], password=mot_de_passe,
                )
                formateur.user = user
            elif user is not None:
                user.username = donnees["email"]
                user.email = donnees["email"]
                if mot_de_passe:
                    user.set_password(mot_de_passe)
                user.save()

            formateur.save()
            formateur.formations.set(formations)
    except IntegrityError:
        messages.error(request, "Impossible d’enregistrer le profil : cette adresse email est déjà utilisée.")
        return

    request.session.pop(f"formateur_profile_data_{pk}", None)
    messages.success(request, "Le profil du formateur a été mis à jour.")
    if mot_de_passe:
        message = _message_acces_formateur(request, donnees["prenom"], donnees["nom"], donnees["email"], mot_de_passe)
        international = donnees["telephone"].startswith(("+", "00"))
        request.session[f"formateur_profile_access_{pk}"] = {
            "password": mot_de_passe,
            "whatsapp_url": _lien_whatsapp(donnees["telephone"], message) if international else "",
        }
        messages.info(request, "Le nouveau mot de passe ne s’affiche qu’une seule fois : copiez-le ou partagez-le maintenant.")


@admin_requis
def admin_formateur_detail(request, pk):
    """Fiche d'un formateur : modification (POST) ou suppression (action « delete_formateur »)."""
    formateur = get_object_or_404(Formateurs.objects.prefetch_related("formations"), pk=pk)

    if request.method == "POST":
        if request.POST.get("action") == "delete_formateur":
            _supprimer_formateur(request, formateur)
            return redirect("admin_formateurs")
        _modifier_formateur(request, formateur)
        return redirect("admin_formateur_detail", pk=pk)

    nb_etudiants = Candidats.objects.filter(
        formation__in=formateur.formations.all(), statut="accepte", etudiant__supprime_le__isnull=True,
    ).values("etudiant_id").distinct().count()
    return render(request, "administration/formateur_detail.html", {
        "formateur": formateur,
        "formations": Formation.objects.order_by("nom"),
        "nb_etudiants": nb_etudiants,
        "form_data": request.session.pop(f"formateur_profile_data_{pk}", None),
        "access_to_share": request.session.pop(f"formateur_profile_access_{pk}", None),
    })


# =============================================================================
# 13. Administration : page d'une vague et dossier d'un apprenant
# =============================================================================

@admin_requis
def admin_vagues(request):
    """Liste des vagues, en deux onglets (?onglet=archives pour les archivées)."""
    onglet = "archives" if request.GET.get("onglet") == "archives" else "actuelles"
    vagues_archivees = _ids_vagues_archivees()

    actuelles = []
    archivees = []
    for vague in ConfigVague.objects.order_by("-est_courante", "-date_debut"):
        vague.nb_candidatures = vague.candidats.count()
        vague.nb_etudiants = vague.candidats.filter(statut="accepte").count()
        vague.nb_archives = 1 if vague.pk in vagues_archivees else 0
        if vague.nb_archives:
            archivees.append(vague)
        else:
            actuelles.append(vague)

    return render(request, "administration/vagues.html", {
        "vagues": archivees if onglet == "archives" else actuelles,
        "onglet": onglet,
        "nb_actuelles": len(actuelles),
        "nb_archivees": len(archivees),
    })


def _bilan_archivage(vague):
    """Ce qui reste à traiter avant d'archiver une vague.

    - nb_attente       : candidatures en attente (bloquent l'archivage) ;
    - nb_sans_resultat : étudiants ayant tout payé mais sans résultat (bloquent) ;
    - nb_impayes_sans_resultat / impayes : impayés (l'admin doit confirmer).
    Les comptes supprimés ne bloquent rien, mais leurs impayés sont comptés.
    """
    inscriptions = _ajouter_resultats(
        Candidats.objects.filter(configVague=vague, statut="accepte").select_related("formation", "etudiant")
    )
    sans_resultat = [i for i in inscriptions if i.dernier_resultat is None and i.etudiant.supprime_le is None]
    return {
        "nb_attente": Candidats.objects.filter(
            configVague=vague, statut="en_attente", etudiant__supprime_le__isnull=True,
        ).count(),
        "nb_sans_resultat": len([i for i in sans_resultat if i.reste_a_payer == 0]),
        "nb_impayes_sans_resultat": len([i for i in sans_resultat if i.reste_a_payer > 0]),
        "impayes": sum((i.reste_a_payer for i in inscriptions), Decimal("0")),
    }


def _contexte_modales(inscriptions, est_archivee):
    """Données des fenêtres « paiement » et « résultat » (page de la vague et dossier).

    Les inscriptions doivent déjà avoir leurs finances, leur résultat et leur progression.
    """
    for inscription in inscriptions:
        inscription.resultat_modifiable = _resultat_modifiable(inscription, est_archivee)
    return {
        "est_archivee": est_archivee,
        "a_encaisser": [i for i in inscriptions if not i.finances["solde"]],
        "inscriptions_modifiables": [i for i in inscriptions if i.resultat_modifiable],
        "modes": Paiement.MODE_CHOICES,
        "decisions": Resultat.DECISION_CHOICES,
        "jeton": uuid.uuid4(),  # identifiant unique de ce formulaire (anti-doublon)
        "aujourdhui": timezone.localdate(),
    }


# --- Actions sur une vague (page « Vagues & années » > une vague) --------------

def _vague_decider(request, vague):
    """Action « decider » : accepter ou refuser une candidature en attente de la vague."""
    candidature = None
    candidature_id = _lire_entier(request.POST.get("candidature"))
    if candidature_id:
        # Le filtre sur la vague évite d'agir sur la candidature d'une autre vague.
        candidature = Candidats.objects.select_related("etudiant", "formation", "configVague").filter(
            pk=candidature_id, configVague=vague, statut="en_attente",
        ).first()
    if candidature is None:
        messages.warning(request, "Cette candidature n’est plus en attente dans cette vague.")
    elif request.POST.get("statut") not in ("accepte", "refuse"):
        messages.error(request, "Choisissez d’accepter ou de refuser la candidature.")
    else:
        _enregistrer_decision(request, candidature)


def _vague_modifier_dates(request, vague):
    """Action « modifier_dates » : dates modifiables tant que la vague n'est pas archivée."""
    with transaction.atomic():
        vague = _verrouiller_vague(vague.pk)
        date_debut, date_fin, erreurs = _lire_dates_vague(
            request.POST.get("date_debut", "").strip(),
            request.POST.get("date_fin", "").strip(),
            vague.annee_academique,
        )
        if _est_archivee(vague):
            erreurs = ["Une vague archivée ne peut pas être modifiée."]
        if not erreurs:
            vague.date_debut = date_debut
            vague.date_fin = date_fin
            vague.save(update_fields=["date_debut", "date_fin"])
    if erreurs:
        _afficher_erreurs(request, erreurs)
    else:
        messages.success(request, "Les dates de la vague ont été modifiées.")


def _vague_rouvrir(request, vague):
    """Action « rouvrir » : rouvre le suivi d'une vague archivée (pas les candidatures)."""
    with transaction.atomic():
        vague = _verrouiller_vague(vague.pk)
        if not _est_archivee(vague):
            messages.info(request, "Cette vague n’est pas archivée.")
            return
        Archive.objects.filter(configVague=vague).delete()
        vague.suivi_rouvert = True  # elle ne pourra plus redevenir la vague en cours
        vague.save(update_fields=["suivi_rouvert"])
    messages.success(
        request,
        f"La vague « {vague.nom} » est rouverte pour le suivi : les décisions finales peuvent être "
        "corrigées et les candidatures en attente traitées. Les nouvelles candidatures restent fermées.",
    )


def _vague_reactiver(request, vague):
    """Action « reactiver » : la vague redevient la vague en cours (l'autre passe en suivi)."""
    if request.POST.get("confirmer_reactivation") != "1":
        messages.error(request, "Confirmez la réactivation de cette vague pour continuer.")
        return
    try:
        with transaction.atomic():
            vague = _verrouiller_vague(vague.pk)
            if _est_archivee(vague):
                messages.error(request, "Une vague archivée ne peut pas être réactivée.")
                return
            if vague.suivi_rouvert:
                messages.error(request, "Cette vague a été rouverte pour le suivi uniquement : elle ne peut pas redevenir active.")
                return
            ConfigVague.objects.filter(est_courante=True).exclude(pk=vague.pk).update(est_courante=False)
            vague.est_courante = True
            vague.save(update_fields=["est_courante"])
    except IntegrityError:  # une autre vague activée au même moment
        messages.error(request, "Une autre vague vient d’être activée. Rechargez la page, puis réessayez.")
        return
    messages.success(request, f"La vague « {vague.nom} » est maintenant active.")


def _vague_desactiver(request, vague):
    """Action « desactiver » : la vague n'est plus en cours, son suivi continue."""
    with transaction.atomic():
        vague = _verrouiller_vague(vague.pk)
        if not vague.est_courante:
            messages.info(request, "Cette vague n’est pas active.")
            return
        vague.est_courante = False
        vague.save(update_fields=["est_courante"])
    messages.success(request, f"La vague « {vague.nom} » n’est plus active. Son suivi reste ouvert.")


def _vague_archiver(request, vague):
    """Action « archiver » : contrôles refaits sous verrou, puis archivage."""
    with transaction.atomic():
        vague = _verrouiller_vague(vague.pk)
        if _est_archivee(vague):
            messages.info(request, "Cette vague est déjà archivée.")
            return
        bilan = _bilan_archivage(vague)
        if bilan["nb_attente"] or bilan["nb_sans_resultat"]:
            messages.error(
                request,
                "Impossible d’archiver cette vague : "
                f"{bilan['nb_attente']} candidature(s) en attente et "
                f"{bilan['nb_sans_resultat']} étudiant(s) ayant tout payé, sans résultat final.",
            )
            return
        if bilan["impayes"] and request.POST.get("confirmer_impayes") != "1":
            messages.error(
                request,
                "Il reste des impayés dans cette vague. Cochez la case de confirmation pour l’archiver quand même.",
            )
            return
        vague.est_courante = False
        vague.save(update_fields=["est_courante"])
        Archive.objects.create(configVague=vague, date=timezone.now())
    messages.success(
        request,
        f"La vague « {vague.nom} » a été archivée. Les paiements restent possibles, "
        "ainsi que les résultats manquants et les attestations.",
    )


@admin_requis
def admin_vague_archive(request, pk):
    """Page d'une vague : tout le suivi se fait ici.

    Actions POST (champ « action ») :
      - payer, resultat, decider : paiement, résultat/attestation, candidature ;
      - modifier_dates, rouvrir, reactiver, desactiver, archiver : la vague elle-même.
    """
    vague = get_object_or_404(ConfigVague, pk=pk)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "payer":
            _enregistrer_paiement(request, vague)
        elif action == "resultat":
            _enregistrer_resultat(request, vague)
        elif action == "decider":
            _vague_decider(request, vague)
        elif action == "modifier_dates":
            _vague_modifier_dates(request, vague)
        elif action == "rouvrir":
            _vague_rouvrir(request, vague)
        elif action == "reactiver":
            _vague_reactiver(request, vague)
        elif action == "desactiver":
            _vague_desactiver(request, vague)
        elif action == "archiver":
            _vague_archiver(request, vague)
        return redirect("admin_vague_archive", pk=vague.pk)

    # Étudiants de la vague (candidatures acceptées), regroupés par formation.
    # formation_id dans le tri : deux formations de même nom restent séparées.
    apprenants = _ajouter_resultats(_calculer_progressions(
        Candidats.objects.filter(configVague=vague, statut="accepte")
        .select_related("etudiant", "formation")
        .order_by("formation__nom", "formation_id", "etudiant__nom", "etudiant__prenom")
    ))

    # Candidatures à traiter, avec le rappel des anciens comptes supprimés.
    candidatures_attente = list(
        _sans_attentes_supprimees(Candidats.objects.filter(configVague=vague, statut="en_attente"))
        .select_related("etudiant", "formation")
        .order_by("date_candidature")
    )
    for candidature in candidatures_attente:
        candidature.anciens_comptes = Etudiants.objects.filter(
            email__iexact=candidature.etudiant.email, supprime_le__isnull=False,
        ).order_by("-supprime_le")

    archive = Archive.objects.filter(configVague=vague).order_by("-date").first()
    return render(request, "administration/vague_archive.html", {
        "vague": vague,
        "etudiants": apprenants,
        "nb_etudiants": len(apprenants),
        "total_encaisse": sum((i.finances["total_paye"] for i in apprenants), Decimal("0")),
        "total_reste": sum((i.finances["reste"] for i in apprenants), Decimal("0")),
        "bilan": _bilan_archivage(vague),
        "nb_admis": len([i for i in apprenants if i.dernier_resultat and i.dernier_resultat.decision == "admis"]),
        "nb_attestations": len([i for i in apprenants if i.dernier_resultat and i.dernier_resultat.attestation]),
        "nb_formations": len({i.formation_id for i in apprenants}),
        "candidatures_attente": candidatures_attente,
        "archive": archive,
        "autre_vague_courante": ConfigVague.objects.filter(est_courante=True).exclude(pk=vague.pk).first(),
        **_contexte_modales(apprenants, archive is not None),
    })


# --- Dossier d'un apprenant ---------------------------------------------------

def _avertir_admission_suspendue(request, candidat_id):
    """Prévient l'admin si un impayé suspend maintenant l'admission de l'étudiant."""
    inscription = Candidats.objects.select_related("formation").get(pk=candidat_id)
    _ajouter_resultats([inscription])
    if inscription.admission_suspendue:
        messages.warning(
            request,
            "Il y a maintenant un impayé : le statut « Admis » et l’attestation "
            "sont suspendus jusqu’au paiement complet.",
        )


def _annuler_paiement(request, vague, candidat):
    """Annule un paiement saisi par erreur : il reste dans l'historique, avec son motif."""
    motif = request.POST.get("motif", "").strip()
    paiement_id = _lire_entier(request.POST.get("paiement"))
    if not 5 <= len(motif) <= 255:
        messages.error(request, "Indiquez le motif de l’annulation (entre 5 et 255 caractères).")
        return
    if paiement_id is None:
        messages.error(request, "Ce paiement n’existe pas.")
        return
    with transaction.atomic():
        _verrouiller_vague(vague.pk)
        # annule_le vide : un paiement ne peut pas être annulé deux fois.
        nb_annules = Paiement.objects.filter(pk=paiement_id, candidats=candidat, annule_le__isnull=True).update(
            annule_le=timezone.now(), annule_motif=motif, annule_par=request.user,
        )
    if nb_annules:
        messages.success(request, "Le paiement a été annulé. Il reste visible dans l’historique.")
        _avertir_admission_suspendue(request, candidat.pk)
    else:
        messages.info(request, "Ce paiement n’existe pas ou a déjà été annulé.")


def _modifier_prix_inscription(request, vague, candidat):
    """Corrige le prix d'une inscription, sans changer le tarif de la formation."""
    prix = _lire_prix(request.POST.get("prix"))
    if prix is None:
        messages.error(request, "Indiquez un prix valide en FCFA (par exemple 150000).")
        return
    with transaction.atomic():
        _verrouiller_vague(vague.pk)
        deja_paye = _total_paye(candidat)
        if prix < deja_paye:
            messages.error(request, f"Le prix ne peut pas être inférieur au montant déjà payé ({_fcfa(deja_paye)} FCFA).")
            return
        # Le filtre sur le statut évite de modifier une inscription retirée entre-temps.
        nb_modifies = Candidats.objects.filter(pk=candidat.pk, statut="accepte").update(prix_inscription=prix)
    if nb_modifies:
        messages.success(request, "Le prix de cette inscription a été corrigé.")
        _avertir_admission_suspendue(request, candidat.pk)
    else:
        messages.error(request, "Cette inscription n’est plus acceptée : le prix n’a pas été modifié.")


@admin_requis
def admin_vague_inscription(request, pk, candidat_pk):
    """Dossier complet d'un apprenant dans une vague.

    Identité, candidature, finances (prix, paiements, reste), progression,
    résultat et attestation. Seules les candidatures acceptées de la vague
    sont consultables ici.
    Actions POST : payer, annuler_paiement, modifier_prix, resultat.
    """
    vague = get_object_or_404(ConfigVague, pk=pk)
    candidat = get_object_or_404(
        Candidats.objects.select_related("etudiant", "formation"),
        pk=candidat_pk, configVague=vague, statut="accepte",
    )

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "payer":
            _enregistrer_paiement(request, vague, candidat.pk)
        elif action == "resultat":
            _enregistrer_resultat(request, vague, candidat.pk)
        elif action == "annuler_paiement":
            _annuler_paiement(request, vague, candidat)
        elif action == "modifier_prix":
            _modifier_prix_inscription(request, vague, candidat)
        return redirect("admin_vague_inscription", pk=vague.pk, candidat_pk=candidat.pk)

    _calculer_progressions([candidat])
    _ajouter_resultats([candidat])  # ajoute aussi candidat.finances
    _ajouter_suivi_chapitres([candidat])
    # ?payer=<id> (depuis la fiche étudiant) : ouvre directement la fenêtre de paiement.
    ouvrir_paiement = request.GET.get("payer") == str(candidat.pk) and not candidat.finances["solde"]

    return render(request, "administration/vague_inscription.html", {
        "vague": vague,
        "candidat": candidat,
        "etudiant": candidat.etudiant,
        "formation": candidat.formation,
        # Historique complet : les paiements annulés y restent, sans être comptés.
        "paiements": candidat.paiements.select_related("annule_par").order_by("date", "pk"),
        "finances": candidat.finances,
        "resultat": candidat.dernier_resultat,  # None si l'admission est suspendue
        "formateurs": candidat.formation.formateurs.filter(actif=True),
        # Autres formations suivies par le même étudiant dans cette vague.
        "autres_inscriptions": Candidats.objects.filter(etudiant=candidat.etudiant, configVague=vague, statut="accepte")
                               .exclude(pk=candidat.pk).select_related("formation"),
        "payer": candidat.pk if ouvrir_paiement else None,
        **_contexte_modales([candidat], _est_archivee(vague)),
    })


# =============================================================================
# 14. Administration : mon compte, pages d'erreur
# =============================================================================

def _erreurs_compte_admin(infos, compte_actuel=None):
    """Vérifie le nom d'utilisateur et l'e-mail d'un compte admin (sans doublon)."""
    autres = get_user_model().objects.all()
    if compte_actuel is not None:
        autres = autres.exclude(pk=compte_actuel.pk)
    erreurs = []
    if not infos["username"]:
        erreurs.append("Le nom d’utilisateur est obligatoire.")
    elif autres.filter(username__iexact=infos["username"]).exists():
        erreurs.append("Ce nom d’utilisateur est déjà utilisé.")
    if infos["email"]:
        try:
            validate_email(infos["email"])
            if autres.filter(email__iexact=infos["email"]).exists():
                erreurs.append("Cette adresse e-mail est déjà utilisée par un autre compte.")
        except ValidationError:
            erreurs.append("L’adresse e-mail n’est pas valide.")
    return erreurs


@admin_requis
def admin_mon_compte(request):
    """Compte de l'administrateur. Actions POST : infos, mot_de_passe, ajouter_admin."""
    user = request.user
    champs = ("username", "first_name", "last_name", "email")
    infos = {champ: getattr(user, champ) for champ in champs}

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "infos":
            infos = {champ: request.POST.get(champ, "").strip() for champ in champs}
            infos["email"] = infos["email"].lower()
            erreurs = _erreurs_compte_admin(infos, user)
            if erreurs:
                _afficher_erreurs(request, erreurs)
                request.session["admin_mon_compte_infos_data"] = infos
            else:
                for champ, valeur in infos.items():
                    setattr(user, champ, valeur)
                user.save(update_fields=list(champs))
                messages.success(request, "Vos informations ont été mises à jour.")
                return redirect("admin_mon_compte")

        elif action == "mot_de_passe":
            # Formulaire de Django : vérifie l'ancien mot de passe et la robustesse du nouveau.
            formulaire = PasswordChangeForm(user, request.POST)
            if formulaire.is_valid():
                formulaire.save()
                update_session_auth_hash(request, formulaire.user)  # reste connecté
                messages.success(request, "Votre mot de passe a été modifié.")
                return redirect("admin_mon_compte")
            for liste in formulaire.errors.values():
                _afficher_erreurs(request, liste)

        elif action == "ajouter_admin":
            nouvel_admin = {champ: request.POST.get(f"nouveau_{champ}", "").strip() for champ in champs}
            nouvel_admin["email"] = nouvel_admin["email"].lower()
            mot_de_passe = request.POST.get("nouveau_password1", "")
            erreurs = []
            # L'admin connecté confirme avec son propre mot de passe.
            if not user.check_password(request.POST.get("mot_de_passe_actuel", "")):
                erreurs.append("Votre mot de passe actuel est incorrect. L’administrateur n’a pas été créé.")
            erreurs += _erreurs_compte_admin(nouvel_admin)
            if mot_de_passe != request.POST.get("nouveau_password2", ""):
                erreurs.append("Les deux mots de passe du nouvel administrateur ne correspondent pas.")
            else:
                try:
                    validate_password(
                        mot_de_passe,
                        get_user_model()(username=nouvel_admin["username"], email=nouvel_admin["email"]),
                    )
                except ValidationError as erreur:
                    erreurs += erreur.messages
            if erreurs:
                _afficher_erreurs(request, erreurs)
            else:
                get_user_model().objects.create_superuser(
                    username=nouvel_admin["username"],
                    email=nouvel_admin["email"],
                    password=mot_de_passe,
                    first_name=nouvel_admin["first_name"],
                    last_name=nouvel_admin["last_name"],
                )
                messages.success(request, f"L’administrateur « {nouvel_admin['username']} » a été créé.")
                return redirect("admin_mon_compte")

        return redirect("admin_mon_compte")

    infos = request.session.pop("admin_mon_compte_infos_data", infos)

    return render(request, "administration/mon_compte.html", {
        "infos": infos,
        "administrateurs": get_user_model().objects.filter(is_superuser=True).order_by("username"),
    })


def handel404(request, exception=None):
    """Page « introuvable » (utilisée quand DEBUG = False)."""
    return render(request, "error_404.html", status=404)


def handel500(request):
    """Page « erreur du serveur » (utilisée quand DEBUG = False).

    Rendue SANS request : les données de session, de messages et de l'utilisateur
    ne sont pas chargées. La page s'affiche donc même si la panne vient de la base.
    """
    return HttpResponse(render_to_string("error_500.html"), status=500)
