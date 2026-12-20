/* =============================================================================
   SAREF Academy — Design system · Comportements partagés
   Chargé par templates/base.html. Sans dépendance.

   - [data-toggle-password="#id"] : bouton qui affiche / masque un mot de passe.
     Met à jour aria-pressed, aria-label et l'icône Bootstrap Icons.
   - Touche « / » : place le curseur dans la recherche de la barre du haut
     (#recherche-globale), sauf pendant une saisie.
   ============================================================================= */
(() => {
  "use strict";

  function initPasswordToggles(root) {
    root.querySelectorAll("[data-toggle-password]").forEach((button) => {
      if (button.dataset.saReady) return;
      button.dataset.saReady = "1";
      const input = document.querySelector(button.dataset.togglePassword);
      if (!input) return;
      const labelShow = button.getAttribute("aria-label") || "Afficher le mot de passe";
      const labelHide = labelShow.replace("Afficher", "Masquer");
      button.setAttribute("aria-pressed", "false");

      button.addEventListener("click", () => {
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        button.setAttribute("aria-pressed", String(show));
        button.setAttribute("aria-label", show ? labelHide : labelShow);
        const icon = button.querySelector(".bi");
        if (icon) icon.className = show ? "bi bi-eye-slash" : "bi bi-eye";
      });
    });
  }

  function initSearchShortcut() {
    const champ = document.getElementById("recherche-globale");
    if (!champ) return;
    document.addEventListener("keydown", (event) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
      const cible = event.target;
      if (cible.closest("input, textarea, select, [contenteditable='true']")) return;
      event.preventDefault();
      champ.focus();
    });
  }

  const start = () => {
    initPasswordToggles(document);
    initSearchShortcut();
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start, { once: true });
  } else {
    start();
  }

  window.SarefDS = { initPasswordToggles };
})();
