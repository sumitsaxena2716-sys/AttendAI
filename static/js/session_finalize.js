(() => {
  "use strict";
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;
  if (!csrf) return;
  const endpoint = "/teacher/sessions/finalize-expired";
  const poll = () => fetch(endpoint, { method: "POST", headers: { "X-CSRF-Token": csrf } }).catch(() => {});
  poll();
  window.setInterval(poll, 30000);
})();
