// Spinner (à droite du texte) sur les boutons d'envoi (connexion, inscription, candidature, enregistrer...).
//
// Quand un formulaire part vers le serveur, le bouton cliqué affiche un cercle qui
// tourne et tous les boutons d'envoi du formulaire sont désactivés : cela montre
// que la demande est en cours et évite les doubles envois.
//
// Pour exclure un formulaire : ajouter l'attribut data-sans-chargement sur <form>.
(function () {
  if (window.__boutonChargement) return; // script inclus plusieurs fois sur une page
  window.__boutonChargement = true;

  // Styles du spinner, ajoutés une seule fois.
  var style = document.createElement("style");
  style.textContent =
    ".btn-chargement{position:relative;pointer-events:none;cursor:progress;opacity:.85}" +
    ".btn-spinner{display:inline-block;flex:none;width:1em;height:1em;margin-left:.5em;" +
    "vertical-align:-.15em;border:2px solid currentColor;border-right-color:transparent;" +
    "border-radius:50%;animation:btn-tourne .7s linear infinite}" +
    "@keyframes btn-tourne{to{transform:rotate(360deg)}}" +
    "@media (prefers-reduced-motion:reduce){.btn-spinner{animation-duration:1.6s}}";
  document.head.appendChild(style);

  var SELECTEUR_ENVOI = 'button[type="submit"], button:not([type]), input[type="submit"]';

  function boutonsDuFormulaire(form) {
    var boutons = Array.prototype.slice.call(form.querySelectorAll(SELECTEUR_ENVOI));
    // Boutons placés hors du <form> mais reliés par l'attribut form="id".
    if (form.id) {
      boutons = boutons.concat(
        Array.prototype.slice.call(document.querySelectorAll('[form="' + form.id + '"]'))
      );
    }
    return boutons;
  }

  function activerChargement(bouton) {
    if (!bouton || bouton.classList.contains("btn-chargement")) return;
    bouton.classList.add("btn-chargement");
    bouton.setAttribute("aria-busy", "true");
    if (bouton.tagName === "BUTTON") {
      var spinner = document.createElement("span");
      spinner.className = "btn-spinner";
      spinner.setAttribute("aria-hidden", "true");
      bouton.appendChild(spinner); // à droite du texte
    }
  }

  function retirerChargement() {
    document.querySelectorAll(".btn-chargement").forEach(function (bouton) {
      bouton.classList.remove("btn-chargement");
      bouton.removeAttribute("aria-busy");
      var spinner = bouton.querySelector(".btn-spinner");
      if (spinner) spinner.remove();
    });
    document.querySelectorAll("[data-desactive-par-chargement]").forEach(function (bouton) {
      bouton.disabled = false;
      bouton.removeAttribute("data-desactive-par-chargement");
    });
  }

  // Écouteur en phase de remontée : il passe après les validations propres à
  // chaque page, et ne fait rien si l'une d'elles a annulé l'envoi.
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || form.hasAttribute("data-sans-chargement")) return;
    // Un envoi dans un nouvel onglet ne quitte pas la page : pas de spinner.
    if (form.target && form.target !== "_self") return;

    // Bouton cliqué ; sinon (envoi par requestSubmit) le bouton qui a le focus,
    // ou à défaut le premier bouton d'envoi du formulaire.
    var bouton = event.submitter;
    if (!bouton && document.activeElement && document.activeElement.tagName === "BUTTON") {
      bouton = document.activeElement;
    }
    if (!bouton) bouton = boutonsDuFormulaire(form)[0];
    activerChargement(bouton);

    // Désactivation différée : le nom et la valeur du bouton cliqué sont ainsi
    // bien transmis au serveur avec le formulaire.
    setTimeout(function () {
      boutonsDuFormulaire(form).forEach(function (b) {
        if (!b.disabled) {
          b.disabled = true;
          b.setAttribute("data-desactive-par-chargement", "");
        }
      });
    }, 0);

    // Sécurité : si la page ne change pas (ex. téléchargement d'un fichier),
    // les boutons redeviennent utilisables après 20 secondes.
    setTimeout(retirerChargement, 20000);
  });

  // Retour arrière du navigateur : la page peut revenir du cache avec le spinner.
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) retirerChargement();
  });
})();
