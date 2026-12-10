/* =============================================================================
   SAREF Academy — Design system · Comportements partagés
   Chargé par templates/base.html. Sans dépendance.

   - [data-toggle-password="#id"] : bouton qui affiche / masque un mot de passe.
     Met à jour aria-pressed, aria-label et l'icône Bootstrap Icons.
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

  const start = () => initPasswordToggles(document);
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start, { once: true });
  } else {
    start();
  }

  window.SarefDS = { initPasswordToggles };
})();
