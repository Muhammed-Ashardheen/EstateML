/* Real-Time Location Intelligence: GPS, OpenStreetMap Leaflet Map, Autocomplete & Geocoding */
document.addEventListener("DOMContentLoaded", () => {
  const mapEl = document.getElementById("propertyMap");
  if (!mapEl) return;

  const regionSelect = document.getElementById("region_id");
  const searchInput = document.getElementById("locationSearchInput");
  const geocodeBtn = document.getElementById("geocodeSearchBtn");
  const autocompleteMenu = document.getElementById("locationAutocomplete");
  const detectGpsBtn = document.getElementById("detectGpsBtn");
  const applyGpsToPinBtn = document.getElementById("applyGpsToPinBtn");
  const clearLocBtn = document.getElementById("clearLocationBtn");
  const locStatusBox = document.getElementById("locationStatusAlert");

  const addrInput = document.getElementById("loc_formatted_address");
  const cityInput = document.getElementById("loc_city");
  const stateInput = document.getElementById("loc_state");
  const postalInput = document.getElementById("loc_postal_code");
  const countryInput = document.getElementById("loc_country");
  const latInput = document.getElementById("loc_latitude");
  const lngInput = document.getElementById("loc_longitude");
  const neighborhoodSelect = document.getElementById("neighborhood");

  const REGION_CENTERS = {
    ames_iowa: { lat: 42.0308, lng: -93.6319, zoom: 13 },
    in_tn_salem: { lat: 11.6643, lng: 78.1460, zoom: 13 },
    in_tn_chennai: { lat: 13.0827, lng: 80.2707, zoom: 12 },
    in_tn_coimbatore: { lat: 11.0168, lng: 76.9558, zoom: 12 },
    in_other: { lat: 20.5937, lng: 78.9629, zoom: 5 },
  };

  let map = null;
  let propertyMarker = null;
  let userGpsMarker = null;
  let lastDetectedGps = null;
  let locationSource = "manual";

  function showLocationStatus(message, level = "mint") {
    if (!locStatusBox) return;
    const clsMap = {
      mint: "alert alert-mint py-2 px-3 small mb-2",
      warning: "alert alert-warning py-2 px-3 small mb-2",
      danger: "alert alert-danger py-2 px-3 small mb-2",
    };
    locStatusBox.className = clsMap[level] || clsMap.mint;
    locStatusBox.textContent = message;
    locStatusBox.classList.remove("d-none");
  }

  function initLeafletMap() {
    if (typeof L === "undefined") {
      mapEl.replaceChildren();
      const fallback = document.createElement("div");
      fallback.className = "p-4 text-center text-muted small";
      fallback.textContent =
        "Interactive map tiles unavailable offline; manual address and coordinate fields remain active.";
      mapEl.append(fallback);
      return;
    }
    const start = REGION_CENTERS[regionSelect?.value || "ames_iowa"] || REGION_CENTERS.ames_iowa;
    map = L.map(mapEl).setView([start.lat, start.lng], start.zoom);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);

    map.on("click", async (evt) => {
      const { lat, lng } = evt.latlng;
      await selectPropertyCoordinates(lat, lng, "map_pin");
    });
  }

  function placePropertyMarker(lat, lng, title) {
    if (!map || typeof L === "undefined") return;
    if (!propertyMarker) {
      propertyMarker = L.marker([lat, lng], { draggable: true }).addTo(map);
      propertyMarker.on("dragend", async () => {
        const pos = propertyMarker.getLatLng();
        await selectPropertyCoordinates(pos.lat, pos.lng, "map_drag");
      });
    } else {
      propertyMarker.setLatLng([lat, lng]);
    }
    propertyMarker.bindPopup(() => {
      const popup = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = "Selected Property Location";
      const spacer = document.createElement("br");
      popup.append(heading, spacer, document.createTextNode(title || ""));
      return popup;
    }).openPopup();
    map.panTo([lat, lng]);
  }

  function applyResolvedLocation(loc, srcOverride) {
    locationSource = srcOverride || loc.source || "geocode";
    if (addrInput) addrInput.value = loc.formatted_address || "";
    if (cityInput) cityInput.value = loc.city || "";
    if (stateInput) stateInput.value = loc.state || "";
    if (postalInput) postalInput.value = loc.postal_code || "";
    if (countryInput) countryInput.value = loc.country || "";
    if (latInput) latInput.value = Number(loc.latitude).toFixed(6);
    if (lngInput) lngInput.value = Number(loc.longitude).toFixed(6);

    placePropertyMarker(Number(loc.latitude), Number(loc.longitude), loc.formatted_address);

    if (loc.ames_neighborhood_code && neighborhoodSelect) {
      neighborhoodSelect.value = loc.ames_neighborhood_code;
    }

    const activeRegion = regionSelect ? regionSelect.value : "ames_iowa";
    if (loc.region_id && loc.region_id !== activeRegion) {
      if (!loc.region_model_available) {
        showLocationStatus(
          `Pin located in ${loc.city || loc.country} (${loc.region_id}). Note: verified Indian/regional dataset is not trained yet, so valuations for that region are disabled.`,
          "warning"
        );
      } else {
        showLocationStatus(
          `Selected property pin: ${loc.formatted_address}. Synced neighborhood ${loc.ames_neighborhood_code || ""}.`,
          "mint"
        );
      }
    } else {
      showLocationStatus(
        `Property location set: ${loc.formatted_address}${loc.ames_neighborhood_code ? " • Nearest Ames Neighborhood: " + loc.ames_neighborhood_code : ""}`,
        "mint"
      );
    }
  }

  async function selectPropertyCoordinates(lat, lng, src) {
    try {
      const headers = window.EstateMLSecurity
        ? window.EstateMLSecurity.buildHeaders({ "Content-Type": "application/json" })
        : { "Content-Type": "application/json" };
      const res = await fetch("/api/locations/geocode", {
        method: "POST",
        headers,
        body: JSON.stringify({ latitude: lat, longitude: lng }),
      });
      const json = await res.json();
      if (!res.ok) {
        showLocationStatus(json.message || "Reverse geocoding failed.", "danger");
        return;
      }
      applyResolvedLocation(json.data, src);
    } catch (err) {
      showLocationStatus("Network error while reverse geocoding selected map pin.", "danger");
    }
  }

  // Debounced Autocomplete Search
  let searchTimer = null;
  if (searchInput && autocompleteMenu) {
    searchInput.addEventListener("input", () => {
      clearTimeout(searchTimer);
      const q = searchInput.value.trim();
      if (q.length < 2) {
        autocompleteMenu.classList.add("d-none");
        autocompleteMenu.replaceChildren();
        return;
      }
      searchTimer = setTimeout(async () => {
        try {
          const res = await fetch(`/api/locations/search?q=${encodeURIComponent(q)}&limit=6`);
          if (!res.ok) return;
          const json = await res.json();
          const items = json.data?.results || [];
          if (!items.length) {
            autocompleteMenu.classList.add("d-none");
            return;
          }
          autocompleteMenu.replaceChildren();
          items.forEach((item, idx) => {
            const node = document.createElement("div");
            node.className = "location-autocomplete-item";
            node.dataset.idx = String(idx);

            const address = document.createElement("div");
            address.className = "fw-semibold";
            address.textContent = item.formatted_address || "";

            const meta = document.createElement("div");
            meta.className = "text-muted";
            meta.style.fontSize = "0.75rem";
            meta.append(document.createTextNode(
              `${Number(item.latitude).toFixed(4)}, ${Number(item.longitude).toFixed(4)} • `
            ));
            const availability = document.createElement("span");
            availability.className = item.region_model_available ? "text-emerald" : "text-warning";
            availability.textContent = item.region_model_available ? "Model Ready" : "Dataset Pending";
            meta.append(availability);

            node.append(address, meta);
            node.addEventListener("click", () => {
              searchInput.value = item.formatted_address || "";
              applyResolvedLocation(item, "autocomplete");
              autocompleteMenu.classList.add("d-none");
            });
            autocompleteMenu.append(node);
          });
          autocompleteMenu.classList.remove("d-none");
        } catch (e) {
          autocompleteMenu.classList.add("d-none");
        }
      }, 240);
    });

    document.addEventListener("click", (evt) => {
      if (!searchInput.contains(evt.target) && !autocompleteMenu.contains(evt.target)) {
        autocompleteMenu.classList.add("d-none");
      }
    });
  }

  if (geocodeBtn) {
    geocodeBtn.addEventListener("click", async () => {
      const q = (searchInput?.value || "").trim();
      const payload = q
        ? { address: q }
        : {
            city: cityInput?.value || "",
            state: stateInput?.value || "",
            postal_code: postalInput?.value || "",
          };
      try {
        const headers = window.EstateMLSecurity
          ? window.EstateMLSecurity.buildHeaders({ "Content-Type": "application/json" })
          : { "Content-Type": "application/json" };
        const res = await fetch("/api/locations/geocode", {
          method: "POST",
          headers,
          body: JSON.stringify(payload),
        });
        const json = await res.json();
        if (!res.ok) {
          showLocationStatus(json.message || "Could not geocode the entered address.", "warning");
          return;
        }
        applyResolvedLocation(json.data, "manual_search");
      } catch (err) {
        showLocationStatus("Error contacting geocoding endpoint.", "danger");
      }
    });
  }

  // Browser GPS Detection (kept strictly distinct from Property Valuation Pin!)
  if (detectGpsBtn) {
    detectGpsBtn.addEventListener("click", () => {
      if (!navigator.geolocation) {
        showLocationStatus("Browser Geolocation API is not supported on this device.", "danger");
        return;
      }
      detectGpsBtn.disabled = true;
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          detectGpsBtn.disabled = false;
          const { latitude, longitude, accuracy } = pos.coords;
          lastDetectedGps = { latitude, longitude };
          if (map && typeof L !== "undefined") {
            if (!userGpsMarker) {
              userGpsMarker = L.circleMarker([latitude, longitude], {
                radius: 8,
                color: "#0284c7",
                fillColor: "#38bdf8",
                fillOpacity: 0.85,
              }).addTo(map);
            } else {
              userGpsMarker.setLatLng([latitude, longitude]);
            }
            userGpsMarker.bindPopup("Your Current Device GPS (View Only)").openPopup();
            map.setView([latitude, longitude], 13);
          }
          if (applyGpsToPinBtn) applyGpsToPinBtn.classList.remove("d-none");
          showLocationStatus(
            `Detected your device GPS (${latitude.toFixed(4)}, ${longitude.toFixed(4)}, ±${Math.round(accuracy)}m). Click 'Use My GPS as Property Pin' only if the property is at your physical location.`,
            "mint"
          );
        },
        (err) => {
          detectGpsBtn.disabled = false;
          const messages = {
            1: "GPS permission denied. Grant location access in your browser or search/click on the map manually.",
            2: "GPS signal unavailable on this device. Please use address search or click the map.",
            3: "GPS location request timed out. Please try again or search an address manually.",
          };
          showLocationStatus(messages[err.code] || "Unable to retrieve GPS coordinates.", "warning");
        },
        { enableHighAccuracy: true, timeout: 8000, maximumAge: 30000 }
      );
    });
  }

  if (applyGpsToPinBtn) {
    applyGpsToPinBtn.addEventListener("click", async () => {
      if (!lastDetectedGps) return;
      await selectPropertyCoordinates(lastDetectedGps.latitude, lastDetectedGps.longitude, "user_gps_confirmed");
    });
  }

  function clearSelectedLocation() {
    [addrInput, cityInput, stateInput, postalInput, countryInput, latInput, lngInput].forEach((el) => {
      if (el) el.value = "";
    });
    if (searchInput) searchInput.value = "";
    if (propertyMarker && map) {
      map.removeLayer(propertyMarker);
      propertyMarker = null;
    }
    if (locStatusBox) locStatusBox.classList.add("d-none");
  }

  if (clearLocBtn) {
    clearLocBtn.addEventListener("click", clearSelectedLocation);
  }

  if (regionSelect) {
    regionSelect.addEventListener("change", () => {
      const target = REGION_CENTERS[regionSelect.value];
      if (target && map) {
        map.setView([target.lat, target.lng], target.zoom);
      }
    });
  }

  initLeafletMap();

  window.EstateMLLocation = {
    clearLocation: clearSelectedLocation,
    getSelectedLocation() {
      const lat = latInput?.value?.trim();
      const lng = lngInput?.value?.trim();
      if (!lat || !lng) return null;
      return {
        formatted_address: addrInput?.value?.trim() || "",
        city: cityInput?.value?.trim() || "",
        state: stateInput?.value?.trim() || "",
        postal_code: postalInput?.value?.trim() || "",
        country: countryInput?.value?.trim() || "",
        latitude: Number(lat),
        longitude: Number(lng),
        source: locationSource,
      };
    },
  };
});
