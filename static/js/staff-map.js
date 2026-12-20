(function () {
  const map = L.map("staff-map").setView([18.5204,73.8567],11);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"&copy; OpenStreetMap"}).addTo(map);
  const colors = {critical:"#c62828",high:"#e76f00",medium:"#b7791f",low:"#27804a"};
  fetch("/staff/api/incidents").then(r=>r.json()).then(items=>{
    const bounds=[];
    items.forEach(i=>{
      if(!i.latitude || !i.longitude) return;
      const marker=L.circleMarker([i.latitude,i.longitude],{radius:8,color:colors[i.tier],fillColor:colors[i.tier],fillOpacity:.9}).addTo(map);
      marker.bindPopup(`<strong>${i.code}</strong><br>${i.sub_issue}<br>${i.status}<br><a href="${i.url}">Open incident</a>`);
      bounds.push([i.latitude,i.longitude]);
    });
    if(bounds.length) map.fitBounds(bounds,{padding:[20,20]});
  });
})();
