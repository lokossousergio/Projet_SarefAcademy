/* Sélecteur international commun à tous les formulaires téléphone. */
(function () {
  const paysAfricains = [
    "dz", "ao", "bj", "bw", "bf", "bi", "cv", "cm", "cf", "td",
    "km", "cg", "cd", "ci", "dj", "eg", "gq", "er", "sz", "et",
    "ga", "gm", "gh", "gn", "gw", "ke", "ls", "lr", "ly", "mg",
    "mw", "ml", "mr", "mu", "ma", "mz", "na", "ne", "ng", "rw",
    "st", "sn", "sc", "sl", "so", "za", "ss", "sd", "tz", "tg",
    "tn", "ug", "zm", "zw",
  ];

  function initialiser() {
    if (window.intlTelInput) document.querySelectorAll("[data-intl-phone]").forEach(function (input) {
      const form = input.form;
      if (!form) return;

      const instance = window.intlTelInput(input, {
        initialCountry: input.dataset.initialCountry || "bj",
        countryOrder: paysAfricains,
        countryNameLocale: "fr",
        separateDialCode: true,
        nationalMode: true,
        // Pas d'exemple de numéro d'un pays : on ne sait pas d'où vient la personne.
        autoPlaceholder: "off",
        loadUtils: function () {
          return import("https://cdn.jsdelivr.net/npm/intl-tel-input@25.3.1/build/js/utils.js");
        },
      });
      input._intlPhoneInstance = instance;

      const regionName = input.dataset.phoneRegionField || "telephone_region";
      const regionField = form.elements.namedItem(regionName);
      const error = input.parentElement.parentElement.querySelector("[data-phone-error]");

      function syncRegion() {
        const country = instance.getSelectedCountryData();
        if (regionField && country && country.iso2) regionField.value = country.iso2.toUpperCase();
      }

      function afficherErreur(message) {
        input.classList.add("is-invalid");
        input.setAttribute("aria-invalid", "true");
        if (error) {
          error.textContent = message;
          error.hidden = false;
        }
      }

      function effacerErreur() {
        input.classList.remove("is-invalid");
        input.removeAttribute("aria-invalid");
        if (error) {
          error.textContent = "";
          error.hidden = true;
        }
      }

      let telephoneTouche = false;
      let verificationEnCours = 0;
      let temporisateurValidation;

      async function validerEnDirect(force = false) {
        const valeur = input.value.trim();
        if (!valeur) {
          if (force && input.required) afficherErreur("Ce champ est obligatoire.");
          else effacerErreur();
          return;
        }
        // Évite de signaler un numéro incomplet à chaque premier chiffre saisi.
        if (!force && valeur.replace(/\D/g, "").length < 4) {
          effacerErreur();
          return;
        }

        const tentative = ++verificationEnCours;
        try { await instance.promise; } catch (_) { return; }
        if (tentative !== verificationEnCours) return;
        if (!window.intlTelInput.utils) return;
        if (instance.isValidNumber()) effacerErreur();
        else afficherErreur("Numéro non valide pour le pays choisi. Vérifiez le pays et le nombre de chiffres.");
      }

      input.addEventListener("input", function () {
        telephoneTouche = true;
        window.clearTimeout(temporisateurValidation);
        temporisateurValidation = window.setTimeout(function () { validerEnDirect(); }, 250);
      });
      input.addEventListener("blur", function () {
        telephoneTouche = true;
        validerEnDirect(true);
      });
      input.addEventListener("countrychange", function () {
        syncRegion();
        if (telephoneTouche) validerEnDirect(true);
        else effacerErreur();
      });
      syncRegion();
    });

    document.querySelectorAll("form").forEach(function (form) {
      const inputs = Array.from(form.querySelectorAll("[data-intl-phone]"));
      if (!inputs.length || form.dataset.phoneHandlerReady) return;
      form.dataset.phoneHandlerReady = "1";

      form.addEventListener("submit", async function (event) {
        if (form.dataset.phoneValidated === "1") {
          delete form.dataset.phoneValidated;
          return;
        }

        event.preventDefault();
        let premierInvalide = null;

        for (const input of inputs) {
          const instance = input._intlPhoneInstance;
          const regionName = input.dataset.phoneRegionField || "telephone_region";
          const regionField = form.elements.namedItem(regionName);
          const error = input.parentElement.parentElement.querySelector("[data-phone-error]");
          const required = input.required;
          const valeur = input.value.trim();

          if (!valeur && !required) {
            if (regionField && instance) {
              regionField.value = (instance.getSelectedCountryData().iso2 || "bj").toUpperCase();
            }
            continue;
          }

          if (instance) {
            try { await instance.promise; } catch (_) { /* Le serveur reste la validation de référence. */ }
          }
          const utilsDisponibles = Boolean(window.intlTelInput && window.intlTelInput.utils);
          const valide = Boolean(valeur && (!instance || !utilsDisponibles || instance.isValidNumber()));
          if (!valide) {
            input.classList.add("is-invalid");
            input.setAttribute("aria-invalid", "true");
            if (error) {
              error.textContent = valeur ? "Numéro non valide pour le pays choisi. Vérifiez le pays et le nombre de chiffres." : "Ce champ est obligatoire.";
              error.hidden = false;
            }
            premierInvalide = premierInvalide || input;
            const spinner = form.querySelector(".spinner-border");
            if (spinner) spinner.style.display = "none";
            continue;
          }

          if (regionField) {
            const country = instance.getSelectedCountryData();
            regionField.value = (country.iso2 || "bj").toUpperCase();
          }
          const numeroE164 = instance && utilsDisponibles ? instance.getNumber() : "";
          const valueField = input.dataset.phoneValueField
            ? form.elements.namedItem(input.dataset.phoneValueField)
            : null;
          if (numeroE164) {
            if (valueField) valueField.value = numeroE164;
            else input.value = numeroE164;
          }
        }

        if (premierInvalide) {
          premierInvalide.focus();
          return;
        }

        form.dataset.phoneValidated = "1";
        // Hors de la tâche de l'événement en cours : le navigateur ignore un
        // requestSubmit appelé pendant que l'événement « submit » se propage
        // encore (le formulaire ne partirait jamais).
        const submitter = event.submitter || undefined;
        window.setTimeout(function () {
          form.requestSubmit(submitter);
        }, 0);
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialiser, { once: true });
  } else {
    initialiser();
  }
})();
