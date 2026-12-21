/* Interactive house price prediction form, regional validation, local XAI & feedback */
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("predictionForm");
  if (!form) return;

  const predictBtn = document.getElementById("predictBtn");
  const btnLabel = predictBtn.querySelector(".btn-label");
  const btnSpinner = predictBtn.querySelector(".btn-spinner");
  const errorBanner = document.getElementById("formErrorBanner");
  const resultPlaceholder = document.getElementById("resultPlaceholder");
  const resultCard = document.getElementById("resultCard");
  const qualInput = document.getElementById("overall_quality");
  const condInput = document.getElementById("overall_condition");
  const qualBadge = document.getElementById("qualBadge");
  const condBadge = document.getElementById("condBadge");
  const regionSelect = document.getElementById("region_id");
  const regionBadge = document.getElementById("regionAvailabilityBadge");
  const regionNotice = document.getElementById("regionalUnavailableNotice");

  let currentHistoryId = null;

  const PRESETS = {
    starter: {
      region_id: "ames_iowa",
      neighborhood: "NAmes",
      house_type: "1Fam",
      living_area: 1050,
      floors: 1,
      basement_area: 600,
      overall_quality: 5,
      overall_condition: 5,
      exterior_quality: "TA",
      bedrooms: 2,
      full_bathrooms: 1,
      half_bathrooms: 0,
      garage_type: "Detchd",
      garage_capacity: 1,
      year_built: 1962,
      year_remodeled: 1962,
    },
    family: {
      region_id: "ames_iowa",
      neighborhood: "CollgCr",
      house_type: "1Fam",
      living_area: 1850,
      floors: 2,
      basement_area: 900,
      overall_quality: 7,
      overall_condition: 5,
      exterior_quality: "Gd",
      bedrooms: 3,
      full_bathrooms: 2,
      half_bathrooms: 1,
      garage_type: "Attchd",
      garage_capacity: 2,
      year_built: 2005,
      year_remodeled: 2006,
    },
    luxury: {
      region_id: "ames_iowa",
      neighborhood: "NoRidge",
      house_type: "1Fam",
      living_area: 3150,
      floors: 2,
      basement_area: 1650,
      overall_quality: 9,
      overall_condition: 6,
      exterior_quality: "Ex",
      bedrooms: 4,
      full_bathrooms: 3,
      half_bathrooms: 1,
      garage_type: "BuiltIn",
      garage_capacity: 3,
      year_built: 2008,
      year_remodeled: 2009,
    },
  };

  function syncScoreBadges() {
    if (qualBadge && qualInput) qualBadge.textContent = `${qualInput.value || "-"} / 10`;
    if (condBadge && condInput) condBadge.textContent = `${condInput.value || "-"} / 10`;
  }

  function syncRegionStatus() {
    if (!regionSelect || !regionBadge) return;
    const opt = regionSelect.options[regionSelect.selectedIndex];
    const available = opt?.dataset.available === "true";
    const currency = opt?.dataset.currency || "USD";
    const indianFields = document.getElementById("indianPredictionFields");
    const amesFields = document.getElementById("amesPredictionFields");
    const isIndian = regionSelect.value === "in_tn_chennai" || regionSelect.value === "in_other";
    if (indianFields) indianFields.classList.toggle("d-none", !isIndian);
    if (amesFields) amesFields.classList.toggle("d-none", isIndian);
    if (isIndian) {
      const locCity = document.getElementById("loc_city");
      if (regionSelect.value === "in_tn_chennai" && locCity && !locCity.value) locCity.value = "Chennai";
    }
    if (isIndian) {
      const citySelect = document.getElementById("indian_city");
      if (regionSelect.value === "in_tn_chennai" && citySelect) citySelect.value = "Chennai";
    }
    if (available) {
      regionBadge.replaceChildren();
      const icon = document.createElement("i");
      icon.className = "bi bi-check-circle-fill text-emerald me-1";
      regionBadge.append(icon, document.createTextNode(`Model Active (${currency})`));
      regionNotice?.classList.add("d-none");
    } else {
      regionBadge.replaceChildren();
      const icon = document.createElement("i");
      icon.className = "bi bi-slash-circle text-warning me-1";
      regionBadge.append(icon, document.createTextNode(`Dataset Pending (${currency})`));
      regionNotice?.classList.remove("d-none");
    }
  }

  if (qualInput) qualInput.addEventListener("input", syncScoreBadges);
  if (condInput) condInput.addEventListener("input", syncScoreBadges);
  if (regionSelect) regionSelect.addEventListener("change", syncRegionStatus);
  syncScoreBadges();
  syncRegionStatus();

  function clearErrors() {
    errorBanner.classList.add("d-none");
    errorBanner.textContent = "";
    form.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
    form.querySelectorAll(".invalid-feedback").forEach((el) => {
      el.textContent = "";
    });
  }

  function showFieldError(field, message) {
    const input = form.querySelector(`[name="${field}"]`);
    const feedback = form.querySelector(`[data-error-for="${field}"]`);
    if (input) input.classList.add("is-invalid");
    if (feedback) feedback.textContent = message;
  }

  function setLoading(isLoading) {
    predictBtn.disabled = isLoading;
    btnLabel.classList.toggle("d-none", isLoading);
    btnSpinner.classList.toggle("d-none", !isLoading);
  }

  const presetBtns = document.querySelectorAll(".preset-btn");
  presetBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const preset = PRESETS[btn.dataset.preset];
      if (!preset) return;
      presetBtns.forEach((b) => b.classList.remove("active-preset"));
      btn.classList.add("active-preset");
      clearErrors();
      Object.entries(preset).forEach(([key, value]) => {
        const el = form.querySelector(`[name="${key}"]`);
        if (el) el.value = value;
      });
      syncScoreBadges();
      syncRegionStatus();
    });
  });

  const garageTypeEl = form.querySelector('[name="garage_type"]');
  const garageCapEl = form.querySelector('[name="garage_capacity"]');
  garageTypeEl.addEventListener("change", () => {
    if (garageTypeEl.value === "None") {
      garageCapEl.value = 0;
    } else if (Number(garageCapEl.value) === 0) {
      garageCapEl.value = 2;
    }
  });

  const yearBuiltEl = form.querySelector('[name="year_built"]');
  const yearRemodEl = form.querySelector('[name="year_remodeled"]');
  if (yearBuiltEl && yearRemodEl) {
    yearBuiltEl.addEventListener("change", () => {
      if (yearRemodEl.value && Number(yearRemodEl.value) < Number(yearBuiltEl.value)) {
        yearRemodEl.value = yearBuiltEl.value;
      }
    });
  }

  form.addEventListener("reset", () => {
    if (window.EstateMLLocation) window.EstateMLLocation.clearLocation();
    setTimeout(() => {
      syncScoreBadges();
      syncRegionStatus();
    }, 0);
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearErrors();

    const payload = {};
    new FormData(form).forEach((value, key) => {
      payload[key] = typeof value === "string" ? value.trim() : value;
    });

    const selectedLoc = window.EstateMLLocation ? window.EstateMLLocation.getSelectedLocation() : null;
    if (selectedLoc) {
      payload.location = selectedLoc;
    }

    const isIndian = payload.region_id === "in_tn_chennai" || payload.region_id === "in_other";
    if (isIndian) {
      if (!payload.city) {
        showFieldError("city", "Select a supported Indian city.");
        return;
      }
      if (!payload.locality) {
        showFieldError("locality", "Enter a property locality.");
        return;
      }
      if (!payload.builtup_area_sqft || Number(payload.builtup_area_sqft) < 150) {
        showFieldError("living_area", "Built-up area must be at least 150 sq ft.");
        return;
      }
    } else {
      if (!payload.living_area || Number(payload.living_area) < 200) {
        showFieldError("living_area", "Living area must be at least 200 sq ft.");
        return;
      }
      if (payload.year_remodeled && Number(payload.year_remodeled) < Number(payload.year_built)) {
        showFieldError("year_remodeled", "Year remodeled cannot be earlier than year built.");
        return;
      }
    }

    setLoading(true);
    try {
      const headers = window.EstateMLSecurity
        ? window.EstateMLSecurity.buildHeaders({ "Content-Type": "application/json" })
        : { "Content-Type": "application/json" };
      const response = await fetch("/api/predict", {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      });
      const json = await response.json();

      if (!response.ok) {
        if (json.errors) {
          Object.entries(json.errors).forEach(([field, msg]) => showFieldError(field, msg));
        }
        errorBanner.textContent = json.message || "Unable to generate property valuation.";
        errorBanner.classList.remove("d-none");
        return;
      }

      const data = json.data;
      currentHistoryId = data.history_id || null;

      document.getElementById("resCurrencyBadge").textContent =
        `Estimated Selling Price (${data.currency_code || "USD"})`;
      document.getElementById("resFormattedPrice").textContent = data.formatted_price;
      document.getElementById("resModelBadge").textContent =
        `${data.model_used} • ${data.model_version || "v2.0.0"}`;
      document.getElementById("resDisclaimer").textContent = data.disclaimer;
      document.getElementById("resTimestamp").textContent = data.predicted_at_utc
        ? `Generated at ${data.predicted_at_utc} • Region: ${data.dataset_region}`
        : "";

      const range = data.estimated_range || {};
      const rangeText =
        range.formatted_lower && range.formatted_upper
          ? `${range.note}: ${range.formatted_lower} – ${range.formatted_upper}`
          : "";
      document.getElementById("resRangeText").textContent = rangeText;

      const monitoringWarnings = data.monitoring_warnings || [];
      if (monitoringWarnings.length > 0) {
        const existingWarnings = document.getElementById("resMonitoringWarnings");
        if (existingWarnings) {
          existingWarnings.replaceChildren();
          monitoringWarnings.forEach((warning) => {
            const row = document.createElement("div");
            const icon = document.createElement("i");
            icon.className = "bi bi-exclamation-diamond me-1";
            row.append(icon, document.createTextNode(String(warning)));
            existingWarnings.append(row);
          });
          existingWarnings.classList.remove("d-none");
        }
      }

      const locLine = document.getElementById("resLocationLine");
      if (data.location && data.location.formatted_address) {
        locLine.replaceChildren();
        const icon = document.createElement("i");
        icon.className = "bi bi-geo-alt-fill me-1";
        locLine.append(icon, document.createTextNode(
          `${data.location.formatted_address} (${data.location.latitude}, ${data.location.longitude})`
        ));
        locLine.classList.remove("d-none");
      } else {
        locLine.classList.add("d-none");
      }

      const warnBox = document.getElementById("resMonitoringWarnings");
      const warnings = data.monitoring_warnings || [];
      if (warnings.length > 0) {
        warnBox.replaceChildren();
        warnings.forEach((warning) => {
          const row = document.createElement("div");
          const icon = document.createElement("i");
          icon.className = "bi bi-exclamation-diamond me-1";
          row.append(icon, document.createTextNode(String(warning)));
          warnBox.append(row);
        });
        warnBox.classList.remove("d-none");
      } else {
        warnBox.replaceChildren();
        warnBox.classList.add("d-none");
      }

      // Render Local Explainable AI Factors
      const factorsCard = document.getElementById("resFactorsCard");
      const factorsList = document.getElementById("resFactorsList");
      const factors = data.important_factors || [];
      if (factors.length > 0) {
        factorsList.replaceChildren();
        factors.forEach((factor) => {
          const row = document.createElement("div");
          row.className = "factor-row d-flex justify-content-between align-items-center";
          const left = document.createElement("div");
          const name = document.createElement("div");
          name.className = "fw-semibold text-forest";
          name.textContent = String(factor.factor || "");
          const value = document.createElement("div");
          value.className = "text-muted";
          value.style.fontSize = "0.75rem";
          value.textContent = String(factor.value || "");
          left.append(name, value);
          const impact = document.createElement("div");
          const cls =
            factor.direction === "positive" ? "impact-pos" :
            factor.direction === "negative" ? "impact-neg" : "text-muted";
          impact.className = cls;
          impact.textContent = String(factor.formatted_impact || "");
          row.append(left, impact);
          factorsList.append(row);
        });
        factorsCard.classList.remove("d-none");
      } else {
        factorsList.replaceChildren();
        factorsCard.classList.add("d-none");
      }

      const inputs = data.inputs;
      const summaryItems = data.currency_code === "INR"
        ? [
            ["Region", data.dataset_region],
            ["City", inputs.city],
            ["Locality", inputs.locality],
            ["Built-up Area", `${Number(inputs.builtup_area_sqft).toLocaleString()} sq ft`],
            ["Beds / Baths", `${inputs.bedrooms} bd / ${inputs.bathrooms || "-"} bath`],
            ["Property Type", inputs.property_type || "Apartment"],
          ]
        : [
            ["Region", data.dataset_region],
            ["Neighborhood", inputs.neighborhood],
            ["Living Area", `${Number(inputs.living_area).toLocaleString()} sq ft`],
            ["Basement", `${Number(inputs.basement_area).toLocaleString()} sq ft`],
            ["Quality / Cond", `${inputs.overall_quality}/10 • ${inputs.overall_condition}/10`],
            ["Beds / Baths", `${inputs.bedrooms} bd / ${inputs.full_bathrooms}f ${inputs.half_bathrooms}h`],
            ["Garage", `${inputs.garage_capacity} car (${inputs.garage_type})`],
            ["Built / Remod", `${inputs.year_built} / ${inputs.year_remodeled}`],
          ];

      const summaryGrid = document.getElementById("resSummaryGrid");
      summaryGrid.replaceChildren();
      summaryItems.forEach(([label, value]) => {
        const col = document.createElement("div");
        col.className = "col-6";
        const panel = document.createElement("div");
        panel.className = "p-2 rounded bg-mint-soft";
        const labelEl = document.createElement("div");
        labelEl.className = "text-muted";
        labelEl.style.fontSize = "0.72rem";
        labelEl.textContent = String(label);
        const valueEl = document.createElement("div");
        valueEl.className = "fw-semibold text-forest";
        valueEl.textContent = String(value);
        panel.append(labelEl, valueEl);
        col.append(panel);
        summaryGrid.append(col);
      });

      document.getElementById("feedbackAck")?.classList.add("d-none");
      resultPlaceholder.classList.add("d-none");
      resultCard.classList.remove("d-none");
    } catch (err) {
      errorBanner.textContent = "Network error while contacting prediction API.";
      errorBanner.classList.remove("d-none");
    } finally {
      setLoading(false);
    }
  });

  // Feedback stars handler
  document.querySelectorAll(".feedback-star-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const rating = Number(btn.dataset.rating);
      const ack = document.getElementById("feedbackAck");
      try {
        const headers = window.EstateMLSecurity
          ? window.EstateMLSecurity.buildHeaders({ "Content-Type": "application/json" })
          : { "Content-Type": "application/json" };
        const res = await fetch("/api/feedback", {
          method: "POST",
          headers,
          body: JSON.stringify({ rating, history_id: currentHistoryId }),
        });
        if (res.ok && ack) {
          ack.textContent = `Saved ${rating}/5 rating to database. Thank you!`;
          ack.classList.remove("d-none");
        }
      } catch (e) {}
    });
  });
});
