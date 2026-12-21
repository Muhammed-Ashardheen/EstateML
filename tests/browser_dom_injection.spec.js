const { test, expect } = require("@playwright/test");

const malicious = "<img src=x onerror=window.__estateXss=1>";

async function setMaliciousPredictRoute(page, data) {
  await page.route("**/api/predict", async (route) => {
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({ status: "success", data }),
    });
  });
}

test("malicious autocomplete and Leaflet popup render as text", async ({ page }) => {
  await page.route("**/api/locations/search**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "success",
        data: {
          results: [{
            formatted_address: malicious,
            latitude: 13.0827,
            longitude: 80.2707,
            region_id: "in_tn_chennai",
            region_model_available: true,
            city: "Chennai",
            state: "Tamil Nadu",
            country: "India",
          }],
        },
      }),
    });
  });

  await page.goto("/predict");
  await page.fill("#locationSearchInput", "malicious");
  await page.waitForTimeout(400);

  await expect(page.locator("#locationAutocomplete")).toContainText(malicious);
  await expect(page.locator("#locationAutocomplete img")).toHaveCount(0);
  await page.click(".location-autocomplete-item");

  await expect(page.locator(".leaflet-popup")).toContainText(malicious);
  await expect(page.locator(".leaflet-popup img")).toHaveCount(0);
  expect(await page.evaluate(() => window.__estateXss || 0)).toBe(0);
});

test("Ames malicious API strings render as text", async ({ page }) => {
  await setMaliciousPredictRoute(page, {
    history_id: 1,
    predicted_price: 123456,
    formatted_price: "$123,456",
    currency_code: "USD",
    model_used: "Gradient Boosting Regressor",
    model_version: "v2.0.0",
    estimated_range: {
      lower: 100000,
      upper: 150000,
      formatted_lower: "$100,000",
      formatted_upper: "$150,000",
      note: "test range",
    },
    monitoring_warnings: [malicious],
    important_factors: [{
      factor: malicious,
      value: malicious,
      formatted_impact: malicious,
      direction: "positive",
    }],
    location: { formatted_address: malicious, latitude: 42.02, longitude: -93.68 },
    disclaimer: "test disclaimer",
    inputs: {
      neighborhood: malicious,
      living_area: 1850,
      basement_area: 900,
      overall_quality: 7,
      overall_condition: 5,
      bedrooms: 3,
      full_bathrooms: 2,
      half_bathrooms: 1,
      garage_capacity: 2,
      garage_type: "Attchd",
      year_built: 2005,
      year_remodeled: 2006,
    },
  });

  await page.goto("/predict");
  await page.selectOption("#region_id", "ames_iowa");
  await page.click("#predictBtn");

  await expect(page.locator("#resMonitoringWarnings")).toContainText(malicious);
  await expect(page.locator("#resFactorsList")).toContainText(malicious);
  await expect(page.locator("#resSummaryGrid")).toContainText(malicious);
  await expect(page.locator("#resLocationLine")).toContainText(malicious);
  await expect(page.locator("#resultCard img")).toHaveCount(0);
  expect(await page.evaluate(() => window.__estateXss || 0)).toBe(0);
});

test("Indian malicious API strings render as text", async ({ page }) => {
  await setMaliciousPredictRoute(page, {
    history_id: 2,
    predicted_price: 8834938,
    formatted_price: "₹88,34,938",
    currency_code: "INR",
    model_used: "HistGradientBoostingRegressor",
    model_version: "1.0.0",
    estimated_range: {
      lower: 7180676,
      upper: 10902017,
      formatted_lower: "₹71,80,676",
      formatted_upper: "₹1,09,02,017",
      note: "test 80% range",
    },
    monitoring_warnings: [malicious],
    important_factors: [{
      factor: malicious,
      value: malicious,
      formatted_impact: malicious,
      direction: "positive",
    }],
    location: { formatted_address: malicious, latitude: 13.08, longitude: 80.27 },
    disclaimer: "listing disclaimer",
    inputs: {
      city: "Chennai",
      locality: malicious,
      builtup_area_sqft: 1200,
      bedrooms: 3,
      bathrooms: 2,
      property_type: "Apartment",
    },
  });

  await page.goto("/predict");
  await page.selectOption("#region_id", "in_tn_chennai");
  await page.fill("#indian_locality", malicious);
  await page.click("#predictBtn");

  await expect(page.locator("#resMonitoringWarnings")).toContainText(malicious);
  await expect(page.locator("#resFactorsList")).toContainText(malicious);
  await expect(page.locator("#resSummaryGrid")).toContainText(malicious);
  await expect(page.locator("#resLocationLine")).toContainText(malicious);
  await expect(page.locator("#resultCard img")).toHaveCount(0);
  expect(await page.evaluate(() => window.__estateXss || 0)).toBe(0);
});
