(() => {
  "use strict";
  const root = document.getElementById("academicAdmin");
  if (!root) return;
  const notice = document.getElementById("academicNotice");
  let csrfToken = "";
  const cache = { students: [], teachers: [], classes: [], subjects: [], assignments: [] };
  const labels = { students: "Student", teachers: "Teacher", classes: "Class", subjects: "Subject" };
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  function show(message, type="success") { notice.className = `alert alert-${type}`; notice.textContent = message; }
  function errorMessage(data, status) { return data?.description || data?.message || `Request failed (${status}).`; }
  async function api(path, options={}) {
    const headers = { ...(options.headers || {}) };
    if (options.method && options.method !== "GET") headers["X-CSRF-Token"] = csrfToken;
    if (options.body) headers["Content-Type"] = "application/json";
    const response = await fetch(`/api/admin${path}`, { credentials: "same-origin", ...options, headers });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errorMessage(data, response.status));
    return data;
  }
  function formData(form) {
    const data = Object.fromEntries(new FormData(form).entries());
    delete data.record_id;
    Object.keys(data).forEach(key => { if (data[key] === "") data[key] = null; });
    return data;
  }
  function renderRows(resource, rows) {
    const body = document.getElementById(`${resource}Table`);
    if (!body) return;
    const configs = {
      students: { cols: r => `<td>${r.student_id}</td><td>${escapeHtml(r.full_name)}</td><td>${escapeHtml(r.roll_number)}</td><td>${escapeHtml(r.course)}</td><td>${escapeHtml(r.semester)}</td><td>${r.is_active ? "Active" : "Inactive"}</td><td><button class="btn btn-sm btn-outline-primary" data-edit="students" data-id="${r.student_id}">Edit</button></td>` },
      teachers: { cols: r => `<td>${r.teacher_id}</td><td>${escapeHtml(r.full_name)}</td><td>${escapeHtml(r.employee_id)}</td><td>${escapeHtml(r.department)}</td><td>${escapeHtml(r.email)}</td><td><button class="btn btn-sm btn-outline-primary" data-edit="teachers" data-id="${r.teacher_id}">Edit</button></td>` },
      classes: { cols: r => `<td>${r.class_id}</td><td>${escapeHtml(r.class_name)}</td><td>${escapeHtml(r.semester)}</td><td>${escapeHtml(r.section)}</td><td>${escapeHtml(r.academic_year)}</td><td><button class="btn btn-sm btn-outline-primary" data-edit="classes" data-id="${r.class_id}">Edit</button></td>` },
      subjects: { cols: r => `<td>${r.subject_id}</td><td>${escapeHtml(r.subject_code)}</td><td>${escapeHtml(r.subject_name)}</td><td>${escapeHtml(r.credits)}</td><td><button class="btn btn-sm btn-outline-primary" data-edit="subjects" data-id="${r.subject_id}">Edit</button></td>` }
    };
    body.innerHTML = rows.length ? rows.map(row => `<tr>${configs[resource].cols(row)}</tr>`).join("") : `<tr><td colspan="8" class="text-center text-secondary py-3">No records found.</td></tr>`;
    const count = document.getElementById(`${resource}Count`); if (count) count.textContent = `${rows.length} records`;
  }
  async function load(resource) {
    const data = await api(`/${resource}`);
    cache[resource] = data.items || [];
    // Keep student records in stable numeric ID order, even if an API response
    // is returned in a different order by a future backend change.
    if (resource === "students") {
      cache.students.sort((a, b) => Number(a.student_id) - Number(b.student_id));
    }
    renderRows(resource, cache[resource]);
  }
  async function loadAssignments() {
    const data = await api("/teacher-assignments"); cache.assignments = data.items || [];
    const body = document.getElementById("assignmentsTable");
    body.innerHTML = cache.assignments.length ? cache.assignments.map(r => `<tr><td>${r.assignment_id}</td><td>${escapeHtml(r.teacher_name)} (#${r.teacher_id})</td><td>${escapeHtml(r.subject_name)} (#${r.subject_id})</td><td>${escapeHtml(r.class_name)} Â· Sem ${r.semester} Â· ${escapeHtml(r.section)} (#${r.class_id})</td><td>${escapeHtml(r.academic_year)}</td></tr>`).join("") : '<tr><td colspan="5" class="text-secondary">No assignments found.</td></tr>';
  }
  async function refresh() {
    try { await Promise.all(["students","teachers","classes","subjects"].map(load)); await loadAssignments(); show("Academic records refreshed."); }
    catch (error) { show(error.message, "danger"); }
  }
  const idFields = { students: "student_id", teachers: "teacher_id", classes: "class_id", subjects: "subject_id" };
  document.querySelectorAll("form[data-resource]").forEach(form => {
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const resource = form.dataset.resource, id = form.elements.record_id.value;
      const data = formData(form);
      if (id) { delete data.username; delete data.email; delete data.password; }
      else if (resource === "students" || resource === "teachers") {
        if (!data.password) { show("A temporary password of at least 10 characters is required for new accounts.", "warning"); return; }
      }
      try {
        await api(id ? `/${resource}/${id}` : `/${resource}`, { method: id ? "PUT" : "POST", body: JSON.stringify(data) });
        form.reset(); form.elements.record_id.value = "";
        const title = document.getElementById(`${resource.slice(0,-1)}FormTitle`); if (title) title.textContent = `Add ${labels[resource].toLowerCase()}`;
        show(`${labels[resource]} ${id ? "updated" : "created"} successfully.`); await load(resource);
      } catch (error) { show(error.message, "danger"); }
    });
    form.addEventListener("reset", () => { setTimeout(() => { form.elements.record_id.value = ""; }, 0); });
  });
  document.addEventListener("click", event => {
    const button = event.target.closest("[data-edit]"); if (!button) return;
    const resource = button.dataset.edit, id = Number(button.dataset.id), record = cache[resource].find(r => Number(r[idFields[resource]]) === id);
    if (!record) return;
    const form = document.getElementById(`${resource.slice(0,-1)}Form`);
    if (!form) return;
    form.elements.record_id.value = id;
    Object.keys(record).forEach(key => { if (form.elements[key]) form.elements[key].value = record[key] ?? ""; });
    if (resource === "students" || resource === "teachers") {
      ["username","email","password"].forEach(key => { if (form.elements[key]) form.elements[key].disabled = true; });
    }
    form.scrollIntoView({ behavior: "smooth", block: "center" });
  });
  ["studentForm","teacherForm"].forEach(id => { const form=document.getElementById(id); form?.addEventListener("reset",()=>setTimeout(()=>["username","email","password"].forEach(k=>{if(form.elements[k])form.elements[k].disabled=false;}),0)); });
  document.getElementById("enrollmentForm").addEventListener("submit", async event => {
    event.preventDefault(); const form=event.currentTarget;
    try { await api("/enrollments", {method:"POST",body:JSON.stringify(formData(form))}); form.reset(); show("Student enrollment created."); }
    catch(error){show(error.message,"danger");}
  });
  document.getElementById("assignmentForm").addEventListener("submit", async event => {
    event.preventDefault(); const form=event.currentTarget;
    try { await api("/teacher-assignments", {method:"POST",body:JSON.stringify(formData(form))}); form.reset(); show("Teacher assignment created."); await loadAssignments(); }
    catch(error){show(error.message,"danger");}
  });
  document.getElementById("refreshAcademic").addEventListener("click", async () => { await refresh(); await loadBatches(); });
  (async () => { try { const data=await api("/csrf"); csrfToken=data.csrf_token; await refresh(); await loadBatches(); } catch(error){show(error.message,"danger");} })();
  // Batch management: backed by class_sections so existing enrollment and
  // attendance foreign keys remain unchanged.
  let batchCache = [];
  const batchForm = document.getElementById("batchForm");
  const batchTable = document.getElementById("batchesTable");
  function renderBatches(rows) {
    if (!batchTable) return;
    batchTable.innerHTML = rows.length ? rows.map(r => `<tr>
      <td>${r.batch_id}</td><td>${escapeHtml(r.batch_name)}</td><td>${r.semester}</td>
      <td>${escapeHtml(r.section)}</td><td>${escapeHtml(r.academic_year)}</td>
      <td>${r.student_count}</td><td>${r.teacher_count}</td><td>${r.subject_count}</td>
      <td><button class="btn btn-sm btn-outline-primary" type="button" data-batch-edit="${r.batch_id}">Edit</button></td>
    </tr>`).join("") : '<tr><td colspan="9" class="text-center text-secondary">No batches found.</td></tr>';
    const count = document.getElementById("batchesCount");
    if (count) count.textContent = `${rows.length} batches`;
  }
  async function loadBatches() {
    const data = await api("/batches");
    batchCache = data.items || [];
    renderBatches(batchCache);
  }
  if (batchForm) {
    batchForm.addEventListener("submit", async event => {
      event.preventDefault();
      const id = batchForm.elements.record_id.value;
      const data = formData(batchForm);
      try {
        await api(id ? `/batches/${id}` : "/batches", {
          method: id ? "PUT" : "POST", body: JSON.stringify(data)
        });
        batchForm.reset();
        batchForm.elements.record_id.value = "";
        document.getElementById("batchFormTitle").textContent = "Create batch";
        show(`Batch ${id ? "updated" : "created"} successfully.`);
        await loadBatches();
        await load("classes");
      } catch (error) { show(error.message, "danger"); }
    });
    batchForm.addEventListener("reset", () => setTimeout(() => {
      batchForm.elements.record_id.value = "";
      document.getElementById("batchFormTitle").textContent = "Create batch";
    }, 0));
  }
  document.addEventListener("click", event => {
    const button = event.target.closest("[data-batch-edit]");
    if (!button) return;
    const row = batchCache.find(item => Number(item.batch_id) === Number(button.dataset.batchEdit));
    if (!row || !batchForm) return;
    batchForm.elements.record_id.value = row.batch_id;
    batchForm.elements.batch_name.value = row.batch_name;
    batchForm.elements.semester.value = row.semester;
    batchForm.elements.section.value = row.section;
    batchForm.elements.academic_year.value = row.academic_year;
    document.getElementById("batchFormTitle").textContent = `Edit batch #${row.batch_id}`;
    batchForm.scrollIntoView({behavior:"smooth",block:"center"});
  });
  document.getElementById("batchSearch")?.addEventListener("input", event => {
    const q = event.target.value.trim().toLowerCase();
    renderBatches(batchCache.filter(r =>
      [r.batch_name, r.semester, r.section, r.academic_year].some(v => String(v ?? "").toLowerCase().includes(q))
    ));
  });

})();


