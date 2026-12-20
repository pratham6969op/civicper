(function () {
  const categoryData = JSON.parse(document.getElementById("category-data").textContent);
  const form = document.getElementById("report-form");
  function showStep(step) {
    document.querySelectorAll(".report-step").forEach(el => el.classList.toggle("active", el.dataset.step === String(step)));
    document.querySelectorAll("[data-step-indicator]").forEach(el => el.classList.toggle("active", Number(el.dataset.stepIndicator) <= Number(step)));
    window.scrollTo({top: 0, behavior: "smooth"});
  }
  document.querySelectorAll("[data-next]").forEach(button => button.addEventListener("click", () => {
    if (button.dataset.next === "3") {
      if (!document.getElementById("category").value) { alert("Please choose a category."); return; }
      if (!document.getElementById("sub_issue").value) { alert("Please choose a sub-issue."); return; }
    }
    showStep(button.dataset.next);
  }));
  document.querySelectorAll("[data-back]").forEach(button => button.addEventListener("click", () => showStep(button.dataset.back)));

  function selectSubIssue(name) {
    document.getElementById("sub_issue").value = name;
    document.querySelectorAll("#sub-issues button").forEach(b => b.classList.toggle("selected", b.textContent.trim() === name));
  }
  document.querySelectorAll(".category-card").forEach(card => card.addEventListener("click", () => {
    const name = card.dataset.category;
    document.querySelectorAll(".category-card").forEach(c => c.classList.remove("selected"));
    card.classList.add("selected");
    document.getElementById("category").value = name;
    const list = document.getElementById("sub-issues");
    list.innerHTML = "";
    categoryData[name].sub_issues.forEach(item => {
      const button = document.createElement("button");
      button.type = "button"; button.textContent = item[0];
      button.addEventListener("click", () => selectSubIssue(item[0]));
      list.appendChild(button);
    });
    document.getElementById("sub_issue").value = "";
  }));

  const photoInput = document.getElementById("photo-input");
  const videoInput = document.getElementById("video-input");
  const preview = document.getElementById("media-preview");
  photoInput.addEventListener("change", async () => {
    const file = photoInput.files[0];
    if (!file) return;
    const compressed = await compressImage(file);
    if (window.DataTransfer) {
      const dt = new DataTransfer();
      dt.items.add(compressed);
      photoInput.files = dt.files;
    }
    preview.innerHTML = "";
    const img = document.createElement("img"); img.src = URL.createObjectURL(compressed); preview.appendChild(img);
    setTimeout(() => showStep(2), 450);
  });
  videoInput.addEventListener("change", () => {
    const file = videoInput.files[0];
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) {
      videoInput.value = "";
      preview.innerHTML = '<div class="alert error">Video too large, please upload a photo or a shorter clip</div>';
      return;
    }
    preview.innerHTML = "";
    const video = document.createElement("video");
    video.src = URL.createObjectURL(file);
    video.controls = true;
    preview.appendChild(video);
    setTimeout(() => showStep(2), 450);
  });
  form.addEventListener("submit", () => {
    const submit = document.getElementById("submit-report");
    submit.disabled = true;
    submit.textContent = "Publishing report...";
  });
  function compressImage(file) {
    return new Promise(resolve => {
      const image = new Image();
      image.onload = () => {
        const scale = Math.min(1, 1280 / image.width);
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(image.width * scale); canvas.height = Math.round(image.height * scale);
        canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(blob => resolve(new File([blob], "photo.jpg", {type:"image/jpeg"})), "image/jpeg", 0.7);
      };
      image.src = URL.createObjectURL(file);
    });
  }

  let map, marker;
  function initMap() {
    map = L.map("map").setView([18.5204,73.8567], 12);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {attribution:"&copy; OpenStreetMap"}).addTo(map);
  }
  initMap();
  function setLocation(lat, lon) {
    document.getElementById("latitude").value = lat;
    document.getElementById("longitude").value = lon;
    if (marker) marker.setLatLng([lat,lon]); else marker = L.marker([lat,lon], {draggable:true}).addTo(map);
    map.setView([lat,lon], 16);
    marker.off("dragend").on("dragend", e => {
      const p = e.target.getLatLng(); setLocation(p.lat,p.lng);
    });
  }
  document.getElementById("location-button").addEventListener("click", () => {
    const message = document.getElementById("location-message");
    if (!navigator.geolocation) { message.textContent = "Location is unavailable. Tap or drag the map pin."; return; }
    navigator.geolocation.getCurrentPosition(pos => {
      setLocation(pos.coords.latitude,pos.coords.longitude);
      reverseGeocode(pos.coords.latitude,pos.coords.longitude);
    }, () => { message.textContent = "Permission denied. Tap the map or drag the pin."; }, {enableHighAccuracy:true});
  });
  map.on("click", e => { setLocation(e.latlng.lat,e.latlng.lng); reverseGeocode(e.latlng.lat,e.latlng.lng); });
  function reverseGeocode(lat,lon) {
    fetch(`https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${lat}&lon=${lon}`)
      .then(r => r.json()).then(d => { if(d.display_name) document.getElementById("address").value=d.display_name; })
      .catch(() => { document.getElementById("location-message").textContent="Could not find an address. Enter it manually."; });
  }
})();
