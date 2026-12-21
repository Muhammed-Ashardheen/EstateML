/* Interactive Chart.js visualizations for Analytics, XAI & Live DB History Trends */
document.addEventListener("DOMContentLoaded", async () => {
  const priceCanvas = document.getElementById("priceDistChart");
  if (!priceCanvas || typeof Chart === "undefined") return;

  const charts = [];

  function getThemeColors() {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    return {
      isDark,
      primaryBar: isDark ? "#10B981" : "#059669",
      highlightBar: isDark ? "#34D399" : "#064E3B",
      secondaryBar: isDark ? "#065F46" : "#6EE7B7",
      lineColor: isDark ? "#A7F3D0" : "#064E3B",
      textColor: isDark ? "#A7C4B5" : "#475569",
      gridColor: isDark ? "rgba(167, 243, 208, 0.1)" : "rgba(15, 23, 42, 0.08)",
    };
  }

  function applyChartTheme() {
    const tc = getThemeColors();
    charts.forEach((chart) => {
      if (chart.options.plugins?.legend?.labels) {
        chart.options.plugins.legend.labels.color = tc.textColor;
      }
      Object.values(chart.options.scales || {}).forEach((scale) => {
        if (scale.ticks) scale.ticks.color = tc.textColor;
        if (scale.title) scale.title.color = tc.textColor;
        if (scale.grid) scale.grid.color = tc.gridColor;
      });
      chart.update();
    });
  }

  try {
    const res = await fetch("/api/analytics");
    if (!res.ok) return;
    const payload = await res.json();
    const data = payload.data;
    const tc = getThemeColors();

    // 1. Price Distribution Histogram
    charts.push(
      new Chart(priceCanvas, {
        type: "bar",
        data: {
          labels: data.price_histogram.labels,
          datasets: [
            {
              label: "Properties Count",
              data: data.price_histogram.counts,
              backgroundColor: tc.primaryBar,
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { ticks: { color: tc.textColor }, grid: { color: tc.gridColor } },
            y: {
              beginAtZero: true,
              ticks: { color: tc.textColor },
              grid: { color: tc.gridColor },
              title: { display: true, text: "Properties", color: tc.textColor },
            },
          },
        },
      })
    );

    // 2. Model Comparison Chart
    const modelCompCanvas = document.getElementById("modelCompChart");
    if (modelCompCanvas) {
      const models = data.model_comparison || [];
      charts.push(
        new Chart(modelCompCanvas, {
          type: "bar",
          data: {
            labels: models.map((m) => m.model_name.replace(" Regressor", "")),
            datasets: [
              {
                label: "Validation R²",
                data: models.map((m) => m.validation_metrics.r2),
                backgroundColor: models.map((m) =>
                  m.model_name === data.best_model_name ? tc.highlightBar : tc.secondaryBar
                ),
                yAxisID: "yR2",
                borderRadius: 6,
              },
              {
                label: "Validation RMSE ($k)",
                data: models.map((m) => Number((m.validation_metrics.rmse / 1000).toFixed(2))),
                backgroundColor: "rgba(16, 185, 129, 0.24)",
                borderColor: tc.primaryBar,
                borderWidth: 1.5,
                yAxisID: "yRmse",
                borderRadius: 6,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { labels: { color: tc.textColor } } },
            scales: {
              x: { ticks: { color: tc.textColor }, grid: { color: tc.gridColor } },
              yR2: {
                type: "linear",
                position: "left",
                min: 0,
                max: 1.0,
                ticks: { color: tc.textColor },
                grid: { color: tc.gridColor },
                title: { display: true, text: "Validation R²", color: tc.textColor },
              },
              yRmse: {
                type: "linear",
                position: "right",
                beginAtZero: true,
                ticks: { color: tc.textColor },
                grid: { drawOnChartArea: false },
                title: { display: true, text: "RMSE ($k)", color: tc.textColor },
              },
            },
          },
        })
      );
    }

    // 3. Feature Importance Horizontal Bar
    const featCanvas = document.getElementById("featureImpChart");
    if (featCanvas) {
      const feats = (data.feature_importance || []).slice(0, 10);
      charts.push(
        new Chart(featCanvas, {
          type: "bar",
          data: {
            labels: feats.map((f) => f.label),
            datasets: [
              {
                label: "Relative Importance (%)",
                data: feats.map((f) => f.importance_pct),
                backgroundColor: tc.primaryBar,
                borderRadius: 6,
              },
            ],
          },
          options: {
            indexAxis: "y",
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
              x: {
                beginAtZero: true,
                ticks: { color: tc.textColor },
                grid: { color: tc.gridColor },
                title: { display: true, text: "Permutation Importance (%)", color: tc.textColor },
              },
              y: { ticks: { color: tc.textColor }, grid: { color: tc.gridColor } },
            },
          },
        })
      );
    }

    // 4. Actual vs Predicted Scatter
    const actualPredCanvas = document.getElementById("actualPredChart");
    if (actualPredCanvas) {
      const pts = (data.actual_vs_predicted_samples || []).map((p) => ({
        x: Math.round(p.actual / 1000),
        y: Math.round(p.predicted / 1000),
      }));
      const maxVal = Math.max(...pts.map((p) => Math.max(p.x, p.y)), 400);

      charts.push(
        new Chart(actualPredCanvas, {
          type: "scatter",
          data: {
            datasets: [
              {
                label: "Validation Property ($k)",
                data: pts,
                backgroundColor: "rgba(16, 185, 129, 0.75)",
                pointRadius: 5,
              },
              {
                type: "line",
                label: "Ideal Fit (Actual = Predicted)",
                data: [
                  { x: 50, y: 50 },
                  { x: maxVal, y: maxVal },
                ],
                borderColor: tc.lineColor,
                borderDash: [6, 6],
                borderWidth: 2,
                pointRadius: 0,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { labels: { color: tc.textColor } } },
            scales: {
              x: {
                ticks: { color: tc.textColor },
                grid: { color: tc.gridColor },
                title: { display: true, text: "Actual Price ($k)", color: tc.textColor },
              },
              y: {
                ticks: { color: tc.textColor },
                grid: { color: tc.gridColor },
                title: { display: true, text: "Predicted Price ($k)", color: tc.textColor },
              },
            },
          },
        })
      );
    }

    // 5. Live Database Prediction History Trend Chart
    const histUsdCanvas = document.getElementById("historyTrendUsdChart");
    const histInrCanvas = document.getElementById("historyTrendInrChart");
    const histWrap = document.getElementById("historyChartWrap");
    const histEmpty = document.getElementById("historyChartEmpty");
    const histInrWrap = document.getElementById("historyInrWrap");
    const recentTrend = data.history_analytics?.recent_trend || [];
    if (histUsdCanvas) {
      if (recentTrend.length === 0) {
        histWrap?.classList.add("d-none");
        histEmpty?.classList.remove("d-none");
      } else {
        const usdTrend = recentTrend.filter((r) => r.currency_code === "USD");
        const inrTrend = recentTrend.filter((r) => r.currency_code === "INR");
        if (usdTrend.length) {
        charts.push(
        new Chart(histUsdCanvas, {
            type: "line",
            data: {
            labels: usdTrend.map((r) => `#${r.id} (${r.neighborhood})`),
            datasets: [{
              label: "Predicted Price (USD)",
              data: usdTrend.map((r) => Math.round(r.predicted_price)),
              borderColor: tc.primaryBar,
              backgroundColor: "rgba(16, 185, 129, 0.16)",
              fill: true,
              tension: 0.25,
              pointRadius: 4,
            }],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
            plugins: { legend: { labels: { color: tc.textColor } }, tooltip: { callbacks: { label: (ctx) => `USD ${ctx.parsed.y.toLocaleString()}` } } },
              scales: {
                x: { ticks: { color: tc.textColor }, grid: { color: tc.gridColor } },
                y: {
                  ticks: { color: tc.textColor },
                  grid: { color: tc.gridColor },
                title: { display: true, text: "Predicted Price (USD)", color: tc.textColor },
                },
              },
            },
          })
        );
        }
        if (inrTrend.length && histInrCanvas) {
        histInrWrap?.classList.remove("d-none");
        charts.push(
          new Chart(histInrCanvas, {
            type: "line",
            data: {
              labels: inrTrend.map((r) => `#${r.id} (${r.neighborhood})`),
              datasets: [{
                label: "Predicted Price (INR)",
                data: inrTrend.map((r) => Math.round(r.predicted_price)),
                borderColor: "#F59E0B",
                backgroundColor: "rgba(245, 158, 11, 0.12)",
                fill: true,
                tension: 0.25,
                pointRadius: 4,
              }],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { labels: { color: tc.textColor } }, tooltip: { callbacks: { label: (ctx) => `INR ${ctx.parsed.y.toLocaleString("en-IN")}` } } },
              scales: {
                x: { ticks: { color: tc.textColor }, grid: { color: tc.gridColor } },
                y: {
                  ticks: { color: tc.textColor },
                  grid: { color: tc.gridColor },
                  title: { display: true, text: "Predicted Price (INR)", color: tc.textColor },
                },
              },
            },
          })
        );
        }
      }
    }

    window.addEventListener("estateml:themechange", applyChartTheme);
  } catch (err) {
    console.error("Failed to initialize dashboard charts:", err);
  }
});
