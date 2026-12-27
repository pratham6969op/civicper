(function () {
  const button = document.getElementById("copy-ticket");
  if (!button) return;
  const code = button.dataset.code;
  const msg = document.getElementById("copy-message");

  button.addEventListener("click", () => {
    const done = () => {
      if (msg) msg.textContent = msg.dataset.copied || "Copied to clipboard";
      if (window.CivicFix) CivicFix.showToast(`${CivicFix.t("js_copied", "Copied")} ${code}`);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(code).then(done).catch(done);
    } else {
      const ta = document.createElement("textarea");
      ta.value = code;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch (_) {}
      ta.remove();
      done();
    }
  });

  try {
    const recent = JSON.parse(localStorage.getItem("civicfix_recent") || "[]");
    const updated = [code].concat(recent.filter((c) => c !== code)).slice(0, 6);
    localStorage.setItem("civicfix_recent", JSON.stringify(updated));
  } catch (_) {}
})();
