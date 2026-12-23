/* Reliable mini-map for staff incident detail */
(function () {
  const el = document.getElementById("incident-map");
  if (!el || !window.L) return;
  const lat = parseFloat(el.dataset.lat);
  const lon = parseFloat(el.dataset.lon);
  if (Number.isNaN(lat) || Number.isNaN(lon)) return;

  const map = L.map(el).setView([lat, lon], 16);
  CivicFix.attachReliableTiles(map);
  L.marker([lat, lon]).addTo(map);
  CivicFix.keepMapSized(map, el);
})();
