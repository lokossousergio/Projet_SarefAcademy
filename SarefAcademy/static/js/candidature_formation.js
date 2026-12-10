/* =============================================================================
   Candidature en étapes (templates/bourse_postule/candidature.html)
   - Une étape [data-etape] visible à la fois ; la liste .sa-steps suit
     (aria-current="step" pour l'étape en cours, .is-done pour les précédentes).
   - Avant de passer à l'étape suivante, ses champs sont vérifiés par
     form_validation.js (window.validerChamp) : le message précis s'affiche sous
     le champ (#{id}-error). Le choix de la formation (boutons radio) est
     vérifié ici, avec son message #formation-error.
   - Le récapitulatif [data-recap] est rempli à partir de la saisie.
   - « Afficher le mot de passe » : géré par static/ds/ds.js (data-toggle-password).
   ============================================================================= */
document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("[data-candidature]");
  // Pas de formulaire en étapes (ex. toutes les formations déjà choisies) : rien à faire.
  if (!form || !form.querySelector("[data-suivant]")) return;

  const etapes = [...form.querySelectorAll("[data-etape]")];
  const reperes = [...document.querySelectorAll("[data-candidature-etapes] > li")];
  const libelleEtape = document.querySelector("[data-candidature-etape]");
  const precedent = form.querySelector("[data-precedent]");
  const suivant = form.querySelector("[data-suivant]");
  const envoyer = form.querySelector("[data-envoyer]");
  let courante = 0;

  const afficher = (index, focaliser) => {
    courante = index;
    etapes.forEach((etape, i) => { etape.hidden = i !== courante; });
    reperes.forEach((repere, i) => {
      repere.classList.toggle("is-done", i < courante);
      if (i === courante) repere.setAttribute("aria-current", "step");
      else repere.removeAttribute("aria-current");
    });
    if (libelleEtape) {
      const nom = reperes[index]?.textContent.trim() || "";
      libelleEtape.textContent = `Étape ${index + 1} sur ${etapes.length} : ${nom}`;
    }
    precedent.hidden = courante === 0;
    suivant.hidden = courante === etapes.length - 1;
    envoyer.hidden = courante !== etapes.length - 1;
    // Changement d'étape demandé par l'utilisateur : le titre de l'étape prend le focus
    if (focaliser) {
      const titre = etapes[courante].querySelector("h3");
      if (titre) { titre.setAttribute("tabindex", "-1"); titre.focus(); }
    }
  };

  // Formation : un bouton radio doit être coché.
  const formationValide = () => {
    const choix = form.querySelectorAll('input[name="formation"]:not(:disabled)');
    if (!choix.length) return true;
    const valide = [...choix].some((radio) => radio.checked);
    const erreur = document.getElementById("formation-error");
    if (erreur) {
      erreur.textContent = valide ? "" : "Choisissez une formation pour continuer.";
      erreur.hidden = valide;
    }
    if (!valide) choix[0].focus();
    return valide;
  };

  // Téléphone (intl-tel-input) : vérifié ici, car à l'envoi final son message
  // serait caché dans une étape masquée.
  const telephoneValide = (champ) => {
    const valeur = champ.value.trim();
    const instance = champ._intlPhoneInstance;
    const utils = window.intlTelInput && window.intlTelInput.utils;
    const valide = valeur ? !(instance && utils) || instance.isValidNumber() : !champ.required;
    if (!valide) champ.dispatchEvent(new Event("blur")); // phone_input.js affiche le message
    return valide;
  };

  const etapeValide = (index) => {
    const etape = etapes[index];
    if (etape.querySelector('input[name="formation"]') && !formationValide()) {
      afficher(index);
      return false;
    }
    for (const champ of etape.querySelectorAll("input, textarea, select")) {
      if (champ.type === "radio" || champ.type === "hidden") continue;
      const valide = champ.matches("[data-intl-phone]")
        ? telephoneValide(champ)
        : window.validerChamp ? window.validerChamp(champ) : champ.checkValidity();
      if (!valide) {
        afficher(index);
        champ.focus();
        return false;
      }
    }
    return true;
  };

  const ecrire = (cle, texte) => {
    const zone = form.querySelector(`[data-recap="${cle}"]`);
    if (zone) zone.textContent = texte;
  };

  const majRecapitulatif = () => {
    const choisie = form.querySelector('input[name="formation"]:checked');
    ecrire("formation", choisie?.closest(".sa-choice")?.querySelector("[data-choix-nom]")?.textContent.trim() || "Choisissez une formation");
    const nom = form.elements.nom_prenom?.value
      || [form.elements.prenom?.value, form.elements.nom?.value].filter(Boolean).join(" ");
    ecrire("nom", nom || "—");
    ecrire("email", form.elements.email?.value || "—");
    ecrire("telephone", form.elements.telephone?.value || "—");
    const niveau = form.elements.niveau_etudes;
    if (niveau) ecrire("niveau", niveau.value ? niveau.options[niveau.selectedIndex].text.trim() : "—");
    ecrire("cv", form.elements.cv?.files[0]?.name || "À joindre");
  };

  form.addEventListener("input", majRecapitulatif);
  form.addEventListener("change", (event) => {
    if (event.target.name === "formation") formationValide();
    majRecapitulatif();
  });

  suivant.addEventListener("click", () => {
    if (etapeValide(courante)) {
      majRecapitulatif();
      afficher(Math.min(courante + 1, etapes.length - 1), true);
    }
  });
  precedent.addEventListener("click", () => afficher(Math.max(courante - 1, 0), true));
  envoyer.addEventListener("click", () => {
    for (let i = 0; i < etapes.length; i += 1) {
      if (!etapeValide(i)) return;
    }
    envoyer.setAttribute("aria-busy", "true");
    // Toutes les étapes sont bonnes : envoi à Django.
    form.requestSubmit();
  });

  // Motivation : les espaces et retours à la ligne en trop ne comptent pas
  // (le serveur les réduit à un seul espace). Compteur et règle des 40 à 150
  // caractères sur le texte nettoyé.
  const motivation = form.elements.motivation;
  const compteur = form.querySelector("[data-motivation-compteur]");
  if (motivation) {
    const majMotivation = () => {
      const longueur = motivation.value.trim().split(/\s+/).join(" ").length;
      if (compteur) compteur.textContent = `${longueur} / 150`;
      motivation.setCustomValidity(
        longueur && longueur < 40
          ? `Encore ${40 - longueur} caractère(s) : 40 minimum.`
          : longueur > 150 ? "150 caractères maximum." : "",
      );
    };
    motivation.addEventListener("input", majMotivation);
    majMotivation();
  }

  majRecapitulatif();
  afficher(courante);
});
