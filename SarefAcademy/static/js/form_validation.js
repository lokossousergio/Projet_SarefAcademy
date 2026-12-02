/* Messages de validation affichés sous les champs, au fil de la saisie. */
(function () {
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

  function estChampValide(field) {
    if (field.matches("[data-intl-phone]")) return true;
    const value = (field.value || "").trim();
    const key = `${field.name || ""} ${field.id || ""}`.toLowerCase();
    const validity = field.validity;
    if (validity && !validity.valid) return false;

    if (value && /(^|[ _-])(nom|prenom|first_name|last_name|nouveau_first_name|nouveau_last_name)([ _-]|$)/i.test(key)) {
      if (value.length < 2 || !/^[\p{L}\p{M}][\p{L}\p{M}\s'’.-]*$/u.test(value)) return false;
    }

    if (value && (field.autocomplete === "new-password" || /^(new_password1|nouveau_password1|nouveau_mot_de_passe|new_password|nouveau_password)$/i.test(field.name || ""))) {
      if (value.length < 8 || !/[\p{L}]/u.test(value) || !/\d/.test(value)) return false;
    }

    const confirmation = /(?:password|mot_de_passe).*(?:2|confirmation|confirm)|(?:2|confirmation|confirm).*(?:password|mot_de_passe)/i.test(field.name || "")
      || /(?:confirmation|confirm)/i.test(field.name || "");
    if (value && confirmation) {
      const baseName = (field.name || "").replace(/(?:2|_confirmation|_confirm)$/i, "");
      const other = field.form && field.form.elements.namedItem(baseName);
      if (other && other.value !== field.value) return false;
      const candidates = field.form ? Array.from(field.form.elements).filter((item) => item !== field && /password|mot_de_passe/i.test(item.name || "")) : [];
      if (!other && candidates.length && candidates[0].value !== field.value) return false;
    }
    return true;
  }

  function messagePour(field) {
    return estChampValide(field) ? "" : "Champ invalide.";
  }

  function zoneErreur(field) {
    return field.closest(".iti, .input-group, .form-check") || field;
  }

  function preparerChamp(field, autoriserLectureSeule = false) {
    if ((!field.willValidate && !autoriserLectureSeule) || field.disabled || field.type === "hidden" || field.matches("[data-intl-phone]")) return null;
    let error = field._liveError;
    if (!error) {
      const group = field.closest(".input-group");
      error = field.id && (document.getElementById(`${field.id}-error`)
        || (field.id === "photo" ? document.getElementById("photoError") : null));
      error = error || (group && group.querySelector(".invalid-feedback, .field-error-text"))
        || (field.parentElement && field.parentElement.querySelector(".invalid-feedback, .field-error-text"));
      if (!error) {
        error = document.createElement("div");
        error.className = "field-error-message";
        error.id = `field-error-${Math.random().toString(36).slice(2, 10)}`;
        zoneErreur(field).insertAdjacentElement("afterend", error);
      }
      error.setAttribute("aria-live", "polite");
      field._liveError = error;
    }
    field.setAttribute("aria-describedby", [field.getAttribute("aria-describedby"), error.id].filter(Boolean).join(" "));
    return error;
  }

  function afficher(field) {
    const error = preparerChamp(field);
    if (!error) return estChampValide(field);
    const message = messagePour(field);
    error.textContent = message;
    error.classList.toggle("d-none", !message);
    error.hidden = !message;
    field.classList.toggle("is-invalid", Boolean(message));
    if (message) field.setAttribute("aria-invalid", "true");
    else field.removeAttribute("aria-invalid");
    return !message;
  }

  function initialiser() {
    installerStyles();
    document.querySelectorAll("form").forEach((form) => {
      if (form.dataset.liveValidationReady) return;
      form.dataset.liveValidationReady = "1";
      form.noValidate = true;
      const fields = Array.from(form.querySelectorAll("input, select, textarea"))
        .filter((field) => preparerChamp(field));
      fields.forEach((field) => {
        let touched = false;
        field.addEventListener("input", () => { touched = true; afficher(field); });
        field.addEventListener("change", () => { touched = true; afficher(field); });
        field.addEventListener("blur", () => { touched = true; afficher(field); });
      });
      form.addEventListener("submit", (event) => {
        let firstInvalid = null;
        fields.forEach((field) => {
          if (!afficher(field) && !firstInvalid) firstInvalid = field;
        });
        if (firstInvalid) {
          event.preventDefault();
          firstInvalid.focus();
        }
      });
    });

    window.afficherErreurChamp = function (message) {
      const text = (message || "").toLocaleLowerCase("fr");
      // Les identifiants refusés sont une réponse d’authentification du serveur,
      // pas une erreur de format à rattacher au champ mot de passe.
      if (/identifiant.{0,40}mot de passe.{0,30}(incorrect|invalide)|identifiants? (incorrects?|invalides?)/.test(text)) return false;
      const motsChamp = /e-?mail|adresse|téléphone|telephone|numéro|indicatif|mot de passe|password|prénom|prenom|nom|cv|fichier|photo|image|code|année|annee|date|motif|commentaire|motivation|prix|montant|titre|ordre|formation|vague|niveau|décision|decision|supprimer|confirmation|champ|obligatoire|valide|incorrect|correspond|choisissez|saisissez|indiquez|minimum|maximum|déjà utilisé/;
      if (!motsChamp.test(text)) return false;

      const fields = Array.from(document.querySelectorAll("form input, form select, form textarea"))
        .filter((field) => !field.disabled && field.type !== "hidden");
      const chercher = (pattern) => fields.find((field) => pattern.test(`${field.name || ""} ${field.id || ""} ${field.type || ""}`.toLowerCase()));
      const targets = [];
      const ajouter = (field) => { if (field && !targets.includes(field)) targets.push(field); };

      if (/e-?mail|adresse/.test(text)) ajouter(chercher(/email|courriel/));
      if (/téléphone|telephone|numéro|indicatif/.test(text)) ajouter(chercher(/telephone|whatsapp|phone|tel/));
      if (/mot de passe|password/.test(text)) {
        if (/ancien|actuel/.test(text)) ajouter(chercher(/ancien|old|current/));
        else if (/correspond/.test(text)) {
          ajouter(chercher(/confirm|confirmation|password2|mot_de_passe2/));
          if (!targets.length) ajouter(chercher(/nouveau|new_password|password/));
        } else if (/nouveau/.test(text)) ajouter(chercher(/nouveau|new_password|password/));
        else ajouter(chercher(/password|mot_de_passe/));
      }
      if (/prénom|prenom/.test(text)) ajouter(chercher(/prenom|first_name/));
      if (/\bnom\b/.test(text)) ajouter(chercher(/(^|\s)(nom|last_name)(\s|$)/));
      if (/\bcv\b|pdf|fichier|photo|image/.test(text)) ajouter(chercher(/file|cv|photo|image/));
      if (/code/.test(text)) ajouter(chercher(/code|jeton/));
      if (/année|annee/.test(text)) ajouter(chercher(/annee/));
      if (/date/.test(text)) ajouter(chercher(/date/));
      if (/motif|commentaire/.test(text)) ajouter(chercher(/motif|commentaire|reason/));
      if (/motivation/.test(text)) ajouter(chercher(/motivation/));
      if (/prix|montant/.test(text)) ajouter(chercher(/prix|montant/));
      if (/titre/.test(text)) ajouter(chercher(/titre/));
      if (/ordre/.test(text)) ajouter(chercher(/ordre/));
      if (/formation/.test(text)) ajouter(chercher(/formation/));
      if (/niveau/.test(text)) ajouter(chercher(/niveau/));
      if (/décision|decision/.test(text)) ajouter(chercher(/decision/));
      if (/accepter|refuser/.test(text)) ajouter(chercher(/decision/));
      if (/supprimer|confirmation/.test(text)) ajouter(chercher(/confirmation|delete/));
      if (/vague/.test(text)) ajouter(chercher(/vague|nom/));

      if (!targets.length) {
        const candidates = fields.filter((field) => field.required && !field.value.trim());
        if (candidates.length) targets.push(candidates[0]);
      }
      if (!targets.length) return false;
      targets.forEach((field) => {
        const phoneError = field.matches("[data-intl-phone]")
          ? field.parentElement.parentElement.querySelector("[data-phone-error]") : null;
        const error = phoneError || preparerChamp(field, true);
        if (error) {
          error.textContent = "Champ invalide.";
          error.hidden = false;
          error.classList.remove("d-none");
        }
        field.classList.add("is-invalid");
        field.setAttribute("aria-invalid", "true");
      });
      return true;
    };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initialiser, { once: true });
  else initialiser();
})();
