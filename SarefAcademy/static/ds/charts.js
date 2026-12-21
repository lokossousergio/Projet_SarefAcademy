/* =============================================================================
   SAREF Academy — Graphiques (design system)
   Dessine chaque <figure class="sa-chart" data-chart="..."> à partir de son
   tableau (partials/app/graphique.html). Le tableau reste la source et la vue
   accessible : il est masqué visuellement (lecteurs d'écran), jamais supprimé.

   Types (data-chart) :
     colonnes   évolution dans le temps, une ou deux séries (SVG, un seul axe)
     barres     comparaison classée, une barre par catégorie (HTML)
     segments   répartition d'un tout, une barre segmentée + légende chiffrée (HTML)

   Règles suivies (méthode dataviz) : marques fines (colonnes ≤ 24 px, extrémité
   arrondie de 4 px, base carrée), grille en filet, un seul axe des valeurs
   (même pour deux séries), étiquettes sélectives, info-bulle au survol ET au
   focus clavier, textes en couleurs de texte (jamais la couleur de la série),
   couleurs d'état réservées (data-ton : success, warning, danger, neutral).
   Les libellés sont insérés avec textContent (jamais innerHTML).
   Termine aussi les sparklines des chiffres clés (svg.sa-spark[data-spark]).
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
      var cellules = tr.querySelectorAll("td");
      var point = {
        libelle: tr.querySelector("th").textContent.trim(),
        valeur: parseFloat(cellules[0].dataset.valeur) || 0,
        ton: tr.dataset.ton || ""
      };
      if (cellules.length > 1 && cellules[1].dataset.valeur2 !== undefined) {
        point.valeur2 = parseFloat(cellules[1].dataset.valeur2) || 0;
      }
      return point;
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

  /* --- Info-bulle partagée par la figure : la période en titre, puis une
     ligne par série (point de couleur, nom, valeur) ----------------------- */
  function infobulle(figure) {
    var bulle = figure.querySelector(".sa-chart__tip");
    if (!bulle) {
      bulle = div("sa-chart__tip", figure);
      bulle.setAttribute("role", "status");
      bulle.hidden = true;
      div("sa-chart__tip-label", bulle);
      div("sa-chart__tip-rows", bulle);
    }
    function ligne(parent, nom, libelle, valeur) {
      var l = div("sa-chart__tip-row", parent);
      if (nom) div("sa-chart__swatch sa-chart__swatch--" + nom, l);
      if (libelle) div("sa-chart__tip-series", l, libelle);
      div("sa-chart__tip-value", l, valeur);
    }
    return {
      montrer: function (point, unite, cible, series) {
        var aDeuxSeries = series && typeof point.valeur2 === "number";
        var lignes = bulle.children[1];
        bulle.children[0].textContent = point.libelle;
        lignes.textContent = "";
        if (aDeuxSeries) {
          ligne(lignes, "1", series.serie1, formater(point.valeur, unite));
          ligne(lignes, "2", series.serie2, formater(point.valeur2, unite));
        } else {
          ligne(lignes, "", "", formater(point.valeur, unite));
        }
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

  function brancher(cible, point, unite, bulle, series) {
    cible.setAttribute("tabindex", "0");
    cible.setAttribute("role", "img");
    var texte = point.libelle + " : ";
    if (series && typeof point.valeur2 === "number") {
      texte += series.serie1 + " " + formater(point.valeur, unite) +
               ", " + series.serie2 + " " + formater(point.valeur2, unite);
    } else {
      texte += formater(point.valeur, unite);
    }
    cible.setAttribute("aria-label", texte);
    function montrer() { cible.classList.add("is-active"); bulle.montrer(point, unite, cible, series); }
    function cacher() { cible.classList.remove("is-active"); bulle.cacher(); }
    cible.addEventListener("pointerenter", montrer);
    cible.addEventListener("pointerleave", cacher);
    cible.addEventListener("focus", montrer);
    cible.addEventListener("blur", cacher);
  }

  /* --- Colonnes (SVG) ------------------------------------------------------ */
  function colonnes(figure, zone, points, unite) {
    var deuxSeries = points.some(function (p) { return typeof p.valeur2 === "number"; });
    var largeur = Math.max(260, zone.clientWidth);
    var hauteur = 220;
    var marge = { haut: 24, droite: 14, bas: 28, gauche: 44 };
    // Deux séries : colonnes empilées, l'axe va jusqu'au total le plus haut
    var total = function (p) { return deuxSeries ? p.valeur + (p.valeur2 || 0) : p.valeur; };
    var maxDonnee = Math.max.apply(null, points.map(total));
    var pas = pasRond(maxDonnee);
    var max = Math.ceil(maxDonnee / pas) * pas || pas;
    var h = hauteur - marge.haut - marge.bas;
    var l = largeur - marge.gauche - marge.droite;
    var bande = l / points.length;
    var epaisseurGroupe = Math.min(56, bande * 0.62); // colonnes larges, façon tableau de bord
    var epaisseur = deuxSeries ? epaisseurGroupe : Math.min(40, bande * 0.56);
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
    var series = deuxSeries
      ? { serie1: figure.dataset.serie1 || "Série 1", serie2: figure.dataset.serie2 || "Série 2" }
      : null;
    var indexMax = points.reduce(function (iMax, p, i) {
      return total(p) > total(points[iMax]) ? i : iMax;
    }, 0);
    // Libellés de l'axe du temps : tous s'ils tiennent, sinon un sur deux
    var unSurDeux = bande < 56;

    points.forEach(function (point, i) {
      var cx = marge.gauche + bande * i + bande / 2;
      // is-max : la période phare (valeur la plus haute), mise en avant en mode application
      var groupe = el("g", { class: "sa-chart__mark" + (!deuxSeries && point.ton ? " sa-chart__mark--" + point.ton : "") + (i === indexMax && maxDonnee > 0 ? " is-max" : "") }, svg);
      // Zone de survol : toute la bande (plus grande que les colonnes)
      el("rect", { x: cx - bande / 2, y: marge.haut, width: bande, height: h, class: "sa-chart__hit" }, groupe);

      // base : valeur de départ (empilement) ; arrondi : extrémité arrondie ou non
      // Colonne en bloc avec relief (face, dessus, côté), comme la référence.
      // base : valeur de départ (empilement) ; dessus : dessiner la face du dessus
      function dessinerBarre(valeur, base, classe, dessus) {
        if (valeur <= 0) return null;
        var haut = y(base + valeur);
        var bas = y(base);
        var x0 = cx - epaisseur / 2;
        var x1 = cx + epaisseur / 2;
        var p = Math.max(2, Math.min(7, epaisseur * 0.16)); // profondeur du relief
        var cl = "sa-chart__bar " + classe;
        el("path", { class: cl, d: "M" + x0 + "," + bas + "V" + haut + "H" + x1 + "V" + bas + "Z" }, groupe);
        el("path", { class: cl + " sa-chart__bar-side", d: "M" + x1 + "," + bas + "V" + haut + "L" + (x1 + p) + "," + (haut - p) + "V" + (bas - p) + "Z" }, groupe);
        if (dessus !== false) {
          el("path", { class: cl + " sa-chart__bar-top", d: "M" + x0 + "," + haut + "L" + (x0 + p) + "," + (haut - p) + "H" + (x1 + p) + "L" + x1 + "," + haut + "Z" }, groupe);
        }
        return haut;
      }

      if (deuxSeries) {
        var v2 = point.valeur2 || 0;
        dessinerBarre(v2, 0, "sa-chart__bar--2", point.valeur <= 0);
        dessinerBarre(point.valeur, v2, "sa-chart__bar--1");
      } else {
        var hautUnique = dessinerBarre(point.valeur, 0, "sa-chart__bar--1");
        // Étiquettes sélectives : la dernière période et le maximum
        if (hautUnique !== null && (i === points.length - 1 || i === indexMax)) {
          var etiquette = el("text", { x: cx, y: hautUnique - 10, class: "sa-chart__value", "text-anchor": "middle" }, groupe);
          etiquette.textContent = formaterAxe(point.valeur);
        }
      }
      if (!unSurDeux || i % 2 === (points.length - 1) % 2) {
        var lib = el("text", { x: cx, y: hauteur - 8, class: "sa-chart__tick", "text-anchor": "middle" }, svg);
        lib.textContent = point.libelle;
      }
      brancher(groupe, point, unite, bulle, series);
    });
    zone.appendChild(svg);
  }

  /* --- Barres classées (HTML) --------------------------------------------- */
  function barres(figure, zone, points, unite) {
    var max = Math.max.apply(null, points.map(function (p) { return p.valeur; })) || 1;
    var moyenne = points.reduce(function (s, p) { return s + p.valeur; }, 0) / (points.length || 1);
    var liste = div("sa-chart__bars", zone);
    var bulle = infobulle(figure);
    points.forEach(function (point) {
      var ligne = div("sa-chart__row", liste);
      div("sa-chart__label", ligne, point.libelle);
      var piste = div("sa-chart__track", ligne);
      var barre = div("sa-chart__hbar" + (point.ton ? " sa-chart__hbar--" + point.ton : ""), piste);
      barre.style.setProperty("--value", (point.valeur / max * 100) + "%");
      if (points.length > 1) {
        var repere = div("sa-chart__target", piste);
        repere.style.setProperty("--target", (moyenne / max * 100) + "%");
      }
      div("sa-chart__num", ligne, formater(point.valeur, unite));
      brancher(ligne, point, unite, bulle, null);
    });
    if (points.length > 1) {
      div("sa-chart__note", zone, "Trait vertical : moyenne (" + formater(Math.round(moyenne * 10) / 10, unite) + ")");
    }
  }

  /* --- Barre segmentée + légende (HTML) ----------------------------------- */
  function segments(figure, zone, points, unite) {
    var total = points.reduce(function (s, p) { return s + p.valeur; }, 0) || 1;
    var barre = div("sa-chart__stack", zone);
    var legende = document.createElement("ul");
    legende.className = "sa-chart__legend sa-chart__legend--rows";
    zone.appendChild(legende);
    var bulle = infobulle(figure);
    points.forEach(function (point) {
      var part = Math.round(point.valeur / total * 100);
      var classe = point.ton ? " sa-chart__seg--" + point.ton : "";
      if (point.valeur > 0) {
        var seg = div("sa-chart__seg" + classe, barre);
        seg.style.setProperty("--value", String(point.valeur));
        brancher(seg, point, unite, bulle, null);
      }
      var item = document.createElement("li");
      div("sa-chart__swatch" + classe, item);
      div("sa-chart__legend-label", item, point.libelle);
      div("sa-chart__legend-part", item, part + " %");
      div("sa-chart__legend-value", item, formater(point.valeur, unite));
      legende.appendChild(item);
    });
  }

  /* --- Légende chiffrée des colonnes à deux séries ------------------------ */
  function majLegendeSeries(figure, points, unite, vide) {
    var legende = figure.querySelector("[data-chart-legend]");
    var cles = figure.querySelector("[data-chart-keys]");
    if (!legende) return;
    if (vide || !figure.dataset.deuxSeries) {
      legende.hidden = true;
      if (cles) cles.hidden = true;
      return;
    }
    // Légende à points sous le tracé (nom des séries)
    if (cles) {
      cles.textContent = "";
      ["1", "2"].forEach(function (nom) {
        var cle = document.createElement("li");
        div("sa-chart__swatch sa-chart__swatch--" + nom, cle);
        div("sa-chart__legend-label", cle, figure.dataset["serie" + nom] || "Série " + nom);
        cles.appendChild(cle);
      });
      cles.hidden = false;
    }
    var total1 = points.reduce(function (s, p) { return s + p.valeur; }, 0);
    var total2 = points.reduce(function (s, p) { return s + (p.valeur2 || 0); }, 0);
    legende.textContent = "";
    [
      { nom: "1", libelle: figure.dataset.serie1 || "Série 1", total: total1 },
      { nom: "2", libelle: figure.dataset.serie2 || "Série 2", total: total2 }
    ].forEach(function (serie) {
      var item = document.createElement("li");
      if (!cles) div("sa-chart__swatch sa-chart__swatch--" + serie.nom, item);
      div("sa-chart__legend-label", item, serie.libelle);
      div("sa-chart__legend-value", item, formater(serie.total, unite));
      legende.appendChild(item);
    });
    // Période la plus forte (total des deux séries), comme le « mois le plus chargé »
    var pic = points.reduce(function (a, p) {
      return p.valeur + (p.valeur2 || 0) > a.valeur + (a.valeur2 || 0) ? p : a;
    }, points[0]);
    var itemPic = document.createElement("li");
    itemPic.className = "sa-chart__legend-peak";
    div("sa-chart__legend-label", itemPic, "Période la plus forte");
    div("sa-chart__legend-value", itemPic, pic.libelle);
    legende.appendChild(itemPic);
    legende.hidden = false;
  }

  var DESSINS = { colonnes: colonnes, barres: barres, segments: segments };

  function dessiner(figure) {
    var zone = figure.querySelector("[data-chart-plot]");
    var dessin = DESSINS[figure.dataset.chart];
    if (!zone || !dessin) return;
    var points = lireDonnees(figure);
    var unite = figure.dataset.unite || "";
    zone.textContent = "";
    var vide = !points.length || points.every(function (p) {
      return p.valeur === 0 && (p.valeur2 || 0) === 0;
    });
    figure.querySelector("[data-chart-empty]").hidden = !vide;
    // Zone visible avant de mesurer sa largeur (le SVG est tracé à la taille réelle)
    zone.hidden = vide;
    majLegendeSeries(figure, points, unite, vide);
    if (!vide) dessin(figure, zone, points, unite);
    if (!figure.dataset.pret) {
      // Graphique dessiné : le tableau reste disponible pour les lecteurs d'écran
      figure.dataset.pret = "1";
      var donnees = figure.querySelector("[data-chart-data]");
      if (donnees && "open" in donnees) donnees.open = false;
    }
  }

  /* --- Sparklines des chiffres clés --------------------------------------- */
  function dessinerSparklines() {
    document.querySelectorAll("svg.sa-spark[data-spark]").forEach(function (svg) {
      if (svg.dataset.pret) return;
      var valeurs = (svg.dataset.spark || "").split(",")
        .map(function (v) { return parseFloat(v); })
        .filter(function (v) { return !isNaN(v); });
      if (!valeurs.length) return;
      var largeur = 96, hauteur = 32, pad = 3;
      var max = Math.max.apply(null, valeurs);
      var min = Math.min.apply(null, valeurs);
      var pas = valeurs.length > 1 ? (largeur - pad * 2) / (valeurs.length - 1) : 0;
      var y = function (v) {
        if (max === min) return max === 0 ? hauteur - pad : hauteur / 2;
        return pad + (hauteur - pad * 2) * (1 - (v - min) / (max - min));
      };
      svg.setAttribute("viewBox", "0 0 " + largeur + " " + hauteur);
      var points = valeurs.map(function (v, i) {
        return (pad + pas * i).toFixed(1) + "," + y(v).toFixed(1);
      });
      var ligne = document.createElementNS(NS, "polyline");
      ligne.setAttribute("points", points.join(" "));
      ligne.setAttribute("class", "sa-spark__line");
      svg.appendChild(ligne);
      var dernier = document.createElementNS(NS, "circle");
      dernier.setAttribute("cx", (pad + pas * (valeurs.length - 1)).toFixed(1));
      dernier.setAttribute("cy", y(valeurs[valeurs.length - 1]).toFixed(1));
      dernier.setAttribute("r", "2.25");
      dernier.setAttribute("class", "sa-spark__dot");
      svg.appendChild(dernier);
      svg.dataset.pret = "1";
    });
  }

  function demarrer() {
    var figures = document.querySelectorAll(".sa-chart[data-chart]");
    figures.forEach(dessiner);
    dessinerSparklines();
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
