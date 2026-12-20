(function () {
  const container = document.getElementById("track-data");
  const recentList = document.getElementById("recent-list");
  if (recentList) {
    const recent = JSON.parse(localStorage.getItem("civicfix_recent") || "[]");
    if (recent.length) recentList.innerHTML = recent.map(code => `<a href="/track/${encodeURIComponent(code)}">${code}</a>`).join("<br>");
  }
  if (!container) return;
  const code = container.dataset.code;
  const steps = ["Reported","Verified","Resources Assigned","Work In Progress","Completed"];
  function render(data) {
    const stepIndex = steps.indexOf(data.status);
    document.getElementById("status-stepper").innerHTML = steps.map((step,i) =>
      `<span class="${i <= stepIndex ? "done" : ""}">${step}</span>`).join("");
    document.getElementById("timeline").innerHTML = data.timeline.map(e =>
      `<article><strong>${e.status}</strong><span>${new Date(e.created_at).toLocaleString()} · ${e.actor}</span>${e.note ? `<p>${e.note}</p>` : ""}</article>`).join("");
  }
  function refresh() {
    fetch(`/api/incidents/${encodeURIComponent(code)}`).then(r => r.ok ? r.json() : null).then(data => { if(data) render(data); });
  }
  refresh();
  setInterval(refresh,30000);
})();
