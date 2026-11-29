(() => {
  const bell = document.getElementById("notificationBell");
  const panel = document.getElementById("notificationPanel");
  const list = document.getElementById("notificationList");
  const count = document.getElementById("notificationCount");
  const summary = document.getElementById("notificationSummary");
  const markAll = document.getElementById("notificationMarkAll");
  if (!bell || !panel || !list) return;
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>\"']/g, (ch) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const dateLabel = (value) => { if (!value) return ""; const d = new Date(value); return Number.isNaN(d.getTime()) ? "" : d.toLocaleString(); };
  let loaded = false;
  async function loadNotifications() {
    try {
      const response = await fetch("/api/notifications", {headers:{"Accept":"application/json"}, credentials:"same-origin"});
      if (!response.ok) throw new Error("load failed");
      const data = await response.json();
      const unread = Number(data.unread_count || 0);
      count.hidden = unread < 1; count.textContent = unread > 99 ? "99+" : String(unread);
      summary.textContent = unread ? `${unread} unread` : "You're all caught up";
      const items = Array.isArray(data.notifications) ? data.notifications : [];
      if (!items.length) { list.innerHTML = '<div class="notification-empty"><i class="bi bi-bell-slash"></i><strong>No notifications yet</strong><span>Updates will appear here.</span></div>'; }
      else { list.innerHTML = items.map((item) => `<article class="notification-item ${item.is_read ? "is-read" : "is-unread"}" data-id="${Number(item.notification_id)}"><span class="notification-type-icon"><i class="bi ${item.notification_type === "warning" ? "bi-exclamation-triangle" : item.notification_type === "attendance" ? "bi-calendar-check" : item.notification_type === "ai_insight" ? "bi-stars" : "bi-info-circle"}"></i></span><div class="notification-copy"><strong>${escapeHtml(item.title)}</strong><p>${escapeHtml(item.message)}</p><small>${escapeHtml(dateLabel(item.created_at))}</small></div>${item.is_read ? "" : `<button type="button" class="notification-read" data-read-id="${Number(item.notification_id)}" aria-label="Mark as read"><i class="bi bi-check2"></i></button>`}</article>`).join(""); }
      loaded = true;
    } catch (_) { list.innerHTML = '<div class="notification-empty">Could not load notifications. Please refresh.</div>'; }
  }
  async function markRead(id) {
    const response = await fetch(`/api/notifications/${encodeURIComponent(id)}/read`, {method:"POST", headers:{"X-CSRF-Token":csrf,"Accept":"application/json"}, credentials:"same-origin"});
    if (!response.ok) throw new Error("update failed");
    await loadNotifications();
  }
  bell.addEventListener("click", async () => {
    const opening = panel.hidden; panel.hidden = !opening; bell.setAttribute("aria-expanded", String(opening));
    if (opening || !loaded) await loadNotifications();
  });
  list.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-read-id]"); if (!button) return;
    button.disabled = true; try { await markRead(button.dataset.readId); } catch (_) { button.disabled = false; }
  });
  markAll?.addEventListener("click", async () => {
    markAll.disabled = true;
    try { const response = await fetch("/api/notifications/read-all", {method:"POST",headers:{"X-CSRF-Token":csrf,"Accept":"application/json"},credentials:"same-origin"}); if (!response.ok) throw new Error("update failed"); await loadNotifications(); } catch (_) { /* leave the current list intact */ } finally { markAll.disabled = false; }
  });
  document.addEventListener("click", (event) => { if (!event.target.closest("#notificationWrap") && !panel.hidden) { panel.hidden = true; bell.setAttribute("aria-expanded", "false"); } });
  loadNotifications();
  window.setInterval(loadNotifications, 60000);
})();
