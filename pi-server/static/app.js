// TAD-CAM : page des spectateurs.
// Liste : vignettes rafraîchies toutes les 5 s (économise le Wi-Fi).
// Vue d'une cible : image rafraîchie dès qu'une nouvelle est disponible (~1/s).
(function () {
  "use strict";

  var LISTE_MS = 5000;
  var VUE_MS = 1000;

  var cams = [];
  var courant = null;        // id de la caméra affichée, ou null pour la liste
  var seqAffiche = {};       // id -> seq de l'image affichée
  var chargement = false;
  var minuterie = null;

  var $ = function (id) { return document.getElementById(id); };

  function imgUrl(c) { return "/img/" + encodeURIComponent(c.id) + ".jpg?s=" + c.seq; }

  // Remplace l'image seulement quand la nouvelle est chargée : pas de clignotement.
  function changerImage(img, url, fini) {
    var tmp = new Image();
    tmp.onload = function () { img.src = url; if (fini) fini(); };
    tmp.onerror = function () { if (fini) fini(); };
    tmp.src = url;
  }

  function dessinerListe() {
    var grille = $("grille");
    $("vide").classList.toggle("hidden", cams.length > 0);
    var vus = {};
    cams.forEach(function (c, i) {
      vus[c.id] = true;
      var carte = grille.querySelector('[data-id="' + c.id + '"]');
      if (!carte) {
        carte = document.createElement("button");
        carte.className = "carte";
        carte.dataset.id = c.id;
        carte.innerHTML = '<div class="mini"><img alt=""></div>' +
          '<div class="nom"><span class="pastille"></span><span class="texte"></span></div>';
        carte.addEventListener("click", function () { ouvrir(c.id); });
      }
      if (grille.children[i] !== carte) grille.insertBefore(carte, grille.children[i] || null);
      carte.querySelector(".texte").textContent = c.nom;
      carte.classList.toggle("hors", !c.en_ligne);
      var img = carte.querySelector("img");
      img.alt = c.nom;
      if (c.seq > 0 && seqAffiche["l" + c.id] !== c.seq) {
        seqAffiche["l" + c.id] = c.seq;
        changerImage(img, imgUrl(c));
      }
    });
    Array.prototype.slice.call(grille.children).forEach(function (el) {
      if (!vus[el.dataset.id]) el.remove();
    });
  }

  function dessinerVue() {
    var c = cams.filter(function (x) { return x.id === courant; })[0];
    if (!c) {
      $("vue-nom").textContent = "Caméra introuvable";
      $("vue-etat").classList.remove("hidden");
      return;
    }
    $("vue-nom").textContent = c.nom;
    document.title = c.nom + " - TAD-CAM";
    $("vue-etat").classList.toggle("hidden", c.en_ligne);
    var img = $("vue-img");
    img.alt = c.nom;
    if (c.seq > 0 && seqAffiche[c.id] !== c.seq && !chargement) {
      chargement = true;
      seqAffiche[c.id] = c.seq;
      changerImage(img, imgUrl(c), function () { chargement = false; });
    }
  }

  function rafraichir() {
    clearTimeout(minuterie);
    fetch("/api/cameras", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        cams = d.cameras || [];
        $("titre").textContent = d.titre || "TAD-CAM";
        if (courant) dessinerVue(); else dessinerListe();
      })
      .catch(function () { /* réseau momentanément coupé : on réessaie */ })
      .then(function () {
        if (document.hidden) return; // onglet caché : on arrête, reprise au retour
        minuterie = setTimeout(rafraichir, courant ? VUE_MS : LISTE_MS);
      });
  }

  function lireAdresse() {
    var m = location.hash.match(/^#cible=([A-Za-z0-9_-]+)$/);
    courant = m ? m[1] : null;
    $("liste").classList.toggle("hidden", !!courant);
    $("vue").classList.toggle("hidden", !courant);
    $("retour").classList.toggle("hidden", !courant);
    if (!courant) {
      document.title = "TAD-CAM";
      $("vue-img").removeAttribute("src");
      seqAffiche = {};
    }
    rafraichir();
  }

  function ouvrir(id) { location.hash = "cible=" + id; window.scrollTo(0, 0); }

  $("retour").addEventListener("click", function () { location.hash = ""; });
  window.addEventListener("hashchange", lireAdresse);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) rafraichir(); });
  lireAdresse();
})();
