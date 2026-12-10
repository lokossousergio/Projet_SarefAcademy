/*
 * Filtres des listes sans recharger la page (AJAX).
 *
 * Pages : candidatures, étudiants, finance, résultats (admin) et étudiants (formateur).
 *
 * Fonctionnement :
 *   1. on change un filtre (liste, recherche, pastille, page suivante) ;
 *   2. le navigateur demande la MÊME page à Django, avec les filtres dans
 *      l'adresse (?q=...&formation=...) : la vue Django ne change pas, elle
 *      garde ses contrôles d'accès ;
 *   3. dans la réponse, on prend seulement les blocs marqués
 *      data-ajax-zone="..." (tableau, pastilles, export...) et on les remplace
 *      dans la page ;
 *   4. l'adresse est mise à jour : F5 ou un lien copié gardent les filtres.
 *
 * Dans le HTML :
 *   <form method="get" data-filtre-ajax data-sans-chargement>  -> formulaire des filtres
 *   <div data-ajax-zone="resultats">                           -> bloc remplacé
 *
 * Sans JavaScript, ou en cas d'erreur, la page est simplement rechargée
 * comme avant : les filtres marchent toujours.
 */
(function () {
  const DELAI_RECHERCHE = 350; // ms d'attente après la dernière touche tapée
  let requeteEnCours = null;   // pour annuler une recherche dépassée
  let minuterie = null;

  // ---------------------------------------------------------------------------
  // Adresses à demander
  // ---------------------------------------------------------------------------

  // Adresse construite avec les champs du formulaire (les champs vides sont retirés).
  function urlDuFormulaire(form) {
    const params = new URLSearchParams();
    new FormData(form).forEach((valeur, nom) => {
      if (String(valeur).trim()) params.append(nom, valeur);
    });
    const url = new URL(form.action, window.location.href);
    url.search = params.toString();
    return url.href;
  }

  // Adresse d'une pastille (Toutes, En attente...) : on garde la pastille
  // choisie et on ajoute la recherche et les listes visibles du formulaire.
  function urlDePastille(lien, form) {
    const url = new URL(lien.href, window.location.href);
    if (form) {
      form.querySelectorAll("input:not([type=hidden]), select").forEach((champ) => {
        if (!champ.name) return;
        if (champ.value.trim()) url.searchParams.set(champ.name, champ.value);
        else url.searchParams.delete(champ.name);
      });
    }
    url.searchParams.delete("page"); // nouveau filtre : on revient à la page 1
    return url.href;
  }

  // ---------------------------------------------------------------------------
  // Chargement et remplacement des blocs
  // ---------------------------------------------------------------------------

  // Prépare un bloc reçu : visible tout de suite et tableau adapté au mobile.
  function preparerBloc(bloc) {
    if (bloc.classList.contains("reveal")) bloc.classList.add("is-in");
    bloc.querySelectorAll(".reveal").forEach((el) => el.classList.add("is-in"));
    if (window.preparerTableaux) window.preparerTableaux(bloc);
  }

  function marquerChargement(actif) {
    document.querySelectorAll("[data-ajax-zone]").forEach((zone) => {
      zone.style.transition = "opacity .15s";
      zone.style.opacity = actif ? ".5" : "";
      zone.setAttribute("aria-busy", actif ? "true" : "false");
    });
  }

  async function charger(url, form, defiler) {
    // Une nouvelle recherche annule la précédente (frappe rapide).
    if (requeteEnCours) requeteEnCours.abort();
    const controleur = new AbortController();
    requeteEnCours = controleur;
    marquerChargement(true);

    try {
      const reponse = await fetch(url, { signal: controleur.signal, credentials: "same-origin" });
      // Erreur, ou session expirée (Django renvoie vers la connexion) :
      // on ouvre vraiment la page pour que l'utilisateur voie ce qui se passe.
      const memePage = new URL(reponse.url).pathname === new URL(url).pathname;
      if (!reponse.ok || !memePage) {
        window.location.href = url;
        return;
      }

      const nouvellePage = new DOMParser().parseFromString(await reponse.text(), "text/html");

      // Remplace chaque bloc data-ajax-zone par celui de la nouvelle page.
      document.querySelectorAll("[data-ajax-zone]").forEach((zone) => {
        const nouveau = nouvellePage.querySelector(`[data-ajax-zone="${zone.dataset.ajaxZone}"]`);
        if (!nouveau) return;
        preparerBloc(nouveau);
        zone.replaceWith(nouveau);
      });

      // Champs cachés du formulaire (statut, type, vague...) : on reprend
      // ceux de la nouvelle page pour que le prochain filtre les garde.
      const nouveauForm = nouvellePage.querySelector("form[data-filtre-ajax]");
      if (form && nouveauForm) {
        form.querySelectorAll("input[type=hidden]").forEach((champ) => champ.remove());
        nouveauForm.querySelectorAll("input[type=hidden]").forEach((champ) => {
          form.appendChild(document.importNode(champ, true));
        });
      }

      // Nouvelle adresse dans la barre du navigateur (sans recharger).
      history.replaceState(null, "", url);

      // Page suivante / précédente : on remonte en haut du tableau.
      const resultats = document.querySelector('[data-ajax-zone="resultats"]');
      if (defiler && resultats) resultats.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (erreur) {
      if (erreur.name !== "AbortError") window.location.href = url; // réseau coupé...
    } finally {
      if (requeteEnCours === controleur) {
        requeteEnCours = null;
        marquerChargement(false);
      }
    }
  }

  // ---------------------------------------------------------------------------
  // Écouteurs (posés sur document : ils marchent aussi sur les blocs remplacés)
  // ---------------------------------------------------------------------------

  function formulaireFiltre(element) {
    const form = element && element.form;
    return form && form.matches("[data-filtre-ajax]") ? form : null;
  }

  // Touche Entrée dans la recherche.
  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form[data-filtre-ajax]");
    if (!form) return;
    event.preventDefault();
    clearTimeout(minuterie);
    charger(urlDuFormulaire(form), form, false);
  });

  // Liste déroulante (formation, statut, tri, vague) : tout de suite.
  document.addEventListener("change", (event) => {
    const form = formulaireFiltre(event.target);
    if (!form || event.target.tagName !== "SELECT") return;
    charger(urlDuFormulaire(form), form, false);
  });

  // Recherche : on attend que l'utilisateur ait fini de taper.
  document.addEventListener("input", (event) => {
    const form = formulaireFiltre(event.target);
    if (!form || event.target.type !== "search") return;
    clearTimeout(minuterie);
    minuterie = setTimeout(() => charger(urlDuFormulaire(form), form, false), DELAI_RECHERCHE);
  });

  // Pastilles de filtre et liens de pagination (href qui commence par « ? »).
  document.addEventListener("click", (event) => {
    const lien = event.target.closest("a[href^='?']");
    if (!lien || !lien.closest("[data-ajax-zone], form[data-filtre-ajax]")) return;
    if (lien.search.includes("export=")) return; // l'export CSV est un téléchargement
    // Ctrl/Cmd + clic ou clic molette : ouvrir dans un nouvel onglet comme d'habitude.
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    clearTimeout(minuterie); // une recherche en attente ne doit pas annuler ce clic

    const form = document.querySelector("form[data-filtre-ajax]");
    if (lien.closest(".pill-tabs")) {
      // Pastille : elle devient active tout de suite, le serveur confirme ensuite.
      lien.closest(".pill-tabs").querySelectorAll(".pill").forEach((p) => p.classList.toggle("active", p === lien));
      charger(urlDePastille(lien, form), form, false);
    } else {
      charger(lien.href, form, true); // pagination : le lien contient déjà tous les filtres
    }
  });
})();
