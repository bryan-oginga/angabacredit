/* Country / currency picker (header flag) and local pricing.
   Market data comes from home/markets.py via the #lp-markets JSON script.
   First visit: guess the country from the device timezone, save it in the
   lp_country cookie (the server reads it on the next page), swap prices.
   Countries we don't list fall back to USD ("XX"). */
(function () {
  "use strict";
  var dataEl = document.getElementById("lp-markets");
  if (!dataEl) return;
  var MARKETS;
  try { MARKETS = JSON.parse(dataEl.textContent); } catch (e) { return; }
  // No market data (e.g. the context processor isn't installed): leave the
  // server-rendered prices and flag exactly as they are.
  if (!MARKETS || typeof MARKETS !== "object" || !MARKETS.XX || !MARKETS.KE) return;

  var COOKIE = "lp_country";
  var FALLBACK = "XX";
  var TZ = {
    "Africa/Nairobi": "KE", "Africa/Kampala": "UG", "Africa/Dar_es_Salaam": "TZ",
    "Africa/Kigali": "RW", "Africa/Addis_Ababa": "ET", "Africa/Lagos": "NG",
    "Africa/Accra": "GH", "Africa/Douala": "CM", "Africa/Lusaka": "ZM",
    "Africa/Blantyre": "MW", "Africa/Johannesburg": "ZA", "Africa/Gaborone": "BW",
    "Africa/Windhoek": "NA", "Europe/London": "GB", "Europe/Belfast": "GB",
    "Europe/Dublin": "IE", "Europe/Berlin": "DE", "Europe/Busingen": "DE",
    "Europe/Paris": "FR", "Europe/Amsterdam": "NL", "Europe/Brussels": "BE",
    "Europe/Madrid": "ES", "Africa/Ceuta": "ES", "Atlantic/Canary": "ES",
    "Europe/Rome": "IT"
  };

  function readCookie() {
    var m = document.cookie.match(/(?:^|;\s*)lp_country=([A-Za-z]{2})/);
    return m ? m[1].toUpperCase() : null;
  }

  function saveCookie(code) {
    try {
      document.cookie = COOKIE + "=" + code + ";path=/;max-age=31536000;SameSite=Lax" +
        (location.protocol === "https:" ? ";Secure" : "");
    } catch (e) { /* cookies blocked: prices still switch for this page */ }
  }

  function detect() {
    try {
      var tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (tz && TZ[tz] && MARKETS[TZ[tz]]) return TZ[tz];
    } catch (e) { /* old browser */ }
    return FALLBACK;
  }

  function apply(code) {
    var m = MARKETS[code] || MARKETS[FALLBACK];
    document.querySelectorAll("[data-lp-price]").forEach(function (el) {
      var val = m[el.getAttribute("data-lp-price")] || "";
      el.textContent = val;
      el.hidden = !val;
    });
    document.querySelectorAll("[data-lp-country]").forEach(function (picker) {
      var opt = picker.querySelector('[data-lp-set="' + m.code + '"]');
      var flag = picker.querySelector(".lp-country__btn .lp-country__flag");
      if (opt && flag) flag.innerHTML = opt.querySelector(".lp-country__flag").innerHTML;
      var cur = picker.querySelector(".lp-country__btn .lp-country__code");
      if (cur) cur.textContent = m.currency;
      var btn = picker.querySelector(".lp-country__btn");
      if (btn) btn.setAttribute("aria-label", "Country: " + m.name + " (" + m.currency + "). Change country");
      picker.querySelectorAll("[data-lp-set]").forEach(function (o) {
        o.setAttribute("aria-checked", o === opt ? "true" : "false");
      });
    });
  }

  function close(picker) {
    picker.classList.remove("is-open");
    var btn = picker.querySelector(".lp-country__btn");
    if (btn) btn.setAttribute("aria-expanded", "false");
  }

  function closeAll(except) {
    document.querySelectorAll("[data-lp-country].is-open").forEach(function (p) {
      if (p !== except) close(p);
    });
  }

  document.querySelectorAll("[data-lp-country]").forEach(function (picker) {
    var btn = picker.querySelector(".lp-country__btn");
    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      var open = !picker.classList.contains("is-open");
      closeAll(picker);
      picker.classList.toggle("is-open", open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
    picker.querySelectorAll("[data-lp-set]").forEach(function (opt) {
      opt.addEventListener("click", function () {
        var code = opt.getAttribute("data-lp-set");
        saveCookie(code);
        apply(code);
        close(picker);
        btn.focus();
      });
    });
  });
  document.addEventListener("click", function (e) {
    if (!e.target.closest || !e.target.closest("[data-lp-country]")) closeAll(null);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") closeAll(null);
  });

  var code = readCookie();
  if (!code || !MARKETS[code]) {
    code = detect();
    saveCookie(code);
  }
  apply(code);
})();
