(function () {
  const button = document.getElementById("copy-ticket");
  button.addEventListener("click", () => {
    navigator.clipboard.writeText(button.dataset.code).then(() => {
      document.getElementById("copy-message").textContent = "Ticket ID copied";
    });
  });
  const code = button.dataset.code;
  const recent = JSON.parse(localStorage.getItem("civicfix_recent") || "[]");
  const updated = [code].concat(recent.filter(c => c !== code)).slice(0,5);
  localStorage.setItem("civicfix_recent", JSON.stringify(updated));
})();
