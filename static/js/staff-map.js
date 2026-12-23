/* Reliable staff operations map with XSS-safe popups */
(function () {
  const el = document.getElementById("staff-map");
  if (!el || !window.L) return;

  const map = L.map(el).setView([18.5204, 73.8567], 11);
  CivicFix.attachReliableTiles(map);
  const refresh = CivicFix.keepMapSized(map, el);

  const colors = {
    critical: "#c81e1e",
    high: "#d45d0f",
    medium: "#a16207",
    low: "#0b6e5c",
  };

  fetch("/staff/api/incidents")
    .then((r) => (r.ok ? r.json() : []))
    .then((items) => {
      const bounds = [];
      items.forEach((i) => {
        if (i.latitude == null || i.longitude == null) return;
        const color = colors[i.tier] || "#0b6e5c";
        const marker = L.circleMarker([i.latitude, i.longitude], {
          radius: 9,
          color: "#ffffff",
          weight: 2,
          fillColor: color,
          fillOpacity: 0.92,
        }).addTo(map);

        const popup = document.createElement("div");
        const codeEl = document.createElement("strong");
        codeEl.textContent = i.code;
        const issueEl = document.createElement("div");
        issueEl.textContent = i.sub_issue;
        const statusEl = document.createElement("div");
        statusEl.style.fontSize = "12px";
        statusEl.style.opacity = "0.75";
        statusEl.textContent = `${i.tier.toUpperCase()} · ${i.status}`;
        const link = document.createElement("a");
        link.href = i.url;
        link.textContent = "Open incident →";
        link.style.display = "inline-block";
        link.style.marginTop = "6px";
        link.style.fontWeight = "700";

        popup.appendChild(codeEl);
        popup.appendChild(issueEl);
        popup.appendChild(statusEl);
        popup.appendChild(link);
        marker.bindPopup(popup);

        bounds.push([i.latitude, i.longitude]);
      });
      if (bounds.length) {
        map.fitBounds(bounds, { padding: [28, 28], maxZoom: 15 });
      }
      refresh();
    })
    .catch(() => {});
})();
