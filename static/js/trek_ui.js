document.addEventListener("DOMContentLoaded", function () {
  const searchInput = document.getElementById("trekSearch");
  const cards = Array.from(document.querySelectorAll(".trek-card"));
  if (!searchInput || !cards.length) return;

  searchInput.addEventListener("input", function () {
    const query = searchInput.value.trim().toLowerCase();
    cards.forEach(function (card) {
      const text = card.textContent.toLowerCase();
      card.style.display = !query || text.includes(query) ? "" : "none";
    });
  });
});
