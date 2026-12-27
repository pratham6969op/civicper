/* CivicFix mobile-first 4-step reporter wizard */
(function () {
  const categoryData = JSON.parse(document.getElementById("category-data").textContent);
  const escalationWords = JSON.parse(document.getElementById("escalation-words").textContent);

  const form = document.getElementById("report-form");
  const steps = Array.from(document.querySelectorAll(".report-step"));
  const pills = Array.from(document.querySelectorAll(".wizard-pill"));
  const progressFill = document.getElementById("wizard-progress-fill");
  const stepTitle = document.getElementById("wizard-step-title");
  const stepCount = document.getElementById("wizard-step-count");
  const dockBack = document.getElementById("dock-back");
  const dockNext = document.getElementById("dock-next");
  const dockSubmit = document.getElementById("dock-submit");

  const catInput = document.getElementById("category");
  const subInput = document.getElementById("sub_issue");
  const subPanel = document.getElementById("sub-issue-panel");
  const subList = document.getElementById("sub-issues");
  const clearSubBtn = document.getElementById("clear-sub-issue");

  const photoInput = document.getElementById("photo-input");
  const cameraInput = document.getElementById("camera-input");
  const galleryInput = document.getElementById("gallery-input");
  const videoInput = document.getElementById("video-input");
  const preview = document.getElementById("media-preview");

  const latInput = document.getElementById("latitude");
  const lonInput = document.getElementById("longitude");
  const addressInput = document.getElementById("address");
  const locMsg = document.getElementById("location-message");
  const locBtn = document.getElementById("location-button");
  const locBtnLabel = document.getElementById("location-btn-label");
  const dupPanel = document.getElementById("duplicate-panel");
  const dupList = document.getElementById("duplicate-list");
  const dupContinueBtn = document.getElementById("dup-continue-btn");
  let dupDismissedKey = null;
  let dupChecking = false;

  const descInput = document.getElementById("description");
  const descCount = document.getElementById("desc-count");
  const urgentHint = document.getElementById("urgent-hint");
  const phoneInput = document.getElementById("reporter_phone");

  const tr = (k, fb) => (window.CivicFix ? CivicFix.t(k, fb) : fb || k);
  const STEP_TITLES = {
    1: tr("step1_title", "Add photo or video"),
    2: tr("step2_title", "Choose a category"),
    3: tr("step3_title", "Pin the location"),
    4: tr("step4_title", "Describe the problem"),
  };

  let currentStep = 1;
  let mediaLabel = tr("rc_none", "None added");
  let mediaThumbUrl = null;
  let map = null;
  let marker = null;
  let refreshMapSize = null;

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(0) + " KB";
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  }

  function updateDock() {
    dockBack.hidden = currentStep === 1;
    dockSubmit.hidden = currentStep !== 4;
    dockNext.hidden = currentStep === 4;
    if (currentStep === 1) {
      const hasMedia = (photoInput.files && photoInput.files.length) || (videoInput.files && videoInput.files.length);
      dockNext.textContent = hasMedia ? tr("dock_continue", "Continue") : tr("dock_skip_continue", "Skip & Continue");
    } else if (currentStep === 2) {
      dockNext.textContent = tr("dock_continue", "Continue");
    } else if (currentStep === 3) {
      dockNext.textContent = tr("dock_continue_details", "Continue to details");
    }
  }

  function updateReviewSummary() {
    document.getElementById("rc-media-text").textContent = mediaLabel;
    const rcMediaIcon = document.getElementById("rc-media-icon");
    if (mediaThumbUrl) {
      rcMediaIcon.innerHTML = "";
      const img = document.createElement("img");
      img.src = mediaThumbUrl;
      img.alt = "Attached";
      img.style.width = "100%";
      img.style.height = "100%";
      img.style.objectFit = "cover";
      img.style.borderRadius = "8px";
      rcMediaIcon.appendChild(img);
    }
    const cat = catInput.value;
    const sub = subInput.value;
    const catDisp = cat ? tr(`cat_${cat}`, cat) : "";
    const subDisp = sub ? tr(`sub_${sub.toLowerCase()}`, sub) : "";
    document.getElementById("rc-cat-text").textContent = cat ? (sub ? `${catDisp} · ${subDisp}` : catDisp) : tr("rc_not_selected", "Not selected");
    document.getElementById("rc-loc-text").textContent = addressInput.value.trim() || (latInput.value ? tr("js_pinned_on_map", "Pinned on map") : tr("rc_not_pinned", "Not pinned"));
  }

  function showStep(n) {
    const target = Math.max(1, Math.min(4, Number(n)));
    currentStep = target;
    steps.forEach((s) => s.classList.toggle("is-active", Number(s.dataset.step) === target));
    pills.forEach((p) => {
      const idx = Number(p.dataset.goto);
      p.classList.toggle("is-active", idx === target);
      p.classList.toggle("is-done", idx < target);
    });
    progressFill.style.width = `${target * 25}%`;
    stepTitle.textContent = STEP_TITLES[target];
    stepCount.textContent = tr("js_step_of", "Step {n} of 4").replace("{n}", String(target));
    updateDock();
    if (target === 3) ensureMap();
    if (target === 4) updateReviewSummary();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function validateStep(step) {
    if (step === 2 && !catInput.value) {
      CivicFix.showToast(tr("js_choose_category", "Please choose a category first"));
      return false;
    }
    if (step === 3 && !addressInput.value.trim()) {
      CivicFix.showToast(tr("js_add_location", "Pin the map or enter an address"));
      addressInput.focus();
      return false;
    }
    return true;
  }

  function getDupKey() {
    return `${catInput.value}|${latInput.value}|${lonInput.value}`;
  }

  function renderDuplicateMatches(matches) {
    if (!dupPanel || !dupList) return;
    dupList.innerHTML = "";
    const csrf = dupPanel.dataset.csrf || "";
    matches.forEach((m) => {
      const card = document.createElement("div");
      card.className = "dup-card";

      const info = document.createElement("div");
      const top = document.createElement("div");
      top.className = "dup-card-top";
      const codeBadge = document.createElement("span");
      codeBadge.className = "ticket-chip";
      codeBadge.textContent = m.code;
      const statusBadge = document.createElement("span");
      statusBadge.className = "status-pill";
      statusBadge.textContent = tr(`status_${m.status}`, m.status);
      top.appendChild(codeBadge);
      top.appendChild(statusBadge);

      const title = document.createElement("strong");
      title.className = "dup-card-title";
      title.textContent = tr(`sub_${String(m.sub_issue || "").toLowerCase()}`, m.sub_issue);

      const meta = document.createElement("small");
      meta.className = "muted";
      meta.textContent = `${m.distance_m}${tr("dup_away", "m away")} · ${tr("dup_reported_on", "Reported")} ${m.reported_date}`;

      info.appendChild(top);
      info.appendChild(title);
      info.appendChild(meta);

      const formEl = document.createElement("form");
      formEl.method = "post";
      formEl.action = `/incidents/${encodeURIComponent(m.code)}/support`;
      const csrfInput = document.createElement("input");
      csrfInput.type = "hidden";
      csrfInput.name = "_csrf_token";
      csrfInput.value = csrf;
      const meTooBtn = document.createElement("button");
      meTooBtn.type = "submit";
      meTooBtn.className = "btn btn-primary btn-sm";
      meTooBtn.textContent = tr("dup_me_too", "Me too");
      formEl.appendChild(csrfInput);
      formEl.appendChild(meTooBtn);

      card.appendChild(info);
      card.appendChild(formEl);
      dupList.appendChild(card);
    });
    dupPanel.hidden = false;
    dupPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  async function checkDuplicatesAndAdvance() {
    if (dupChecking) return;
    if (!catInput.value || !latInput.value || !lonInput.value || !dupPanel) {
      showStep(4);
      return;
    }
    const key = getDupKey();
    if (dupDismissedKey === key) {
      showStep(4);
      return;
    }
    dupChecking = true;
    dockNext.disabled = true;
    try {
      const url = `/api/duplicates?category=${encodeURIComponent(catInput.value)}&lat=${encodeURIComponent(latInput.value)}&lon=${encodeURIComponent(lonInput.value)}`;
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        if (data && Array.isArray(data.matches) && data.matches.length > 0) {
          renderDuplicateMatches(data.matches);
          return;
        }
      }
    } catch (_) {
      // Fail open: allow report to continue normally
    } finally {
      dupChecking = false;
      dockNext.disabled = false;
    }
    showStep(4);
  }

  if (dupContinueBtn) {
    dupContinueBtn.addEventListener("click", () => {
      dupDismissedKey = getDupKey();
      dupPanel.hidden = true;
      showStep(4);
    });
  }

  dockBack.addEventListener("click", () => showStep(currentStep - 1));
  dockNext.addEventListener("click", () => {
    if (!validateStep(currentStep)) return;
    if (currentStep === 3) {
      checkDuplicatesAndAdvance();
      return;
    }
    showStep(currentStep + 1);
  });

  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dest = Number(btn.dataset.goto);
      if (dest > currentStep && currentStep === 2 && !catInput.value) {
        CivicFix.showToast(tr("js_choose_category", "Please choose a category first"));
        return;
      }
      showStep(dest);
    });
  });

  // ---- Media compression & preview ----
  function compressImage(file) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const image = new Image();
      image.onload = () => {
        try {
          const maxSide = 1280;
          const scale = Math.min(1, maxSide / Math.max(image.width, image.height));
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(image.width * scale));
          canvas.height = Math.max(1, Math.round(image.height * scale));
          canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
          canvas.toBlob(
            (blob) => {
              URL.revokeObjectURL(url);
              if (!blob) return reject(new Error("Compression failed"));
              resolve(new File([blob], "photo.jpg", { type: "image/jpeg" }));
            },
            "image/jpeg",
            0.72
          );
        } catch (err) {
          URL.revokeObjectURL(url);
          reject(err);
        }
      };
      image.onerror = () => {
        URL.revokeObjectURL(url);
        reject(new Error("Could not read image"));
      };
      image.src = url;
    });
  }

  function renderPreview(type, src, infoText) {
    preview.innerHTML = "";
    const card = document.createElement("div");
    card.className = "media-preview-card";
    if (type === "image") {
      const img = document.createElement("img");
      img.src = src;
      img.alt = "Report photo preview";
      card.appendChild(img);
      mediaThumbUrl = src;
    } else {
      const video = document.createElement("video");
      video.src = src;
      video.controls = true;
      video.playsInline = true;
      card.appendChild(video);
      mediaThumbUrl = null;
    }
    const meta = document.createElement("div");
    meta.className = "media-preview-meta";
    const info = document.createElement("span");
    info.textContent = infoText;
    const rm = document.createElement("button");
    rm.type = "button";
    rm.className = "media-remove-btn";
    rm.textContent = tr("js_remove", "Remove");
    rm.addEventListener("click", () => {
      photoInput.value = "";
      cameraInput.value = "";
      galleryInput.value = "";
      videoInput.value = "";
      mediaLabel = tr("rc_none", "None added");
      mediaThumbUrl = null;
      preview.innerHTML = "";
      updateDock();
    });
    meta.appendChild(info);
    meta.appendChild(rm);
    card.appendChild(meta);
    preview.appendChild(card);
    updateDock();
  }

  async function handleImagePicked(file) {
    if (!file) return;
    const originalSize = file.size;
    let finalFile = file;
    try {
      finalFile = await compressImage(file);
    } catch (_) {
      finalFile = file;
    }
    if (window.DataTransfer) {
      const dt = new DataTransfer();
      dt.items.add(finalFile);
      photoInput.files = dt.files;
    }
    const url = URL.createObjectURL(finalFile);
    const sizeText = finalFile.size < originalSize
      ? `${tr("js_photo_ready", "Photo ready")} · ${formatBytes(originalSize)} → ${formatBytes(finalFile.size)}`
      : `${tr("js_photo_ready", "Photo ready")} · ${formatBytes(finalFile.size)}`;
    mediaLabel = tr("js_photo_attached", "Photo attached");
    renderPreview("image", url, sizeText);
    CivicFix.showToast(tr("js_photo_attached", "Photo attached"));
    setTimeout(() => {
      if (currentStep === 1) showStep(2);
    }, 550);
  }

  cameraInput.addEventListener("change", () => handleImagePicked(cameraInput.files[0]));
  galleryInput.addEventListener("change", () => handleImagePicked(galleryInput.files[0]));

  videoInput.addEventListener("change", () => {
    const file = videoInput.files[0];
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) {
      videoInput.value = "";
      preview.innerHTML = "";
      const err = document.createElement("div");
      err.className = "alert error";
      err.textContent = tr("js_video_too_large", "Video exceeds 4 MB. Please pick a shorter clip or upload a photo.");
      preview.appendChild(err);
      updateDock();
      return;
    }
    const url = URL.createObjectURL(file);
    mediaLabel = tr("js_video_ready", "Video ready");
    renderPreview("video", url, `${tr("js_video_ready", "Video ready")} · ${formatBytes(file.size)}`);
    setTimeout(() => {
      if (currentStep === 1) showStep(2);
    }, 550);
  });

  // ---- Category & VOLUNTARY Sub-issue selection ----
  function renderSubIssues(categoryName) {
    const meta = categoryData[categoryName];
    subList.innerHTML = "";
    if (!meta || !meta.sub_issues || !meta.sub_issues.length) {
      subPanel.hidden = true;
      return;
    }
    meta.sub_issues.forEach(([name]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sub-chip";
      btn.dataset.value = name;
      btn.textContent = tr(`sub_${name.toLowerCase()}`, name);
      btn.classList.toggle("is-selected", subInput.value === name);
      btn.addEventListener("click", () => {
        if (subInput.value === name) {
          subInput.value = "";
        } else {
          subInput.value = name;
        }
        Array.from(subList.querySelectorAll(".sub-chip")).forEach((b) =>
          b.classList.toggle("is-selected", b.dataset.value === subInput.value)
        );
        clearSubBtn.hidden = !subInput.value;
      });
      subList.appendChild(btn);
    });
    clearSubBtn.hidden = !subInput.value;
    subPanel.hidden = false;
  }

  clearSubBtn.addEventListener("click", () => {
    subInput.value = "";
    Array.from(subList.querySelectorAll(".sub-chip")).forEach((b) => b.classList.remove("is-selected"));
    clearSubBtn.hidden = true;
  });

  function selectCategory(name, resetSub = true) {
    catInput.value = name;
    document.querySelectorAll(".cat-select-card").forEach((c) =>
      c.classList.toggle("is-selected", c.dataset.category === name)
    );
    if (resetSub) subInput.value = "";
    renderSubIssues(name);
  }

  document.querySelectorAll(".cat-select-card").forEach((card) => {
    card.addEventListener("click", () => selectCategory(card.dataset.category, true));
  });

  // Restore preselected category (from /report?category=X or server error repopulation)
  if (catInput.value && categoryData[catInput.value]) {
    selectCategory(catInput.value, false);
  }

  // ---- Reliable Leaflet Map (initialized only when Step 3 is visible) ----
  function ensureMap() {
    const el = document.getElementById("map");
    if (!map) {
      const startLat = parseFloat(latInput.value) || 18.5204;
      const startLon = parseFloat(lonInput.value) || 73.8567;
      const startZoom = latInput.value ? 16 : 12;

      map = L.map(el, { zoomControl: true }).setView([startLat, startLon], startZoom);
      CivicFix.attachReliableTiles(map);
      refreshMapSize = CivicFix.keepMapSized(map, el);

      if (latInput.value && lonInput.value) {
        placeMarker(startLat, startLon, false);
      }

      map.on("click", (e) => {
        placeMarker(e.latlng.lat, e.latlng.lng, true);
        reverseGeocode(e.latlng.lat, e.latlng.lng);
      });
    } else if (refreshMapSize) {
      // Force full tile redraw after step switches from display:none -> block
      requestAnimationFrame(() => {
        refreshMapSize();
        if (marker) map.panTo(marker.getLatLng());
      });
      setTimeout(refreshMapSize, 180);
      setTimeout(refreshMapSize, 420);
    }
  }

  function placeMarker(lat, lon, pan) {
    latInput.value = Number(lat).toFixed(6);
    lonInput.value = Number(lon).toFixed(6);
    if (dupPanel) dupPanel.hidden = true;
    if (marker) {
      marker.setLatLng([lat, lon]);
    } else {
      marker = L.marker([lat, lon], { draggable: true }).addTo(map);
      marker.on("dragend", (ev) => {
        const p = ev.target.getLatLng();
        placeMarker(p.lat, p.lng, false);
        reverseGeocode(p.lat, p.lng);
      });
    }
    if (pan) map.setView([lat, lon], Math.max(map.getZoom(), 16));
    locMsg.className = "map-loc-status is-ok";
    locMsg.textContent = `${tr("js_pin_set", "Pin set")} (${Number(lat).toFixed(4)}, ${Number(lon).toFixed(4)})`;
  }

  function reverseGeocode(lat, lon) {
    fetch(`https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${lat}&lon=${lon}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && d.display_name) {
          addressInput.value = d.display_name;
          locMsg.className = "map-loc-status is-ok";
          locMsg.textContent = tr("js_address_found", "Address found — edit below if needed.");
        }
      })
      .catch(() => {
        locMsg.className = "map-loc-status is-err";
        locMsg.textContent = tr("js_address_lookup_fail", "Couldn't look up street name — please type the address below.");
      });
  }

  locBtn.addEventListener("click", () => {
    ensureMap();
    if (!navigator.geolocation) {
      locMsg.className = "map-loc-status is-err";
      locMsg.textContent = tr("js_gps_unavailable", "GPS unavailable. Tap the map to place the pin.");
      return;
    }
    locBtn.disabled = true;
    locBtnLabel.textContent = tr("js_finding_location", "Finding your location…");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        locBtn.disabled = false;
        locBtnLabel.textContent = tr("js_update_location", "Update my live location");
        placeMarker(pos.coords.latitude, pos.coords.longitude, true);
        reverseGeocode(pos.coords.latitude, pos.coords.longitude);
      },
      () => {
        locBtn.disabled = false;
        locBtnLabel.textContent = tr("use_live_location", "Use my live location");
        locMsg.className = "map-loc-status is-err";
        locMsg.textContent = tr("js_gps_denied", "Location permission denied. Tap the map or enter the address.");
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  });

  // ---- Step 4 live counter + urgent keyword indicator ----
  function updateDescMeta() {
    const val = descInput.value || "";
    const len = val.trim().length;
    descCount.textContent = len >= 10
      ? `${len} · ${tr("js_ready", "Ready")}`
      : `${len} / 10 ${tr("js_min_chars", "min chars")}`;
    descCount.style.color = len >= 10 ? "var(--low)" : "var(--muted)";
    const lower = val.toLowerCase();
    const hit = escalationWords.some((w) => lower.includes(w));
    urgentHint.hidden = !hit;
  }
  descInput.addEventListener("input", updateDescMeta);
  updateDescMeta();

  phoneInput.addEventListener("input", () => {
    phoneInput.value = phoneInput.value.replace(/\D/g, "").slice(0, 10);
  });

  form.addEventListener("submit", (e) => {
    if (!catInput.value) {
      e.preventDefault();
      showStep(2);
      CivicFix.showToast(tr("js_choose_category", "Please choose a category first"));
      return;
    }
    if (!addressInput.value.trim()) {
      e.preventDefault();
      showStep(3);
      CivicFix.showToast(tr("js_add_location", "Pin the map or enter an address"));
      return;
    }
    if (descInput.value.trim().length < 10) {
      e.preventDefault();
      showStep(4);
      CivicFix.showToast(tr("js_desc_min", "Description needs at least 10 characters"));
      descInput.focus();
      return;
    }
    if (phoneInput.value && phoneInput.value.length !== 10) {
      e.preventDefault();
      showStep(4);
      phoneInput.focus();
      return;
    }
    dockSubmit.disabled = true;
    dockSubmit.textContent = tr("js_submitting", "Submitting…");
  });

  // Jump straight to the right step on server error reload or ?category= prefill
  if (document.getElementById("server-errors")) {
    if (!catInput.value) showStep(2);
    else if (!addressInput.value.trim()) showStep(3);
    else showStep(4);
  } else if (catInput.value && categoryData[catInput.value]) {
    showStep(2);
  } else {
    updateDock();
  }
})();
