/* Safe DOM rendering for live ticket tracker + reliable mini map */
(function () {
  const searchForm = document.getElementById("track-search-form");
  const codeInput = document.getElementById("track-code");
  if (searchForm && codeInput) {
    searchForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const val = codeInput.value.trim().toUpperCase();
      if (val) window.location.href = `/track/${encodeURIComponent(val)}`;
    });
  }

  const recentList = document.getElementById("recent-list");
  if (recentList) {
    try {
      const recent = JSON.parse(localStorage.getItem("civicfix_recent") || "[]");
      if (recent.length) {
        recentList.innerHTML = "";
        const wrap = document.createElement("div");
        wrap.className = "recent-chips";
        recent.forEach((c) => {
          const a = document.createElement("a");
          a.className = "recent-chip";
          a.href = `/track/${encodeURIComponent(c)}`;
          a.textContent = c;
          wrap.appendChild(a);
        });
        recentList.appendChild(wrap);
      }
    } catch (_) {}
  }

  const container = document.getElementById("track-data");
  if (!container) return;

  const mapEl = document.getElementById("track-map");
  if (mapEl && container.dataset.lat && container.dataset.lon && window.L) {
    const lat = parseFloat(container.dataset.lat);
    const lon = parseFloat(container.dataset.lon);
    if (!Number.isNaN(lat) && !Number.isNaN(lon)) {
      const map = L.map(mapEl).setView([lat, lon], 16);
      CivicFix.attachReliableTiles(map);
      L.marker([lat, lon]).addTo(map);
      CivicFix.keepMapSized(map, mapEl);
    }
  }

  const code = container.dataset.code;
  const steps = [
    { key: "Reported", label: CivicFix.t("status_Reported", "Reported") },
    { key: "Inspection Dispatched", label: CivicFix.t("status_Inspection Dispatched", "Inspecting") },
    { key: "Verified", label: CivicFix.t("status_Verified", "Verified") },
    { key: "Resources Assigned", label: CivicFix.t("status_Resources Assigned", "Assigned") },
    { key: "Work In Progress", label: CivicFix.t("status_Work In Progress", "Working") },
    { key: "Completed", label: CivicFix.t("status_Completed", "Completed") },
  ];

  function renderStepper(status) {
    const stepper = document.getElementById("status-stepper");
    if (!stepper) return;
    stepper.innerHTML = "";
    const activeIdx = steps.findIndex((s) => s.key === status);
    steps.forEach((s, idx) => {
      const node = document.createElement("div");
      node.className = "step-node";
      if (idx < activeIdx || (status === "Completed" && idx === activeIdx)) {
        node.classList.add("is-done");
      } else if (idx === activeIdx) {
        node.classList.add("is-current");
      }
      const circle = document.createElement("span");
      circle.className = "step-circle";
      circle.textContent = idx < activeIdx || status === "Completed" ? "✓" : String(idx + 1);
      const label = document.createElement("span");
      label.className = "step-label";
      label.textContent = s.label;
      node.appendChild(circle);
      node.appendChild(label);
      stepper.appendChild(node);
    });
  }

  function renderTimeline(events) {
    const timeline = document.getElementById("timeline");
    if (!timeline) return;
    timeline.innerHTML = "";
    if (!events || !events.length) {
      const p = document.createElement("p");
      p.className = "muted small";
      p.textContent = CivicFix.t("js_no_updates", "No updates recorded yet.");
      timeline.appendChild(p);
      return;
    }
    events.slice().reverse().forEach((e) => {
      const item = document.createElement("article");
      item.className = "timeline-item";
      const title = document.createElement("strong");
      title.textContent = CivicFix.t(`status_${e.status}`, e.status);
      const meta = document.createElement("time");
      meta.textContent = `${new Date(e.created_at).toLocaleString()} · ${e.actor}`;
      item.appendChild(title);
      item.appendChild(meta);
      if (e.note) {
        const note = document.createElement("p");
        note.textContent = e.note;
        item.appendChild(note);
      }
      timeline.appendChild(item);
    });
  }

  function refresh(showFeedback) {
    fetch(`/api/incidents/${encodeURIComponent(code)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data) return;
        renderStepper(data.status);
        renderTimeline(data.timeline);
        if (showFeedback && window.CivicFix) CivicFix.showToast(CivicFix.t("js_status_updated", "Status updated"));
      })
      .catch(() => {});
  }

  const refreshBtn = document.getElementById("manual-refresh");
  if (refreshBtn) refreshBtn.addEventListener("click", () => refresh(true));

  refresh(false);
  setInterval(() => refresh(false), 30000);
})();
