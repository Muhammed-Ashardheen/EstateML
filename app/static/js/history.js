/* Prediction History filtering & CSRF-protected deletion */
document.addEventListener("DOMContentLoaded", () => {
  const searchInput = document.getElementById("historySearch");
  const alertBox = document.getElementById("historyAlert");

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      const q = searchInput.value.trim().toLowerCase();
      document.querySelectorAll("#historyTable tbody tr").forEach((row) => {
        row.style.display = row.textContent.toLowerCase().includes(q) ? "" : "none";
      });
    });
  }

  document.querySelectorAll(".delete-history-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.id;
      btn.disabled = true;
      try {
        const headers = window.EstateMLSecurity
          ? window.EstateMLSecurity.buildHeaders({ Accept: "application/json" })
          : { Accept: "application/json" };
        const res = await fetch(`/api/history/${id}`, {
          method: "DELETE",
          headers,
        });
        const payload = await res.json();
        if (!res.ok) {
          throw new Error(payload.message || "Failed to delete record.");
        }
        const row = document.querySelector(`tr[data-record-id="${id}"]`);
        if (row) row.remove();
        const remainingRows = document.querySelectorAll("#historyTable tbody tr").length;
        if (remainingRows === 0) {
          const card = document.querySelector("#historyTable")?.closest(".saas-card");
          if (card) {
            card.innerHTML = `
              <div class="text-center py-5">
                <span class="brand-icon mx-auto mb-3" style="width:54px;height:54px;font-size:1.4rem;"><i class="bi bi-clock-history"></i></span>
                <h5 class="mt-2 fw-bold text-forest">No Predictions Recorded Yet</h5>
                <p class="text-muted">Run a house price prediction to see it logged here with full location and model metadata.</p>
                <a href="/predict" class="btn btn-primary-saas">Estimate a Property</a>
              </div>`;
          }
        }
        if (alertBox) {
          alertBox.className = "alert alert-mint";
          alertBox.textContent = `Deleted prediction record #${id}.`;
          alertBox.classList.remove("d-none");
        }
      } catch (err) {
        btn.disabled = false;
        if (alertBox) {
          alertBox.className = "alert alert-danger";
          alertBox.textContent = err.message;
          alertBox.classList.remove("d-none");
        }
      }
    });
  });
});
