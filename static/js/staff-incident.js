(function () {
  const element=document.getElementById("incident-map");
  if(!element) return;
  const map=L.map("incident-map").setView([element.dataset.lat,element.dataset.lon],16);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"&copy; OpenStreetMap"}).addTo(map);
  L.marker([element.dataset.lat,element.dataset.lon]).addTo(map);
})();
