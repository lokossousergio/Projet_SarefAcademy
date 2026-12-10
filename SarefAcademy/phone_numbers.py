"""Validation et normalisation des numéros de téléphone internationaux."""

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberFormat


MESSAGE_NUMERO_INVALIDE = (
    "Saisissez un numéro de téléphone valide pour le pays sélectionné."
)


def normaliser_telephone(valeur, region="BJ"):
    """Retourne (E.164, erreur) ; les numéros locaux utilisent le pays choisi.

    Un numéro comportant déjà un indicatif international (+ ou 00) garde la
    priorité sur le pays choisi. Le format E.164 est stocké en base et utilisé
    pour construire les liens WhatsApp.
    """
    valeur = (valeur or "").strip()
    if not valeur:
        return "", None
    if len(valeur) > 64:
        return "", MESSAGE_NUMERO_INVALIDE

    region = (region or "BJ").strip().upper()
    if region not in phonenumbers.SUPPORTED_REGIONS:
        region = "BJ"

    saisie = "+" + valeur[2:].lstrip() if valeur.startswith("00") else valeur
    try:
        numero = phonenumbers.parse(saisie, None if saisie.startswith("+") else region)
    except NumberParseException:
        return "", MESSAGE_NUMERO_INVALIDE

    if numero.extension or not phonenumbers.is_valid_number(numero):
        return "", MESSAGE_NUMERO_INVALIDE

    return phonenumbers.format_number(numero, PhoneNumberFormat.E164), None
