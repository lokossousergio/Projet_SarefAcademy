/* =============================================================================
   SAREF Academy — Design system · Comportements partagés
   Chargé par templates/base.html. Sans dépendance.

   - [data-toggle-password="#id"] : bouton qui affiche / masque un mot de passe.
     Met à jour aria-pressed, aria-label et l'icône Bootstrap Icons.
   - Touche « / » : place le curseur dans la recherche du menu
     (#recherche-globale), sauf pendant une saisie (déplie le menu si replié).
   - [data-sa-sidebar-toggle] : replie / déplie le menu latéral (état mémorisé).
   - [data-sa-sidebar-search] : en mode rail, déplie le menu et focus la recherche.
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

  function initDropzones(root) {
    root.querySelectorAll('input[type="file"].sa-input:not([data-sa-dropzone-ready])').forEach((input) => {
      input.dataset.saDropzoneReady = "1";
      const wrap = document.createElement("div");
      wrap.className = "sa-dropzone";

      const body = document.createElement("div");
      body.className = "sa-dropzone__body";
      body.innerHTML =
        '<span class="sa-dropzone__icon" aria-hidden="true"><i class="bi bi-cloud-arrow-up"></i></span>' +
        '<p class="sa-dropzone__text"><span class="sa-dropzone__link">Choisir un fichier</span> ou glisser-déposer ici</p>' +
        '<p class="sa-dropzone__hint"></p>';

      const name = document.createElement("p");
      name.className = "sa-dropzone__file";
      name.setAttribute("aria-live", "polite");

      input.parentNode.insertBefore(wrap, input);
      wrap.appendChild(input);
      wrap.appendChild(body);
      wrap.appendChild(name);
      input.classList.add("sa-dropzone__input");

      const accept = (input.getAttribute("accept") || "").toLowerCase();
      const hint = wrap.querySelector(".sa-dropzone__hint");
      if (accept.includes("pdf")) hint.textContent = "PDF";
      else if (accept.includes("image")) hint.textContent = "Image (JPG, PNG, WEBP)";
      else if (accept) hint.textContent = accept.replace(/\\./g, "").replace(/,/g, ", ");
      else hint.textContent = "";

      const sync = () => {
        const file = input.files && input.files[0];
        name.textContent = file ? file.name : "";
        wrap.classList.toggle("has-file", !!file);
      };
      input.addEventListener("change", sync);

      ["dragenter", "dragover"].forEach((ev) => {
        input.addEventListener(ev, (e) => { e.preventDefault(); wrap.classList.add("is-dragover"); });
      });
      ["dragleave", "drop"].forEach((ev) => {
        input.addEventListener(ev, (e) => { e.preventDefault(); wrap.classList.remove("is-dragover"); });
      });
      input.addEventListener("drop", (e) => {
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {
          try {
            input.files = e.dataTransfer.files;
          } catch (_) {
            /* Certains navigateurs bloquent l'affectation directe : on laisse le comportement natif. */
          }
          input.dispatchEvent(new Event("change", { bubbles: true }));
        }
      });
      sync();
    });
  }

  function initSidebarCollapse() {
    const shell = document.querySelector(".sa-shell");
    if (!shell) return;
    const key = "sa-sidebar-collapsed";
    const buttons = Array.from(document.querySelectorAll("[data-sa-sidebar-toggle]"));
    const navItems = Array.from(shell.querySelectorAll(".sa-nav__item"));
    navItems.forEach((a) => { if (!a.dataset.saLabel) a.dataset.saLabel = a.textContent.trim(); });

    const apply = (collapsed) => {
      shell.classList.toggle("sa-shell--collapsed", collapsed);
      buttons.forEach((btn) => {
        btn.setAttribute("aria-expanded", String(!collapsed));
        btn.setAttribute("aria-label", collapsed ? "Déplier le menu" : "Replier le menu");
        const icon = btn.querySelector(".bi");
        if (icon) icon.className = collapsed ? "bi bi-layout-sidebar-inset" : "bi bi-layout-sidebar-inset-reverse";
        btn.title = collapsed ? "Déplier le menu" : "Replier le menu";
      });
      navItems.forEach((a) => {
        if (collapsed) a.setAttribute("title", a.dataset.saLabel || "");
        else a.removeAttribute("title");
      });
    };

    const setCollapsed = (value) => {
      apply(value);
      try { localStorage.setItem(key, value ? "1" : "0"); } catch (_) {}
    };

    let collapsed = false;
    try { collapsed = localStorage.getItem(key) === "1"; } catch (_) {}
    apply(collapsed);

    buttons.forEach((btn) => {
      btn.addEventListener("click", () => {
        setCollapsed(!shell.classList.contains("sa-shell--collapsed"));
      });
    });

    document.querySelectorAll("[data-sa-sidebar-search]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setCollapsed(false);
        const champ = document.getElementById("recherche-globale");
        if (champ) requestAnimationFrame(() => champ.focus());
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
      const shell = document.querySelector(".sa-shell");
      if (shell && shell.classList.contains("sa-shell--collapsed")) {
        const btn = shell.querySelector("[data-sa-sidebar-toggle]");
        if (btn) btn.click();
      }
      champ.focus();
    });
  }

  const start = () => {
    initPasswordToggles(document);
    initDropzones(document);
    initSearchShortcut();
    initSidebarCollapse();
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start, { once: true });
  } else {
    start();
  }

  window.SarefDS = { initPasswordToggles, initDropzones };
})();
