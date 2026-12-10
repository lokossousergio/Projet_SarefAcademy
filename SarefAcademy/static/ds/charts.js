/* =============================================================================
   SAREF Academy — Graphiques (design system)
   Dessine chaque <figure class="sa-chart" data-chart="..."> à partir de son
   tableau (partials/app/graphique.html). Le tableau reste la source et la vue
   accessible : il est refermé sous le graphique, jamais supprimé.

   Types (data-chart) :
     colonnes   évolution dans le temps, une série (SVG, axe des valeurs)
     barres     comparaison classée, une barre par catégorie (HTML)
     segments   répartition d'un tout, une barre segmentée + légende chiffrée (HTML)

   Règles suivies (méthode dataviz) : marques fines (colonnes ≤ 24 px, extrémité
   arrondie de 4 px, base carrée), grille en filet, étiquettes sélectives
   (dernière valeur et maximum), info-bulle au survol ET au focus clavier,
   textes en couleurs de texte (jamais la couleur de la série), couleurs
   d'état réservées (data-ton : success, warning, danger, neutral).
   Les libellés sont insérés avec textContent (jamais innerHTML).
   ============================================================================= */
(function () {
  "use strict";

  var NS = "http://www.w3.org/2000/svg";
  var nombre = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });

  function formater(valeur, unite) {
    return nombre.format(valeur) + (unite ? " " + unite : "");
  }
  // Graduation compacte de l'axe : 0, 250 k, 500 k... au-delà de 10 000
  function formaterAxe(valeur) {
    if (valeur >= 1000000) return nombre.format(valeur / 1000000) + " M";
    if (valeur >= 10000) return nombre.format(valeur / 1000) + " k";
    return nombre.format(valeur);
  }
  // Pas « rond » pour l'axe : 1, 2, 5 × 10^n, environ 4 graduations
  function pasRond(max) {
    if (max <= 0) return 1;
    var brut = max / 4;
    var puissance = Math.pow(10, Math.floor(Math.log10(brut)));
    var r = brut / puissance;
    var pas = r <= 1 ? 1 : r <= 2 ? 2 : r <= 5 ? 5 : 10;
    return Math.max(1, pas * puissance);
  }

  function lireDonnees(figure) {
    return Array.prototype.map.call(figure.querySelectorAll("tbody tr"), function (tr) {
      return {
        libelle: tr.querySelector("th").textContent.trim(),
        valeur: parseFloat(tr.querySelector("td").dataset.valeur) || 0,
        ton: tr.dataset.ton || ""
      };
    });
  }

  function el(nom, attributs, parent) {
    var noeud = document.createElementNS(NS, nom);
    for (var cle in attributs) noeud.setAttribute(cle, attributs[cle]);
    if (parent) parent.appendChild(noeud);
    return noeud;
  }
  function div(classe, parent, texte) {
    var noeud = document.createElement("div");
    if (classe) noeud.className = classe;
    if (texte !== undefined) noeud.textContent = texte;
    if (parent) parent.appendChild(noeud);
    return noeud;
  }

  /* --- Info-bulle partagée par la figure (valeur d'abord, libellé ensuite) -- */
  function infobulle(figure) {
    var bulle = figure.querySelector(".sa-chart__tip");
    if (!bulle) {
      bulle = div("sa-chart__tip", figure);
      bulle.setAttribute("role", "status");
      bulle.hidden = true;
      div("sa-chart__tip-value", bulle);
      div("sa-chart__tip-label", bulle);
    }
    return {
      montrer: function (point, unite, cible) {
        bulle.children[0].textContent = formater(point.valeur, unite);
        bulle.children[1].textContent = point.libelle;
        bulle.hidden = false;
        var f = figure.getBoundingClientRect();
        var c = cible.getBoundingClientRect();
        var x = c.left - f.left + c.width / 2;
        var largeur = bulle.offsetWidth;
        x = Math.max(largeur / 2, Math.min(f.width - largeur / 2, x));
        bulle.style.left = x + "px";
        bulle.style.top = (c.top - f.top - bulle.offsetHeight - 8) + "px";
      },
      cacher: function () { bulle.hidden = true; }
    };
  }

  function brancher(cible, point, unite, bulle) {
    cible.setAttribute("tabindex", "0");
    cible.setAttribute("aria-label", point.libelle + " : " + formater(point.valeur, unite));
    function montrer() { cible.classList.add("is-active"); bulle.montrer(point, unite, cible); }
    function cacher() { cible.classList.remove("is-active"); bulle.cacher(); }
    cible.addEventListener("pointerenter", montrer);
    cible.addEventListener("pointerleave", cacher);
    cible.addEventListener("focus", montrer);
    cible.addEventListener("blur", cacher);
  }

  /* --- Colonnes (SVG) ------------------------------------------------------ */
  function colonnes(figure, zone, points, unite) {
    var largeur = Math.max(260, zone.clientWidth);
    var hauteur = 220;
    var marge = { haut: 20, droite: 8, bas: 28, gauche: 44 };
    var maxDonnee = Math.max.apply(null, points.map(function (p) { return p.valeur; }));
    var pas = pasRond(maxDonnee);
    var max = Math.ceil(maxDonnee / pas) * pas || pas;
    var h = hauteur - marge.haut - marge.bas;
    var l = largeur - marge.gauche - marge.droite;
    var bande = l / points.length;
    var epaisseur = Math.min(24, bande * 0.56);
    var y = function (v) { return marge.haut + h - (v / max) * h; };

    // Tracé à la largeur réelle : 1 unité du viewBox = 1 px, le texte garde sa taille
    var svg = el("svg", { viewBox: "0 0 " + largeur + " " + hauteur, width: largeur, height: hauteur, role: "group" });
    svg.setAttribute("aria-label", figure.querySelector(".sa-chart__title").textContent.trim());

    // Grille en filet + graduations
    for (var v = 0; v <= max + 0.0001; v += pas) {
      el("line", { x1: marge.gauche, x2: largeur - marge.droite, y1: y(v), y2: y(v), class: v === 0 ? "sa-chart__base" : "sa-chart__grid" }, svg);
      var t = el("text", { x: marge.gauche - 8, y: y(v), class: "sa-chart__tick", "text-anchor": "end", "dominant-baseline": "middle" }, svg);
      t.textContent = formaterAxe(v);
    }

    var bulle = infobulle(figure);
    var indexMax = points.reduce(function (iMax, p, i) { return p.valeur > points[iMax].valeur ? i : iMax; }, 0);
    // Libellés de l'axe du temps : tous s'ils tiennent, sinon un sur deux
    var unSurDeux = bande < 56;

    points.forEach(function (point, i) {
      var cx = marge.gauche + bande * i + bande / 2;
      var groupe = el("g", { class: "sa-chart__mark" + (point.ton ? " sa-chart__mark--" + point.ton : "") }, svg);
      // Zone de survol : toute la bande (plus grande que la colonne)
      el("rect", { x: cx - bande / 2, y: marge.haut, width: bande, height: h, class: "sa-chart__hit" }, groupe);
      if (point.valeur > 0) {
        var haut = y(point.valeur);
        var r = Math.min(4, (marge.haut + h - haut) / 2, epaisseur / 2);
        var x0 = cx - epaisseur / 2, x1 = cx + epaisseur / 2, bas = marge.haut + h;
        // Extrémité arrondie, base carrée
        el("path", {
          class: "sa-chart__bar",
          d: "M" + x0 + "," + bas + "V" + (haut + r) + "Q" + x0 + "," + haut + " " + (x0 + r) + "," + haut +
             "H" + (x1 - r) + "Q" + x1 + "," + haut + " " + x1 + "," + (haut + r) + "V" + bas + "Z"
        }, groupe);
        // Étiquettes sélectives : la dernière période et le maximum
        if (i === points.length - 1 || i === indexMax) {
          var etiquette = el("text", { x: cx, y: haut - 6, class: "sa-chart__value", "text-anchor": "middle" }, groupe);
          etiquette.textContent = formaterAxe(point.valeur);
        }
      }
      if (!unSurDeux || i % 2 === (points.length - 1) % 2) {
        var lib = el("text", { x: cx, y: hauteur - 8, class: "sa-chart__tick", "text-anchor": "middle" }, svg);
        lib.textContent = point.libelle;
      }
      brancher(groupe, point, unite, bulle);
    });
    zone.appendChild(svg);
  }

  /* --- Barres classées (HTML) --------------------------------------------- */
  function barres(figure, zone, points, unite) {
    var max = Math.max.apply(null, points.map(function (p) { return p.valeur; })) || 1;
    var liste = div("sa-chart__bars", zone);
    var bulle = infobulle(figure);
    points.forEach(function (point) {
      var ligne = div("sa-chart__row", liste);
      div("sa-chart__label", ligne, point.libelle);
      var piste = div("sa-chart__track", ligne);
      var barre = div("sa-chart__hbar" + (point.ton ? " sa-chart__hbar--" + point.ton : ""), piste);
      barre.style.setProperty("--value", (point.valeur / max * 100) + "%");
      div("sa-chart__num", ligne, formater(point.valeur, unite));
      brancher(ligne, point, unite, bulle);
    });
  }

  /* --- Barre segmentée + légende (HTML) ----------------------------------- */
  function segments(figure, zone, points, unite) {
    var total = points.reduce(function (s, p) { return s + p.valeur; }, 0) || 1;
    var barre = div("sa-chart__stack", zone);
    var legende = document.createElement("ul");
    legende.className = "sa-chart__legend";
    zone.appendChild(legende);
    var bulle = infobulle(figure);
    points.forEach(function (point) {
      var part = Math.round(point.valeur / total * 100);
      var classe = point.ton ? " sa-chart__seg--" + point.ton : "";
      if (point.valeur > 0) {
        var seg = div("sa-chart__seg" + classe, barre);
        seg.style.setProperty("--value", String(point.valeur));
        brancher(seg, point, unite, bulle);
      }
      var item = document.createElement("li");
      div("sa-chart__swatch" + classe, item);
      div("sa-chart__legend-label", item, point.libelle);
      div("sa-chart__legend-value", item, formater(point.valeur, unite) + " · " + part + " %");
      legende.appendChild(item);
    });
  }

  var DESSINS = { colonnes: colonnes, barres: barres, segments: segments };

  function dessiner(figure) {
    var zone = figure.querySelector("[data-chart-plot]");
    var dessin = DESSINS[figure.dataset.chart];
    if (!zone || !dessin) return;
    var points = lireDonnees(figure);
    var unite = figure.dataset.unite || "";
    zone.textContent = "";
    var vide = !points.length || points.every(function (p) { return p.valeur === 0; });
    figure.querySelector("[data-chart-empty]").hidden = !vide;
    // Zone visible avant de mesurer sa largeur (le SVG est tracé à la taille réelle)
    zone.hidden = vide;
    if (!vide) dessin(figure, zone, points, unite);
    if (!figure.dataset.pret) {
      // Graphique dessiné : le tableau reste disponible, refermé dessous
      figure.dataset.pret = "1";
      figure.querySelector("[data-chart-data]").open = false;
    }
  }

  function demarrer() {
    var figures = document.querySelectorAll(".sa-chart[data-chart]");
    figures.forEach(dessiner);
    // Les colonnes suivent la largeur du conteneur
    if ("ResizeObserver" in window) {
      var largeurs = new WeakMap();
      var ro = new ResizeObserver(function (entrees) {
        entrees.forEach(function (e) {
          var w = Math.round(e.contentRect.width);
          if (largeurs.get(e.target) === w) return;
          largeurs.set(e.target, w);
          if (e.target.dataset.chart === "colonnes") dessiner(e.target);
        });
      });
      figures.forEach(function (f) { ro.observe(f); });
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer);
  else demarrer();
})();
