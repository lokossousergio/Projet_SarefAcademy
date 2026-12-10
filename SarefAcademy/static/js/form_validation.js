/*
 * Contrôle des champs de tous les formulaires du site.
 *
 * 1. Chaque champ est vérifié avec une expression régulière choisie d'après
 *    son nom (ou son attribut data-regle="...").
 * 2. Un champ incorrect est entouré en rouge avec le message « Champ invalide. ».
 * 3. Le formulaire n'est pas envoyé tant qu'un champ est incorrect.
 * 4. Au rechargement de la page (F5) ou au retour arrière, les champs
 *    reprennent les valeurs envoyées par Django : le navigateur ne remet
 *    plus l'ancienne saisie.
 *
 * Le serveur (views.py) refait toujours ses propres contrôles : ce fichier
 * sert au confort de l'utilisateur, pas à la sécurité.
 *
 * Les numéros de téléphone (data-intl-phone) sont contrôlés par phone_input.js.
 */
(function () {
  // Le fichier peut être inclus deux fois (page + pied de page) : une seule initialisation.
  if (window.__sarefFormValidation) return;
  window.__sarefFormValidation = true;

  const MESSAGE = "Champ invalide.";
  // Message du 2e champ mot de passe quand il ne recopie pas le premier.
  const MESSAGE_CONFIRMATION = "Les deux mots de passe ne correspondent pas.";

  // ---------------------------------------------------------------------------
  // 1. Expressions régulières
  // ---------------------------------------------------------------------------
  const REGEX = {
    // Nom ou prénom d'une personne : lettres (accents compris), espaces,
    // apostrophe, point et tiret. Commence par une lettre, 2 caractères minimum.
    // Ex. « N'Dri Jean-Marc ».
    personne: /^\p{L}[\p{L}\p{M} '’.-]+$/u,
    // Nom d'une formation, d'un module, d'un chapitre ou d'une vague :
    // au moins une lettre ou un chiffre, pas de chevrons < >.
    titre: /^(?=.*[\p{L}\p{N}])[^<>]+$/u,
    // Adresse e-mail (même logique que validate_email de Django) : partie avant
    // le @ sans point au début, à la fin ni en double ; domaine avec accents
    // accepté (ex. jean@société.fr) et extension d'au moins 2 lettres.
    email: /^[A-Za-z0-9!#$%&'*+\/=?^_`{|}~-]+(\.[A-Za-z0-9!#$%&'*+\/=?^_`{|}~-]+)*@([\p{L}\p{N}]([\p{L}\p{N}-]*[\p{L}\p{N}])?\.)+\p{L}{2,}$/u,
    // Identifiant de connexion admin / formateur : nom d'utilisateur ou e-mail.
    identifiant: /^[\w.@+-]+$/,
    // Nom d'utilisateur Django : lettres, chiffres et . @ + - _
    username: /^[\w.@+-]+$/,
    // Mot de passe du site : 8 caractères minimum, une lettre et un chiffre.
    motDePasse: /^(?=.*\p{L})(?=.*\d).{8,}$/u,
    // Mot de passe admin (règles Django) : 8 caractères minimum, pas que des chiffres.
    motDePasseAdmin: /^(?!\d+$).{8,}$/,
    // Code de vérification reçu par e-mail : exactement 6 chiffres.
    code: /^\d{6}$/,
    // Année académique : « 2025-2026 ».
    annee: /^(\d{4})-(\d{4})$/,
    // Lien web commençant par http:// ou https://
    url: /^https?:\/\/[^\s/?#]+\.[^\s/?#]{2,}([/?#]\S*)?$/i,
    // Nombre entier positif.
    entier: /^\d+$/,
    // Montant : 8 chiffres maximum, 2 décimales maximum (point ou virgule).
    montant: /^\d{1,8}([.,]\d{1,2})?$/,
    // Texte libre (motivation, message...) : au moins une lettre ou un chiffre.
    texte: /[\p{L}\p{N}]/u,
    // Confirmation de suppression du compte.
    supprimer: /^SUPPRIMER$/,
    // Extensions de fichiers acceptées.
    pdf: /\.pdf$/i,
    image: /\.(jpe?g|png|webp|gif)$/i,
  };

  const MO = 1024 * 1024;

  // Fichiers : format attendu et taille maximale (mêmes limites que views.py).
  const FICHIERS = {
    cv: { format: "pdf", tailleMax: 2 * MO },
    attestation: { format: "pdf", tailleMax: 5 * MO },
    support_pdf: { format: "pdf", tailleMax: 20 * MO },
    photo: { format: "image", tailleMax: 2 * MO },
  };

  // Champ de confirmation -> champ qu'il doit recopier.
  const CONFIRMATIONS = {
    password_confirmation: "password",
    password2: "password",
    confirmation_mot_de_passe: "nouveau_mot_de_passe",
    new_password2: "new_password1",
    nouveau_password2: "nouveau_password1",
  };

  const PERSONNES = ["prenom", "nom_prenom", "first_name", "last_name", "nouveau_first_name", "nouveau_last_name"];
  const TITRES = ["nom", "titre"];
  const USERNAMES = ["username", "nouveau_username"];
  const MOTS_DE_PASSE = ["password", "nouveau_mot_de_passe", "password_provisoire"];
  const MOTS_DE_PASSE_ADMIN = ["new_password1", "nouveau_password1"];
  const MONTANTS = ["prix", "montant"];
  const TEXTES_LIBRES = ["motivation", "message", "reason", "description", "commentaire_admin", "motif"];

  // ---------------------------------------------------------------------------
  // 2. Choix de la règle d'un champ
  // ---------------------------------------------------------------------------
  function regleDuChamp(field) {
    const nom = field.name || "";
    // Une règle écrite dans le HTML (data-regle="personne") est prioritaire.
    if (field.dataset.regle) return field.dataset.regle;
    if (PERSONNES.includes(nom)) return "personne";
    if (TITRES.includes(nom)) return "titre";
    if (field.type === "email" || nom === "nouveau_email") return "email";
    if (nom === "email") return "identifiant"; // connexion admin / formateur
    if (USERNAMES.includes(nom)) return "username";
    // Le mot de passe d'une page de connexion n'a pas de format à vérifier.
    if (MOTS_DE_PASSE.includes(nom) && field.autocomplete !== "current-password") return "motDePasse";
    if (MOTS_DE_PASSE_ADMIN.includes(nom)) return "motDePasseAdmin";
    if (nom === "code") return "code";
    if (nom === "annee_academique") return "annee";
    if (field.type === "url") return "url";
    if (MONTANTS.includes(nom)) return "montant";
    if (field.type === "number") return "entier";
    if (TEXTES_LIBRES.includes(nom)) return "texte";
    if (nom === "confirmation_suppression") return "supprimer";
    return null;
  }

  // Valeur à contrôler : les espaces en trop d'un texte ne comptent pas
  // (le serveur les retire aussi).
  function valeurDe(field) {
    const valeur = field.value || "";
    if (field.tagName === "TEXTAREA") return valeur.trim().split(/\s+/).join(" ");
    if (field.type === "password") return valeur;
    return valeur.trim();
  }

  // ---------------------------------------------------------------------------
  // 3. Vérification d'un champ
  // ---------------------------------------------------------------------------
  function fichierValide(field) {
    const regle = FICHIERS[field.name];
    if (!regle || !field.files) return true;
    if (field.files.length > 1) return false;
    const fichier = field.files[0];
    if (!fichier) return true;
    return REGEX[regle.format].test(fichier.name) && fichier.size <= regle.tailleMax;
  }

  function regleRespectee(regle, valeur) {
    if (!REGEX[regle]) return true;
    if (!REGEX[regle].test(valeur)) return false;
    if (regle === "annee") {
      // La deuxième année doit suivre la première : « 2025-2026 ».
      const annees = valeur.match(REGEX.annee);
      return Number(annees[2]) === Number(annees[1]) + 1;
    }
    return true;
  }

  function champValide(field) {
    // Contrôles du navigateur : required, type email/number/date, min, max,
    // step, pattern et messages personnalisés (setCustomValidity).
    if (field.validity && !field.validity.valid) return false;

    if (field.type === "file") return fichierValide(field);
    if (["checkbox", "radio"].includes(field.type) || field.tagName === "SELECT") return true;

    const valeur = valeurDe(field);
    if (!valeur) return true; // vide et facultatif

    // Longueurs minimale et maximale écrites dans le HTML.
    const min = Number(field.getAttribute("minlength")) || 0;
    const max = Number(field.getAttribute("maxlength")) || 0;
    if (valeur.length < min || (max && valeur.length > max)) return false;

    if (!regleRespectee(regleDuChamp(field), valeur)) return false;

    const form = field.form;
    if (!form) return true;

    // Confirmation : doit être identique au premier mot de passe.
    const original = CONFIRMATIONS[field.name] && form.elements.namedItem(CONFIRMATIONS[field.name]);
    if (original && original.value !== field.value) return false;

    // Date de fin : jamais avant la date de début.
    if (field.name === "date_fin") {
      const debut = form.elements.namedItem("date_debut");
      if (debut && debut.value && field.value < debut.value) return false;
    }
    return true;
  }

  // ---------------------------------------------------------------------------
  // 4. Affichage du message sous le champ
  // ---------------------------------------------------------------------------
  const styles = `
    .field-error-message { display:block; margin-top:.35rem; color:#dc3545; font-size:.875rem; line-height:1.35; }
    .field-error-message:empty { display:none; }
    .is-invalid { border-color:#dc3545 !important; }
    .is-invalid:focus { box-shadow:0 0 0 .2rem rgba(220,53,69,.15) !important; }
    input.is-invalid:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=submit]):not([type=button]):not([type=file]):not([type=hidden]),
    textarea.is-invalid, select.is-invalid {
      background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Ccircle cx='8' cy='8' r='6.5' fill='none' stroke='%23dc3545' stroke-width='1.5'/%3E%3Cpath d='M8 4.5v4' stroke='%23dc3545' stroke-width='1.5' stroke-linecap='round'/%3E%3Ccircle cx='8' cy='11.5' r='.8' fill='%23dc3545'/%3E%3C/svg%3E") !important;
      background-repeat:no-repeat !important;
      background-position:right .75rem center !important;
      background-size:1rem 1rem !important;
      padding-right:2.5rem !important;
    }
    select.is-invalid.form-select {
      background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Ccircle cx='8' cy='8' r='6.5' fill='none' stroke='%23dc3545' stroke-width='1.5'/%3E%3Cpath d='M8 4.5v4' stroke='%23dc3545' stroke-width='1.5' stroke-linecap='round'/%3E%3Ccircle cx='8' cy='11.5' r='.8' fill='%23dc3545'/%3E%3C/svg%3E"),var(--bs-form-select-bg-img) !important;
      background-position:right 2rem center,right .75rem center !important;
      background-size:1rem 1rem,16px 12px !important;
    }
    .input-group:has(> .btn) > input.is-invalid,
    .input-group:has(> button) > input.is-invalid { background-position:right 2.5rem center !important; }
  `;

  function installerStyles() {
    if (document.getElementById("live-form-validation-styles")) return;
    const style = document.createElement("style");
    style.id = "live-form-validation-styles";
    style.textContent = styles;
    document.head.appendChild(style);
  }

  // Champs ignorés : cachés, désactivés, boutons et téléphones (phone_input.js).
  function champIgnore(field) {
    return field.disabled
      || ["hidden", "submit", "button", "reset"].includes(field.type)
      || field.matches("[data-intl-phone]");
  }

  // Trouve (ou crée) la zone de message sous le champ.
  function zoneMessage(field) {
    if (field._zoneMessage) return field._zoneMessage;
    const groupe = field.closest(".input-group");
    let zone = (field.id && document.getElementById(`${field.id}-error`))
      || (field.id === "photo" && document.getElementById("photoError"))
      || (groupe && groupe.querySelector(".invalid-feedback, .field-error-text"))
      || (field.parentElement && field.parentElement.querySelector(".invalid-feedback, .field-error-text"));
    if (!zone) {
      zone = document.createElement("div");
      zone.className = "field-error-message";
      zone.id = `field-error-${Math.random().toString(36).slice(2, 10)}`;
      // Le message va sous le bloc entier (groupe, case à cocher, téléphone).
      const bloc = field.closest(".iti, .input-group, .form-check") || field;
      bloc.insertAdjacentElement("afterend", zone);
    }
    zone.setAttribute("aria-live", "polite");
    if (zone.id) {
      const decrit = (field.getAttribute("aria-describedby") || "").split(" ");
      if (!decrit.includes(zone.id)) field.setAttribute("aria-describedby", decrit.concat(zone.id).join(" ").trim());
    }
    field._zoneMessage = zone;
    return zone;
  }

  function marquer(field, invalide, message = MESSAGE) {
    const zone = zoneMessage(field);
    zone.textContent = invalide ? message : "";
    zone.hidden = !invalide;
    zone.classList.toggle("d-none", !invalide);
    field.classList.toggle("is-invalid", invalide);
    if (invalide) field.setAttribute("aria-invalid", "true");
    else field.removeAttribute("aria-invalid");
  }

  // Vérifie un champ, affiche ou efface son message. Retourne true s'il est bon.
  // True si field est un champ de confirmation rempli mais différent du mot de passe.
  function confirmationDifferente(field) {
    const original = CONFIRMATIONS[field.name] && field.form && field.form.elements.namedItem(CONFIRMATIONS[field.name]);
    return Boolean(original && field.value && original.value !== field.value);
  }

  // Liste en français : ["a"] -> « a » ; ["a", "b", "c"] -> « a, b et c ».
  function listeFr(elements) {
    if (elements.length < 2) return elements.join("");
    return elements.slice(0, -1).join(", ") + " et " + elements[elements.length - 1];
  }

  // Message précis pour un nouveau mot de passe : dit exactement ce qui manque.
  // Ex. « Mot de passe trop faible : il manque 3 caractères et un chiffre. »
  function messageMotDePasse(valeur, regle) {
    const manques = [];
    if (valeur.length < 8) {
      const reste = 8 - valeur.length;
      manques.push(`${reste} caractère${reste > 1 ? "s" : ""}`);
    }
    if (regle === "motDePasse") {
      // Règle du site (étudiants, formateurs) : une lettre et un chiffre.
      if (!/\p{L}/u.test(valeur)) manques.push("une lettre");
      if (!/\d/.test(valeur)) manques.push("un chiffre");
    } else if (/^\d+$/.test(valeur)) {
      // Règle Django (administrateurs) : pas uniquement des chiffres.
      return "Le mot de passe doit contenir au moins une lettre.";
    }
    if (!manques.length) return MESSAGE;
    return `Mot de passe trop faible : il manque ${listeFr(manques)}.`;
  }

  // Messages précis pour chaque règle : on dit à l'utilisateur ce qui ne va pas.
  function messageRegle(regle, valeur) {
    switch (regle) {
      case "personne":
        if (/\d/.test(valeur)) return "Ce champ ne doit pas contenir de chiffres.";
        if (valeur.length < 2) return "Saisissez au moins 2 lettres.";
        if (!/^\p{L}/u.test(valeur)) return "Ce champ doit commencer par une lettre.";
        return "Utilisez seulement des lettres, des espaces, des apostrophes ou des tirets.";
      case "titre":
        if (/[<>]/.test(valeur)) return "Les caractères < et > ne sont pas autorisés.";
        return "Saisissez au moins une lettre ou un chiffre.";
      case "email":
        if (/\s/.test(valeur)) return "L’adresse e-mail ne doit pas contenir d’espace.";
        if (!valeur.includes("@")) return "L’adresse e-mail doit contenir un @ (ex. nom@exemple.com).";
        return "Adresse e-mail incomplète (ex. nom@exemple.com).";
      case "identifiant":
        return "Saisissez votre nom d’utilisateur ou votre adresse e-mail, sans espace.";
      case "username":
        return "Lettres, chiffres et . @ + - _ uniquement, sans espace.";
      case "code":
        return "Saisissez les 6 chiffres du code reçu par e-mail.";
      case "annee":
        if (!REGEX.annee.test(valeur)) return "Format attendu : 2025-2026.";
        return "La deuxième année doit suivre la première (ex. 2025-2026).";
      case "url":
        return "Le lien doit commencer par http:// ou https:// (ex. https://www.youtube.com/…).";
      case "entier":
        return "Saisissez un nombre entier, sans virgule.";
      case "montant":
        return "Montant non valide : chiffres uniquement, 2 décimales maximum (ex. 150000).";
      case "texte":
        return "Écrivez au moins une lettre ou un chiffre.";
      case "supprimer":
        return "Écrivez SUPPRIMER en majuscules pour confirmer.";
      default:
        return MESSAGE;
    }
  }

  // Message pour un fichier refusé (format, taille ou nombre).
  function messageFichier(field) {
    const regle = FICHIERS[field.name];
    if (field.validity.valueMissing) return "Ajoutez un fichier.";
    if (!regle) return MESSAGE;
    if (field.files.length > 1) return "Ajoutez un seul fichier.";
    const fichier = field.files[0];
    if (!fichier) return field.validationMessage || MESSAGE;
    if (!REGEX[regle.format].test(fichier.name)) {
      return regle.format === "pdf" ? "Le fichier doit être un PDF." : "Format accepté : JPG, PNG, WEBP ou GIF.";
    }
    return `Le fichier dépasse ${regle.tailleMax / MO} Mo.`;
  }

  // Date au format JJ/MM/AAAA pour les messages (« 2026-12-03 » -> « 03/12/2026 »).
  function dateFr(iso) {
    const morceaux = (iso || "").slice(0, 10).split("-");
    return morceaux.length === 3 ? `${morceaux[2]}/${morceaux[1]}/${morceaux[0]}` : iso;
  }

  // Choisit le message à afficher sous un champ incorrect.
  function messageDuChamp(field) {
    const v = field.validity;
    const valeur = valeurDe(field);
    const regle = regleDuChamp(field);

    if (field.type === "file") return messageFichier(field);

    // Champ obligatoire laissé vide.
    if (v.valueMissing) {
      if (field.type === "checkbox") return "Cochez cette case pour continuer.";
      if (field.type === "radio" || field.tagName === "SELECT") return "Choisissez une option.";
      return "Ce champ est obligatoire.";
    }

    if (confirmationDifferente(field)) return MESSAGE_CONFIRMATION;

    // Message déjà préparé par un autre script (ex. motivation : « Encore 12 caractère(s)… »).
    if (v.customError && field.validationMessage && field.validationMessage !== "invalid") {
      return field.validationMessage;
    }

    // Nombres et dates.
    if (v.badInput) return field.type === "number" ? "Saisissez un nombre." : "Saisissez une date valide.";
    const estDate = field.type === "date" || field.type === "datetime-local";
    if (v.rangeUnderflow) {
      return estDate ? `La date ne peut pas être avant le ${dateFr(field.min)}.` : `La valeur minimale est ${field.min}.`;
    }
    if (v.rangeOverflow) {
      return estDate ? `La date ne peut pas être après le ${dateFr(field.max)}.` : `La valeur maximale est ${field.max}.`;
    }
    if (v.stepMismatch) {
      return field.step === "1" || !field.step ? "Saisissez un nombre entier, sans virgule." : "Trop de chiffres après la virgule.";
    }
    if (field.name === "date_fin" && field.form) {
      const debut = field.form.elements.namedItem("date_debut");
      if (debut && debut.value && field.value < debut.value) return "La date de fin doit être après la date de début.";
    }

    // Mots de passe : on dit exactement ce qui manque.
    if (valeur && (regle === "motDePasse" || regle === "motDePasseAdmin")) {
      return messageMotDePasse(valeur, regle);
    }

    // Longueur.
    const min = Number(field.getAttribute("minlength")) || 0;
    const max = Number(field.getAttribute("maxlength")) || 0;
    if (valeur.length < min) {
      const reste = min - valeur.length;
      return `Encore ${reste} caractère${reste > 1 ? "s" : ""} : ${min} minimum.`;
    }
    if (max && valeur.length > max) return `${max} caractères maximum (actuellement ${valeur.length}).`;

    // Format attendu par la règle (nom, e-mail, lien...).
    if (regle && !regleRespectee(regle, valeur)) return messageRegle(regle, valeur);
    if (v.typeMismatch) return messageRegle(field.type === "email" ? "email" : "url", valeur);
    if (v.patternMismatch) return field.title || "Le format n’est pas valide.";

    return MESSAGE; // cas non prévu : message général
  }

  function verifier(field) {
    if (champIgnore(field)) return true;
    const valide = champValide(field);
    marquer(field, !valide, valide ? "" : messageDuChamp(field));
    return valide;
  }

  // Disponible pour les autres scripts (ex. étapes de la candidature).
  window.validerChamp = verifier;

  // ---------------------------------------------------------------------------
  // 5. Rechargement de la page : on remet les valeurs envoyées par Django
  // ---------------------------------------------------------------------------
  // Firefox remet l'ancienne saisie après F5 ou un retour arrière. Chaque
  // champ reprend sa valeur d'origine (celle écrite dans le HTML par Django).
  // Les mots de passe ne sont pas touchés : le navigateur ne les remet jamais
  // et le gestionnaire de mots de passe doit pouvoir les remplir.
  // Champs non touchés :
  //  - dans une fenêtre (.modal) : remplis par JavaScript à l'ouverture ;
  //  - dans un filtre AJAX : l'adresse de la page contient déjà les filtres.
  function remettreValeursDuServeur() {
    document.querySelectorAll("form input, form select, form textarea").forEach((field) => {
      if (champIgnore(field) || field.type === "password") return;
      if (field.closest(".modal, form[data-filtre-ajax]")) return;
      let change = false;
      if (field.type === "checkbox" || field.type === "radio") {
        change = field.checked !== field.defaultChecked;
        field.checked = field.defaultChecked;
      } else if (field.tagName === "SELECT") {
        Array.from(field.options).forEach((option) => {
          if (option.selected !== option.defaultSelected) change = true;
          option.selected = option.defaultSelected;
        });
      } else if (field.type === "file") {
        change = Boolean(field.value);
        field.value = "";
      } else {
        change = field.value !== field.defaultValue;
        field.value = field.defaultValue;
      }
      // Prévient les autres scripts (compteurs, résumés...) du changement.
      if (change) {
        field.dispatchEvent(new Event("input", { bubbles: true }));
        field.dispatchEvent(new Event("change", { bubbles: true }));
      }
      if (field.classList.contains("is-invalid") && field._zoneMessage) marquer(field, false);
    });
  }

  function pageRechargee() {
    const navigation = performance.getEntriesByType ? performance.getEntriesByType("navigation")[0] : null;
    return Boolean(navigation && ["reload", "back_forward"].includes(navigation.type));
  }

  // ---------------------------------------------------------------------------
  // 6. Branchement sur les formulaires
  // ---------------------------------------------------------------------------
  function preparerFormulaire(form) {
    if (form.dataset.liveValidationReady) return;
    form.dataset.liveValidationReady = "1";
    form.noValidate = true; // nos messages remplacent les bulles du navigateur

    const champs = Array.from(form.querySelectorAll("input, select, textarea"));

    champs.forEach((field) => {
      // Pendant la frappe : on efface l'erreur dès que le champ redevient bon.
      field.addEventListener("input", () => {
        if (field.classList.contains("is-invalid")) verifier(field);
        // La confirmation suit le mot de passe qu'elle recopie.
        Object.keys(CONFIRMATIONS).forEach((nom) => {
          const confirmation = form.elements.namedItem(nom);
          if (CONFIRMATIONS[nom] === field.name && confirmation && confirmation.value) verifier(confirmation);
        });
      });
      // En quittant le champ ou en changeant une liste / un fichier : contrôle complet.
      field.addEventListener("blur", () => verifier(field));
      field.addEventListener("change", () => verifier(field));
    });

    // Envoi : bloqué si un seul champ est incorrect.
    form.addEventListener("submit", (event) => {
      let premierInvalide = null;
      champs.forEach((field) => {
        if (!verifier(field) && !premierInvalide) premierInvalide = field;
      });
      if (premierInvalide) {
        // preventDefault bloque l'envoi ; bouton_chargement.js le voit et
        // n'affiche pas son indicateur de chargement.
        event.preventDefault();
        premierInvalide.focus();
      }
    });
  }

  function initialiser() {
    installerStyles();
    if (pageRechargee()) remettreValeursDuServeur();
    document.querySelectorAll("form").forEach(preparerFormulaire);
  }

  // Retour arrière depuis le cache du navigateur : la page n'est pas
  // rechargée, on remet donc aussi les valeurs d'origine.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) remettreValeursDuServeur();
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initialiser, { once: true });
  else initialiser();
})();
