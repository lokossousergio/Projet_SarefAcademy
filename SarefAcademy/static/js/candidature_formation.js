document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector(".application-form");
  // Pas de formulaire en étapes (ex. toutes les formations déjà choisies) : rien à faire.
  if (!form || !form.querySelector("[data-next]")) return;

  const steps = [...form.querySelectorAll(".form-step")];
  const indicators = [...document.querySelectorAll("[data-step-indicator]")];
  const previous = form.querySelector("[data-previous]");
  const next = form.querySelector("[data-next]");
  const finish = form.querySelector("[data-finish]");
  const currentStepLabel = document.querySelector(".stepper-current-label");
  let currentStep = 0;

  const setStep = (index) => {
    currentStep = index;
    steps.forEach((step, stepIndex) => {
      step.hidden = stepIndex !== currentStep;
    });
    indicators.forEach((indicator, stepIndex) => {
      indicator.classList.toggle("is-current", stepIndex === currentStep);
      indicator.classList.toggle("is-complete", stepIndex < currentStep);
      if (stepIndex === currentStep)
        indicator.setAttribute("aria-current", "step");
      else indicator.removeAttribute("aria-current");
    });
    if (currentStepLabel) {
      const label = indicators[index]?.querySelector("b")?.textContent.trim() || "";
      currentStepLabel.textContent = `Étape ${index + 1} sur ${steps.length} : ${label}`;
    }
    previous.hidden = currentStep === 0;
    next.hidden = currentStep === steps.length - 1;
    finish.hidden = currentStep !== steps.length - 1;
  };

  // Téléphone (intl-tel-input) : vérifié ici, car il est dans une étape et
  // qu'à l'envoi final son message serait caché dans une étape masquée.
  const telephoneValide = (field) => {
    const valeur = field.value.trim();
    const instance = field._intlPhoneInstance;
    const utils = window.intlTelInput && window.intlTelInput.utils;
    const valide = valeur ? !(instance && utils) || instance.isValidNumber() : !field.required;
    if (!valide) field.dispatchEvent(new Event("blur")); // phone_input.js affiche le message
    return valide;
  };

  // Vérifie les champs d'une étape. Les règles (format, CV en PDF de 2 Mo
  // maximum, confirmation du mot de passe...) sont celles de form_validation.js :
  // le message précis s'affiche sous le champ, et il disparaît dès que la
  // saisie est corrigée (ex. un nouveau CV plus léger).
  const validateStep = (index) => {
    for (const field of steps[index].querySelectorAll("input, textarea, select")) {
      const valide = field.matches("[data-intl-phone]")
        ? telephoneValide(field)
        : window.validerChamp ? window.validerChamp(field) : field.checkValidity();
      if (!valide) {
        setStep(index);
        field.focus();
        return false;
      }
    }
    return true;
  };

  const updateSummary = () => {
    const selected = form.querySelector('input[name="formation"]:checked');
    const label = selected
      ?.closest(".course-option")
      ?.querySelector(".course-label")
      ?.textContent.trim();
    document.querySelector("#review-formation").textContent =
      label || "Choisissez une formation";
    const sideFormation = document.querySelector("#side-formation");
    if (sideFormation) {
      sideFormation.textContent = label || "Aucune formation sélectionnée";
    }
    const fullName = form.elements.nom_prenom?.value ||
      [form.elements.prenom?.value, form.elements.nom?.value].filter(Boolean).join(" ");
    document.querySelector("#review-name").textContent = fullName || "—";
    document.querySelector("#review-email").textContent = form.elements.email?.value || "—";
    document.querySelector("#review-phone").textContent = form.elements.telephone?.value || "—";
    const niveauSelect = document.getElementById("candidate-niveau") || form.elements.niveau_etudes;
    const reviewNiveau = document.querySelector("#review-niveau");
    if (reviewNiveau && niveauSelect) {
      if (niveauSelect.value) {
        const selectedOption = niveauSelect.options[niveauSelect.selectedIndex];
        reviewNiveau.textContent = selectedOption ? selectedOption.text.trim() : niveauSelect.value;
      }
    }
    const selectedCv = form.elements.cv.files[0];
    const cvLabel = document.querySelector("#candidate-cv-selection");
    if (cvLabel) {
      cvLabel.textContent = selectedCv?.name || "Choisir un fichier";
      cvLabel.title = selectedCv?.name || "";
    }
    const reviewCv = document.querySelector("#review-cv");
    if (reviewCv) reviewCv.textContent = selectedCv?.name || "À joindre";
  };

  form.addEventListener("input", updateSummary);
  form.addEventListener("change", (event) => {
    if (event.target.name === "formation") {
      form.querySelectorAll(".course-option").forEach((option) => {
        option.classList.toggle("is-selected", option.contains(event.target));
      });
    }
    updateSummary();
  });
  const niveauEl = document.getElementById("candidate-niveau");
  if (niveauEl) {
    niveauEl.addEventListener("change", updateSummary);
  }
  form.querySelectorAll("[data-toggle-password]").forEach((button) => {
    button.addEventListener("click", () => {
      const passwordField = form.querySelector(button.dataset.togglePassword);
      if (!passwordField) return;
      const showPassword = passwordField.type === "password";
      passwordField.type = showPassword ? "text" : "password";
      button.querySelector("i").className = showPassword
        ? "bi bi-eye-slash"
        : "bi bi-eye";
      button.setAttribute(
        "aria-label",
        showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe",
      );
    });
  });
  next.addEventListener("click", () => {
    if (validateStep(currentStep)) {
      updateSummary();
      setStep(Math.min(currentStep + 1, steps.length - 1));
    }
  });
  previous.addEventListener("click", () =>
    setStep(Math.max(currentStep - 1, 0)),
  );
  finish.addEventListener("click", () => {
    for (let index = 0; index < steps.length; index += 1) {
      if (!validateStep(index)) {
        setStep(index);
        return;
      }
    }
    // Envoie le formulaire à Django après validation de chaque étape.
    form.requestSubmit();
  });

  // Motivation : les espaces et retours à la ligne en trop ne comptent pas
  // (le serveur les réduit à un seul espace). Le compteur et la règle des
  // 40 à 150 caractères utilisent donc le texte nettoyé.
  const motivation = form.elements.motivation;
  const compteur = form.querySelector("[data-motivation-compteur]");
  if (motivation) {
    const majMotivation = () => {
      const longueur = motivation.value.trim().split(/\s+/).join(" ").length;
      if (compteur) compteur.textContent = `${longueur} / 150`;
      motivation.setCustomValidity(
        longueur && longueur < 40
          ? `Encore ${40 - longueur} caractère(s) : 40 minimum.`
          : longueur > 150
            ? "150 caractères maximum."
            : "",
      );
    };
    motivation.addEventListener("input", majMotivation);
    majMotivation();
  }

  updateSummary();
  setStep(currentStep);
});
