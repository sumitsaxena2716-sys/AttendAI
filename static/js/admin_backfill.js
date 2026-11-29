(() => {
  "use strict";
  const search = document.getElementById("rosterSearch");
  const table = document.getElementById("rosterTable");
  if (!search || !table) return;
  search.addEventListener("input", () => {
    const query = search.value.trim().toLowerCase();
    table.querySelectorAll("tbody tr").forEach((row) => {
      row.hidden = !row.textContent.toLowerCase().includes(query);
    });
  });
})();
