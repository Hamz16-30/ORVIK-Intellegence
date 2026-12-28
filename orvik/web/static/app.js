/* ORVIK Intelligence — plain JS client wired to live FastAPI DSA endpoints.
 * Strict security: escape all scraped/database text before inserting into HTML.
 */
(function () {
  "use strict";

  const state = {
    view: "companies",
    companies: { q: "", country: "", category: "", lead_stage: "", min_quality: "", sort_by: "quality_score", sort_dir: "desc", algorithm: "merge", page: 1, page_size: 25 },
    search: { q: "", entity: "all", country: "", min_quality: "" },
    crawlerTimer: null,
  };

  function esc(val) {
    return String(val ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  function showToast(msg, isError = false) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.className = isError ? "toast error" : "toast";
    setTimeout(() => el.classList.add("hidden"), 3200);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    const contentType = res.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await res.json() : await res.text();
    if (!res.ok) {
      const msg = data?.error?.message || `HTTP ${res.status}`;
      throw new Error(msg);
    }
    return data;
  }

  function qualityMeter(score) {
    const n = Number(score || 0);
    const cls = n >= 75 ? "good" : n >= 45 ? "mid" : "low";
    return `<span class="meter tabular"><span class="meter-bar"><span class="meter-fill ${cls}" style="width:${Math.max(0, Math.min(100, n))}%"></span></span><span>${n}</span></span>`;
  }

  function statusBadge(status) {
    const s = String(status || "").toLowerCase();
    const map = {
      completed: "badge-green",
      running: "badge-blue",
      queued: "badge-gray",
      paused: "badge-amber",
      stopped: "badge-gray",
      failed: "badge-red",
    };
    return `<span class="badge ${map[s] || "badge-gray"}">${esc(status)}</span>`;
  }

  async function refreshHealth() {
    try {
      const h = await api("/api/health");
      document.getElementById("healthBadge").textContent = `${h.companies.toLocaleString()} records`;
      document.getElementById("healthBadge").className = "badge badge-teal tabular";
    } catch {
      document.getElementById("healthBadge").textContent = "Offline";
      document.getElementById("healthBadge").className = "badge badge-red";
    }
  }

  function setActiveNav(view) {
    state.view = view;
    if (state.crawlerTimer) {
      clearInterval(state.crawlerTimer);
      state.crawlerTimer = null;
    }
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
    renderView();
  }

  async function renderView() {
    const root = document.getElementById("viewRoot");
    root.innerHTML = `<div class="card"><div class="empty-state">Loading ${esc(state.view)}...</div></div>`;
    try {
      if (state.view === "companies") await renderCompanies(root);
      else if (state.view === "crawler") await renderCrawler(root);
      else if (state.view === "search") await renderSearch(root);
      else if (state.view === "performance") await renderPerformance(root);
      else if (state.view === "relationships") await renderRelationships(root);
      else if (state.view === "overview") await renderOverview(root);
      else if (state.view === "quality") await renderQuality(root);
      else if (state.view === "leads") await renderLeads(root);
      else if (state.view === "scheduler") await renderScheduler(root);
      else if (state.view === "timeline") await renderTimeline(root);
      else if (state.view === "campaigns") await renderCampaigns(root);
      else if (state.view === "collections") await renderCollections(root);
      else if (state.view === "analyzer") await renderAnalyzer(root);
    } catch (err) {
      root.innerHTML = `<div class="card"><div class="empty-state" style="color:var(--error)">Error: ${esc(err.message)}</div></div>`;
    }
  }

  // ------------------------------------------------------------------
  // 1. Companies + Company Profile Drawer
  // ------------------------------------------------------------------
  async function renderCompanies(root) {
    const p = state.companies;
    const params = new URLSearchParams();
    Object.entries(p).forEach(([k, v]) => { if (v !== "" && v !== null) params.set(k, String(v)); });
    const data = await api(`/api/companies?${params.toString()}`);
    const st = data.sort_stats || {};

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Company Directory</h1>
          <p class="page-sub">Indexed with hand-written DynamicArray, InvertedIndex, AVLTree, and ${esc(st.algorithm || "merge")} sort (${esc(st.comparisons ?? 0)} comparisons, ${esc(st.moves ?? 0)} moves).</p>
        </div>
        <div class="btn-row">
          <button class="btn" id="btnSaveCol">Save Collection</button>
          <button class="btn" id="btnAddCompany">Add Company</button>
          <a class="btn" href="/api/export?format=json&q=${encodeURIComponent(p.q)}&country=${encodeURIComponent(p.country)}">Export JSON</a>
          <a class="btn btn-primary" href="/api/export?format=csv&q=${encodeURIComponent(p.q)}&country=${encodeURIComponent(p.country)}">Export CSV</a>
        </div>
      </div>

      <div class="card card-tight">
        <div class="toolbar">
          <input class="input" id="cmpQ" placeholder="Search name, domain, city..." value="${esc(p.q)}" style="min-width:220px;" />
          <input class="input" id="cmpCountry" placeholder="Country (e.g. DE, UK)" value="${esc(p.country)}" style="width:150px;" />
          <input class="input" id="cmpMinQ" type="number" min="0" max="100" placeholder="Min quality" value="${esc(p.min_quality)}" style="width:110px;" />
          <select class="select" id="cmpSortBy">
            <option value="quality_score" ${p.sort_by === "quality_score" ? "selected" : ""}>Sort: Quality</option>
            <option value="lead_score" ${p.sort_by === "lead_score" ? "selected" : ""}>Sort: Lead Score</option>
            <option value="name" ${p.sort_by === "name" ? "selected" : ""}>Sort: Name</option>
            <option value="country" ${p.sort_by === "country" ? "selected" : ""}>Sort: Country</option>
          </select>
          <select class="select" id="cmpSortDir">
            <option value="desc" ${p.sort_dir === "desc" ? "selected" : ""}>Desc</option>
            <option value="asc" ${p.sort_dir === "asc" ? "selected" : ""}>Asc</option>
          </select>
          <select class="select" id="cmpAlgo">
            <option value="merge" ${p.algorithm === "merge" ? "selected" : ""}>Algo: Merge (stable)</option>
            <option value="quick" ${p.algorithm === "quick" ? "selected" : ""}>Algo: Quick (3-way)</option>
            <option value="heap" ${p.algorithm === "heap" ? "selected" : ""}>Algo: Heap</option>
            <option value="shell" ${p.algorithm === "shell" ? "selected" : ""}>Algo: Shell</option>
            <option value="counting" ${p.algorithm === "counting" ? "selected" : ""}>Algo: Counting (int)</option>
            <option value="radix" ${p.algorithm === "radix" ? "selected" : ""}>Algo: Radix (int)</option>
            <option value="insertion" ${p.algorithm === "insertion" ? "selected" : ""}>Algo: Insertion (cap 2k)</option>
            <option value="selection" ${p.algorithm === "selection" ? "selected" : ""}>Algo: Selection (cap 2k)</option>
            <option value="bubble" ${p.algorithm === "bubble" ? "selected" : ""}>Algo: Bubble (cap 2k)</option>
          </select>
          <button class="btn btn-primary" id="cmpApply">Apply</button>
        </div>
        ${st.capped && st.note ? `<div style="padding:10px 20px; background:var(--warning-subtle); color:var(--on-warning-subtle); border-bottom:1px solid var(--border); font-size:13px;"><strong>Sort notice:</strong> ${esc(st.note)}</div>` : ""}

        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Company</th>
                <th>Domain</th>
                <th>Category</th>
                <th>HQ Location</th>
                <th>Quality</th>
                <th>Stage</th>
                <th>Profile</th>
              </tr>
            </thead>
            <tbody>
              ${data.items.length === 0
                ? `<tr><td colspan="7"><div class="empty-state">No companies found. Use <strong>Import CSV</strong> above or click <strong>Add Company</strong>.</div></td></tr>`
                : data.items.map((c) => `
                  <tr>
                    <td><strong>${esc(c.name)}</strong><div class="mono muted">${esc(c.id)}</div></td>
                    <td class="mono">${esc(c.domain || "—")}</td>
                    <td>${esc(c.category || "—")}</td>
                    <td>${esc([c.city, c.country].filter(Boolean).join(", ") || "—")}</td>
                    <td>${qualityMeter(c.quality_score)}</td>
                    <td><span class="badge ${c.lead_stage === "Qualified" ? "badge-green" : "badge-blue"}">${esc(c.lead_stage)}</span></td>
                    <td><button class="btn btn-sm" data-inspect="${esc(c.id)}">Inspect</button></td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>

        <div class="pagination">
          <span class="tabular">Page ${data.page} of ${data.total_pages} · ${data.total.toLocaleString()} total</span>
          <div class="btn-row">
            <button class="btn btn-sm" id="pgPrev" ${data.page <= 1 ? "disabled" : ""}>Previous</button>
            <button class="btn btn-sm" id="pgNext" ${data.page >= data.total_pages ? "disabled" : ""}>Next</button>
          </div>
        </div>
      </div>

      <div id="addCmpBox" class="card hidden" style="margin-top:16px;">
        <h3 class="card-title" style="margin-bottom:12px;">Add Company Record</h3>
        <div class="btn-row">
          <input class="input" id="newName" placeholder="Company Name *" />
          <input class="input" id="newWebsite" placeholder="Website (e.g. https://example.com)" />
          <input class="input" id="newCat" placeholder="Category" />
          <input class="input" id="newCity" placeholder="City" />
          <input class="input" id="newCountry" placeholder="Country" />
          <input class="input" id="newPhone" placeholder="Phone" />
          <input class="input" id="newEmail" placeholder="Email" />
          <button class="btn btn-primary" id="saveNewCmp">Save</button>
          <button class="btn" id="cancelNewCmp">Cancel</button>
        </div>
      </div>
    `;

    const apply = () => {
      state.companies.q = document.getElementById("cmpQ").value.trim();
      state.companies.country = document.getElementById("cmpCountry").value.trim();
      state.companies.min_quality = document.getElementById("cmpMinQ").value.trim();
      state.companies.sort_by = document.getElementById("cmpSortBy").value;
      state.companies.sort_dir = document.getElementById("cmpSortDir").value;
      state.companies.algorithm = document.getElementById("cmpAlgo").value;
      state.companies.page = 1;
      renderCompanies(root);
    };
    document.getElementById("cmpApply").onclick = apply;
    document.getElementById("cmpQ").onkeydown = (e) => { if (e.key === "Enter") apply(); };
    document.getElementById("pgPrev").onclick = () => { state.companies.page -= 1; renderCompanies(root); };
    document.getElementById("pgNext").onclick = () => { state.companies.page += 1; renderCompanies(root); };
    document.getElementById("btnSaveCol").onclick = async () => {
      const name = prompt("Name for this saved collection:");
      if (!name || !name.trim()) return;
      try {
        await api("/api/collections", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: name.trim(),
            description: `Saved filter (${data.total} matches)`,
            company_ids: data.items.map((c) => c.id),
            query: { q: p.q, country: p.country, min_quality: p.min_quality },
          }),
        });
        showToast("Collection saved.");
      } catch (e) {
        showToast(e.message, true);
      }
    };
    document.getElementById("btnAddCompany").onclick = () => document.getElementById("addCmpBox").classList.toggle("hidden");
    document.getElementById("cancelNewCmp").onclick = () => document.getElementById("addCmpBox").classList.add("hidden");
    document.getElementById("saveNewCmp").onclick = async () => {
      try {
        await api("/api/companies", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: document.getElementById("newName").value,
            website: document.getElementById("newWebsite").value,
            category: document.getElementById("newCat").value,
            city: document.getElementById("newCity").value,
            country: document.getElementById("newCountry").value,
            phone: document.getElementById("newPhone").value,
            email: document.getElementById("newEmail").value,
          }),
        });
        showToast("Company added and indexed.");
        refreshHealth();
        renderCompanies(root);
      } catch (e) {
        showToast(e.message, true);
      }
    };
    root.querySelectorAll("[data-inspect]").forEach((btn) => {
      btn.onclick = () => openProfile(btn.dataset.inspect);
    });
  }

  async function openProfile(companyId) {
    const drawer = document.getElementById("profileDrawer");
    const body = document.getElementById("drawerBody");
    document.getElementById("drawerTitle").textContent = "Loading profile...";
    body.innerHTML = `<div class="empty-state">Loading...</div>`;
    drawer.classList.remove("hidden");
    try {
      const data = await api(`/api/companies/${encodeURIComponent(companyId)}`);
      const c = data.company;
      const rel = data.relationships || { nodes: [], edges: [] };
      document.getElementById("drawerTitle").textContent = c.name;
      body.innerHTML = `
        <div class="btn-row" style="margin-bottom:16px;">
          <span class="badge badge-blue">Quality: ${c.quality_score}</span>
          <span class="badge badge-teal">Lead Score: ${c.lead_score}</span>
          <span class="badge badge-gray">${esc(c.lead_stage)}</span>
        </div>
        <dl class="kv">
          <dt>ID</dt><dd class="mono">${esc(c.id)}</dd>
          <dt>Domain</dt><dd class="mono">${esc(c.domain || "—")}</dd>
          <dt>Category</dt><dd>${esc(c.category || "—")}</dd>
          <dt>Location</dt><dd>${esc([c.address, c.city, c.postcode, c.country].filter(Boolean).join(", ") || "—")}</dd>
          <dt>Phone</dt><dd>${esc(c.phone || "—")}</dd>
          <dt>Email</dt><dd>${esc(c.email || "—")}</dd>
          <dt>Source</dt><dd>${esc(c.source_name || "—")} · <span class="mono">${esc(c.fetched_at || "")}</span></dd>
          <dt>Reg No.</dt><dd class="mono">${esc(c.reg_no || "—")}</dd>
          <dt>Brand</dt><dd>${esc(c.brand || "—")}</dd>
        </dl>
        <div class="card" style="padding:14px; margin-bottom:16px;">
          <div class="card-title" style="margin-bottom:8px;">Update Lead Stage</div>
          <div class="btn-row">
            ${["New", "Enriched", "Qualified", "Contacted"].map((st) => `
              <button class="btn btn-sm ${c.lead_stage === st ? "btn-primary" : ""}" data-stage="${st}">${st}</button>
            `).join("")}
          </div>
        </div>
        <div class="card" style="padding:14px;">
          <div class="card-title" style="margin-bottom:8px;">Evidence-Backed Links (${rel.edges.length})</div>
          ${rel.edges.length === 0
            ? `<div class="muted" style="font-size:12px;">No shared-address, shared-domain, or brand links found yet.</div>`
            : rel.edges.map((e) => `<div style="font-size:12px; margin-bottom:6px;"><span class="badge badge-teal">${esc(e.edge_type)}</span> ${esc(e.evidence)}</div>`).join("")}
        </div>
      `;
      body.querySelectorAll("[data-stage]").forEach((btn) => {
        btn.onclick = async () => {
          try {
            await api(`/api/companies/${encodeURIComponent(c.id)}`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ lead_stage: btn.dataset.stage }),
            });
            showToast(`Stage updated to ${btn.dataset.stage}`);
            openProfile(c.id);
            if (state.view === "companies") renderView();
          } catch (e) {
            showToast(e.message, true);
          }
        };
      });
    } catch (e) {
      body.innerHTML = `<div class="empty-state" style="color:var(--error)">${esc(e.message)}</div>`;
    }
  }

  // ------------------------------------------------------------------
  // 2. Web Crawler
  // ------------------------------------------------------------------
  async function renderCrawler(root) {
    const data = await api("/api/crawler/jobs");
    const jobs = data.items || [];
    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Web Crawler Operations</h1>
          <p class="page-sub">Background crawler backed by hand-written Queue (BFS), Stack (DFS), and HashSet (visited URLs). Private/local IPs blocked.</p>
        </div>
      </div>

      <div class="card" style="margin-bottom:16px;">
        <h3 class="card-title" style="margin-bottom:12px;">Dispatch Crawl Job</h3>
        <div class="btn-row">
          <input class="input" id="crawlSeed" placeholder="https://example.com" style="min-width:280px;" />
          <select class="select" id="crawlMode">
            <option value="bfs">BFS (Queue)</option>
            <option value="dfs">DFS (Stack)</option>
          </select>
          <input class="input" id="crawlDepth" type="number" min="0" max="5" value="1" style="width:90px;" title="Max depth" />
          <input class="input" id="crawlMaxPages" type="number" min="1" max="200" value="10" style="width:100px;" title="Max pages" />
          <button class="btn btn-primary" id="crawlStart">Dispatch Job</button>
        </div>
      </div>

      <div class="card card-tight">
        <div class="card-header"><h3 class="card-title">Crawl Jobs (${jobs.length})</h3><button class="btn btn-sm" id="crawlRefresh">Refresh</button></div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Job ID</th><th>Seed URL</th><th>Mode</th><th>Status</th><th>Fetched / Failed</th><th>Frontier</th><th>Controls</th></tr>
            </thead>
            <tbody>
              ${jobs.length === 0
                ? `<tr><td colspan="7"><div class="empty-state">No crawl jobs dispatched yet.</div></td></tr>`
                : jobs.map((j) => `
                  <tr>
                    <td class="mono">${esc(j.id)}</td>
                    <td class="mono">${esc(j.seed_url)}</td>
                    <td><span class="badge badge-gray">${esc(j.mode.toUpperCase())}</span></td>
                    <td>${statusBadge(j.status)}</td>
                    <td class="tabular">${j.pages_fetched} / ${j.pages_failed}</td>
                    <td class="tabular">${j.frontier_size}</td>
                    <td>
                      <div class="btn-row">
                        ${j.status === "running" ? `<button class="btn btn-sm" data-job="${esc(j.id)}" data-act="pause">Pause</button>` : ""}
                        ${j.status === "paused" ? `<button class="btn btn-sm btn-primary" data-job="${esc(j.id)}" data-act="resume">Resume</button>` : ""}
                        ${(j.status === "running" || j.status === "paused") ? `<button class="btn btn-sm btn-danger" data-job="${esc(j.id)}" data-act="stop">Stop</button>` : ""}
                      </div>
                    </td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    document.getElementById("crawlStart").onclick = async () => {
      const seed = document.getElementById("crawlSeed").value.trim();
      if (!seed) return showToast("Enter a seed URL.", true);
      try {
        await api("/api/crawler/jobs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            seed_url: seed,
            mode: document.getElementById("crawlMode").value,
            max_depth: Number(document.getElementById("crawlDepth").value || 1),
            max_pages: Number(document.getElementById("crawlMaxPages").value || 10),
          }),
        });
        showToast("Crawl job dispatched.");
        renderCrawler(root);
      } catch (e) {
        showToast(e.message, true);
      }
    };
    document.getElementById("crawlRefresh").onclick = () => renderCrawler(root);
    root.querySelectorAll("[data-act]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await api(`/api/crawler/jobs/${encodeURIComponent(btn.dataset.job)}/${btn.dataset.act}`, { method: "POST" });
          showToast(`Job ${btn.dataset.act} requested.`);
          renderCrawler(root);
        } catch (e) {
          showToast(e.message, true);
        }
      };
    });
  }

  // ------------------------------------------------------------------
  // 3. Global Search
  // ------------------------------------------------------------------
  async function renderSearch(root) {
    const s = state.search;
    const params = new URLSearchParams();
    if (s.q) params.set("q", s.q);
    params.set("entity", s.entity);
    if (s.country) params.set("country", s.country);
    if (s.min_quality) params.set("min_quality", s.min_quality);
    const data = await api(`/api/search?${params.toString()}`);
    const counts = data.counts || { all: 0, companies: 0, leads: 0, domains: 0 };

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Global Search</h1>
          <p class="page-sub">Inverted index full-text lookup combined with boolean FilterTree and AVL numeric range index.</p>
        </div>
      </div>
      <div class="card card-tight">
        <div class="toolbar">
          <input class="input" id="gsQ" placeholder="Search keywords..." value="${esc(s.q)}" style="min-width:260px;" />
          <input class="input" id="gsCountry" placeholder="Country" value="${esc(s.country)}" style="width:130px;" />
          <input class="input" id="gsMinQ" type="number" min="0" max="100" placeholder="Min quality" value="${esc(s.min_quality)}" style="width:120px;" />
          <button class="btn btn-primary" id="gsRun">Run Query</button>
        </div>
        <div class="toolbar" style="background:#fff;">
          ${[["all", "All"], ["companies", "Companies"], ["leads", "Leads"], ["domains", "Domains"]].map(([k, label]) => `
            <button class="btn btn-sm ${s.entity === k ? "btn-primary" : ""}" data-entity="${k}">${label} (${counts[k] ?? 0})</button>
          `).join("")}
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Name / Domain</th><th>Category / Country</th><th>Score</th><th>Action</th></tr></thead>
            <tbody>
              ${data.items.length === 0
                ? `<tr><td colspan="4"><div class="empty-state">No matches for this query.</div></td></tr>`
                : data.items.map((it) => `
                  <tr>
                    <td><strong>${esc(it.name || it.domain)}</strong><div class="mono muted">${esc(it.domain || it.id || "")}</div></td>
                    <td>${esc(it.category || it.country || "—")}</td>
                    <td>${it.quality_score !== undefined ? qualityMeter(it.quality_score) : "—"}</td>
                    <td><button class="btn btn-sm" data-open="${esc(it.id || it.company_id)}">Inspect</button></td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    const run = () => {
      state.search.q = document.getElementById("gsQ").value.trim();
      state.search.country = document.getElementById("gsCountry").value.trim();
      state.search.min_quality = document.getElementById("gsMinQ").value.trim();
      renderSearch(root);
    };
    document.getElementById("gsRun").onclick = run;
    document.getElementById("gsQ").onkeydown = (e) => { if (e.key === "Enter") run(); };
    root.querySelectorAll("[data-entity]").forEach((b) => {
      b.onclick = () => { state.search.entity = b.dataset.entity; renderSearch(root); };
    });
    root.querySelectorAll("[data-open]").forEach((b) => {
      b.onclick = () => openProfile(b.dataset.open);
    });
  }

  // ------------------------------------------------------------------
  // 4. Performance Lab (Real Sorting Algorithm Benchmarks)
  // ------------------------------------------------------------------
  async function renderPerformance(root, runNow = false, dist = "random") {
    const data = await api(`/api/bench/sorting?run=${runNow ? "true" : "false"}&distribution=${encodeURIComponent(dist)}&sizes=200,800,2500&repeats=3`);
    const rows = data.results || [];
    const maxSizeRows = rows.filter((r) => r.size === 2500 && !r.capped);
    const maxMs = Math.max(1, ...maxSizeRows.map((r) => r.median_ms || 0));

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Performance Lab</h1>
          <p class="page-sub">Live median benchmarks for all 9 hand-written sorting algorithms. O(n²) sorts are capped above 2,000 items.</p>
        </div>
        <div class="btn-row">
          <select class="select" id="benchDist">
            ${["random", "sorted", "reversed", "repeated"].map((d) => `<option value="${d}" ${dist === d ? "selected" : ""}>${d}</option>`).join("")}
          </select>
          <button class="btn btn-primary" id="benchRun">Run Benchmark</button>
        </div>
      </div>

      <div class="card" style="margin-bottom:16px;">
        <h3 class="card-title" style="margin-bottom:12px;">Median Runtime at n = 2,500 (${esc(dist)})</h3>
        ${maxSizeRows.map((r) => `
          <div class="bar-row">
            <span class="mono">${esc(r.algorithm)}</span>
            <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, (r.median_ms / maxMs) * 100)}%"></div></div>
            <span class="tabular" style="text-align:right;">${r.median_ms.toFixed(2)} ms</span>
          </div>
        `).join("")}
      </div>

      <div class="card card-tight">
        <div class="card-header"><h3 class="card-title">Detailed Results</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Algorithm</th><th>Size (n)</th><th>Distribution</th><th>Median (ms)</th><th>Comparisons</th><th>Moves</th><th>Status</th></tr></thead>
            <tbody>
              ${rows.map((r) => `
                <tr>
                  <td class="mono">${esc(r.algorithm)}</td>
                  <td class="tabular">${r.size.toLocaleString()}</td>
                  <td>${esc(r.distribution)}</td>
                  <td class="tabular">${r.capped ? "—" : r.median_ms.toFixed(3)}</td>
                  <td class="tabular">${r.capped ? "—" : r.comparisons.toLocaleString()}</td>
                  <td class="tabular">${r.capped ? "—" : r.moves.toLocaleString()}</td>
                  <td>${r.capped ? `<span class="badge badge-amber">Capped</span>` : `<span class="badge badge-green">Measured</span>`}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    document.getElementById("benchRun").onclick = () => {
      renderPerformance(root, true, document.getElementById("benchDist").value);
    };
  }

  // ------------------------------------------------------------------
  // 5. Company Relationships (Evidence-Labeled Graph)
  // ------------------------------------------------------------------
  async function renderRelationships(root, centerId = "") {
    const data = await api(`/api/relationships${centerId ? `?center_id=${encodeURIComponent(centerId)}` : ""}`);
    const nodes = data.nodes || [];
    const edges = data.edges || [];
    const width = 760, height = 420, cx = width / 2, cy = height / 2, rad = 145;
    const pos = {};
    nodes.forEach((n, idx) => {
      if (n.is_center) pos[n.id] = { x: cx, y: cy };
      else {
        const angle = (2 * Math.PI * idx) / Math.max(1, nodes.length);
        pos[n.id] = { x: cx + rad * Math.cos(angle), y: cy + rad * Math.sin(angle) };
      }
    });

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Company Relationships</h1>
          <p class="page-sub">Adjacency-list graph built strictly from shared evidence (${data.total_nodes} nodes, ${data.total_edges} edges, ${data.component_count} components). Shared address is never labeled as ownership.</p>
        </div>
      </div>
      <div class="grid-2">
        <div class="card">
          <h3 class="card-title" style="margin-bottom:10px;">BFS Subgraph View</h3>
          ${nodes.length === 0
            ? `<div class="empty-state">No graph data yet. Import companies to populate relationships.</div>`
            : `<svg class="graph-canvas" viewBox="0 0 ${width} ${height}">
                ${edges.map((e) => {
                  const a = pos[e.source], b = pos[e.target];
                  if (!a || !b) return "";
                  return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="#94A3B8" stroke-width="1.5" />`;
                }).join("")}
                ${nodes.map((n) => {
                  const p = pos[n.id];
                  return `<g style="cursor:pointer;" data-node="${esc(n.id)}">
                    <circle cx="${p.x}" cy="${p.y}" r="${n.is_center ? 16 : 11}" fill="${n.is_center ? "#2563EB" : "#0D9488"}" />
                    <text x="${p.x}" y="${p.y + (n.is_center ? 30 : 24)}" text-anchor="middle" font-size="11" fill="#111827">${esc(n.name.slice(0, 22))}</text>
                  </g>`;
                }).join("")}
              </svg>`}
        </div>
        <div class="card card-tight">
          <div class="card-header"><h3 class="card-title">Evidence Edges (${edges.length})</h3></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Edge Type</th><th>Evidence</th></tr></thead>
              <tbody>
                ${edges.length === 0
                  ? `<tr><td colspan="2"><div class="empty-state">No evidence edges around this node.</div></td></tr>`
                  : edges.map((e) => `<tr><td><span class="badge badge-teal">${esc(e.edge_type)}</span></td><td class="mono">${esc(e.evidence)}</td></tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;
    root.querySelectorAll("[data-node]").forEach((g) => {
      g.onclick = () => renderRelationships(root, g.dataset.node);
    });
  }

  // ------------------------------------------------------------------
  // Extended Views (Overview, Data Quality, Leads, Scheduler, Timeline)
  // ------------------------------------------------------------------
  async function renderOverview(root) {
    const s = await api("/api/stats");
    const topCats = (s.by_category || []).slice(0, 6);
    const maxCat = Math.max(1, ...topCats.map((r) => r.count));
    const topCountries = (s.by_country || []).slice(0, 6);
    const maxCountry = Math.max(1, ...topCountries.map((r) => r.count));
    const recentCamps = s.recent_campaigns || [];
    const recentEvs = s.recent_events || [];

    root.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">Intelligence Overview</h1>
          <p class="page-sub">Live metrics computed from stored records via hand-written HashTable aggregates.</p>
        </div>
        <div class="btn-row">
          <button class="btn" id="ovNewCamp">New Campaign</button>
          <a class="btn btn-primary" href="/api/export?format=csv">Export CSV</a>
        </div>
      </div>

      <div class="grid-5">
        <div class="card"><div class="kpi-label">Total companies discovered</div><div class="kpi-value tabular">${s.total_companies.toLocaleString()}</div></div>
        <div class="card"><div class="kpi-label">Active campaigns</div><div class="kpi-value tabular">${(s.active_campaigns ?? 0).toLocaleString()}</div></div>
        <div class="card"><div class="kpi-label">Qualified leads</div><div class="kpi-value tabular">${(s.qualified_leads ?? 0).toLocaleString()}</div></div>
        <div class="card"><div class="kpi-label">Successful crawls</div><div class="kpi-value tabular">${(s.successful_crawls ?? 0).toLocaleString()}</div></div>
        <div class="card"><div class="kpi-label">Data quality score</div><div class="kpi-value tabular">${s.avg_quality}%</div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3 class="card-title" style="margin-bottom:12px;">Industry distribution</h3>
          ${topCats.length === 0
            ? `<div class="empty-state">No industry data yet.</div>`
            : topCats.map((r) => `
              <div class="bar-row">
                <span class="muted">${esc(r.key)}</span>
                <div class="bar-track"><div class="bar-fill" style="width:${Math.max(3, (r.count / maxCat) * 100)}%"></div></div>
                <span class="tabular" style="text-align:right;">${r.count.toLocaleString()}</span>
              </div>
            `).join("")}
        </div>
        <div class="card">
          <h3 class="card-title" style="margin-bottom:12px;">Geographic distribution</h3>
          ${topCountries.length === 0
            ? `<div class="empty-state">No country data yet.</div>`
            : topCountries.map((r) => `
              <div class="bar-row">
                <span class="muted">${esc(r.key)}</span>
                <div class="bar-track"><div class="bar-fill" style="background:var(--secondary); width:${Math.max(3, (r.count / maxCountry) * 100)}%"></div></div>
                <span class="tabular" style="text-align:right;">${r.count.toLocaleString()}</span>
              </div>
            `).join("")}
        </div>
      </div>

      <div class="grid-2">
        <div class="card card-tight">
          <div class="card-header"><h3 class="card-title">Recent activity timeline</h3><button class="btn btn-sm" id="ovViewTimeline">View all</button></div>
          <div class="table-wrap"><table><tbody>
            ${recentEvs.length === 0
              ? `<tr><td class="empty-state">No activity yet.</td></tr>`
              : recentEvs.map((ev) => `<tr><td><span class="badge badge-gray">${esc(ev.event_type)}</span></td><td>${esc(ev.message)}</td><td class="mono muted" style="text-align:right;">${esc(ev.created_at)}</td></tr>`).join("")}
          </tbody></table></div>
        </div>
        <div class="card card-tight">
          <div class="card-header"><h3 class="card-title">Recent campaigns</h3><button class="btn btn-sm" id="ovViewCamps">Manage</button></div>
          <div class="table-wrap"><table><tbody>
            ${recentCamps.length === 0
              ? `<tr><td class="empty-state">No campaigns yet.</td></tr>`
              : recentCamps.map((c) => `<tr><td><strong>${esc(c.name)}</strong></td><td>${statusBadge(c.status)}</td><td class="tabular" style="text-align:right;">${c.pages_fetched ?? 0} fetched</td></tr>`).join("")}
          </tbody></table></div>
        </div>
      </div>
    `;
    document.getElementById("ovNewCamp").onclick = () => setActiveNav("campaigns");
    document.getElementById("ovViewCamps").onclick = () => setActiveNav("campaigns");
    document.getElementById("ovViewTimeline").onclick = () => setActiveNav("timeline");
  }

  async function renderQuality(root) {
    const [data, undoData] = await Promise.all([
      api("/api/quality/duplicates"),
      api("/api/quality/undos"),
    ]);
    const groups = data.groups || [];
    const undos = undoData.items || [];
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Data Quality & Duplicates</h1><p class="page-sub">Union-Find duplicate grouping with exact domain/reg_no checks and Levenshtein edit distance.</p></div></div>
      ${undos.length > 0 ? `
        <div class="card" style="margin-bottom:16px;">
          <h3 class="card-title" style="margin-bottom:8px;">Recent Merges (Undo Available)</h3>
          ${undos.slice(0, 5).map((u) => `
            <div class="btn-row" style="justify-content:space-between; padding:6px 0; border-top:1px solid var(--border);">
              <span class="mono" style="font-size:12px;">Merged ${esc(u.merged_id)} into ${esc(u.keeper_id)}</span>
              <button class="btn btn-sm" data-undo="${esc(u.id)}">Undo Merge</button>
            </div>
          `).join("")}
        </div>
      ` : ""}
      ${groups.length === 0
        ? `<div class="card"><div class="empty-state">No duplicate candidate groups detected.</div></div>`
        : groups.map((g) => `
          <div class="card" style="margin-bottom:12px;">
            <div class="btn-row" style="justify-content:space-between; margin-bottom:10px;">
              <span class="badge badge-amber">${esc(g.reason)}</span>
              <span class="muted" style="font-size:12px;">Suggested keeper: <span class="mono">${esc(g.suggested_keeper)}</span></span>
            </div>
            ${g.members.map((m) => `
              <div class="btn-row" style="justify-content:space-between; padding:6px 0; border-top:1px solid var(--border);">
                <span><strong>${esc(m.name)}</strong> <span class="mono muted">${esc(m.domain || "—")}</span> · Quality ${m.quality_score}</span>
                ${m.id !== g.suggested_keeper ? `<button class="btn btn-sm btn-primary" data-keep="${esc(g.suggested_keeper)}" data-merge="${esc(m.id)}">Merge into Keeper</button>` : `<span class="badge badge-green">Keeper</span>`}
              </div>
            `).join("")}
          </div>
        `).join("")}
    `;
    root.querySelectorAll("[data-undo]").forEach((b) => {
      b.onclick = async () => {
        try {
          await api(`/api/quality/undo/${encodeURIComponent(b.dataset.undo)}`, { method: "POST" });
          showToast("Merge undone and records restored.");
          refreshHealth();
          renderQuality(root);
        } catch (e) {
          showToast(e.message, true);
        }
      };
    });
    root.querySelectorAll("[data-merge]").forEach((b) => {
      b.onclick = async () => {
        try {
          const res = await api("/api/quality/merge", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ keeper_id: b.dataset.keep, merged_id: b.dataset.merge }),
          });
          showToast(`Merged. Undo ID: ${res.undo_id}`);
          refreshHealth();
          renderQuality(root);
        } catch (e) {
          showToast(e.message, true);
        }
      };
    });
  }

  async function renderLeads(root) {
    const data = await api("/api/leads");
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Lead Management</h1><p class="page-sub">Ranked by hand-written max BinaryHeap using documented lead score formula.</p></div></div>
      <div class="card card-tight">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Company</th><th>Lead Score</th><th>Quality</th><th>Stage</th><th>Contact</th></tr></thead>
            <tbody>
              ${data.items.length === 0
                ? `<tr><td colspan="5"><div class="empty-state">No leads yet.</div></td></tr>`
                : data.items.map((l) => `
                  <tr>
                    <td><strong>${esc(l.name)}</strong></td>
                    <td>${qualityMeter(l.lead_score)}</td>
                    <td class="tabular">${l.quality_score}</td>
                    <td><span class="badge badge-blue">${esc(l.lead_stage)}</span></td>
                    <td class="mono">${esc(l.email || l.phone || "—")}</td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  async function renderScheduler(root) {
    const data = await api("/api/scheduler");
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Task Scheduler</h1><p class="page-sub">Min-heap priority queue keyed by next run time and priority.</p></div></div>
      <div class="card" style="margin-bottom:16px;">
        <div class="btn-row">
          <input class="input" id="schName" placeholder="Task name" />
          <input class="input" id="schUrl" placeholder="https://example.com" style="min-width:240px;" />
          <input class="input" id="schInt" type="number" value="3600" style="width:110px;" title="Interval (sec)" />
          <input class="input" id="schPri" type="number" value="5" style="width:80px;" title="Priority (1=high)" />
          <button class="btn btn-primary" id="schAdd">Add Schedule</button>
        </div>
      </div>
      <div class="card card-tight">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Seed URL</th><th>Interval</th><th>Priority</th><th>Policy</th></tr></thead>
            <tbody>
              ${data.items.length === 0
                ? `<tr><td colspan="5"><div class="empty-state">No scheduled tasks.</div></td></tr>`
                : data.items.map((s) => `
                  <tr>
                    <td><strong>${esc(s.name)}</strong></td>
                    <td class="mono">${esc(s.seed_url)}</td>
                    <td class="tabular">${s.interval_seconds}s</td>
                    <td class="tabular">${s.priority}</td>
                    <td><span class="badge badge-gray">${esc(s.missed_policy)}</span></td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    document.getElementById("schAdd").onclick = async () => {
      try {
        await api("/api/scheduler", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: document.getElementById("schName").value,
            seed_url: document.getElementById("schUrl").value,
            interval_seconds: Number(document.getElementById("schInt").value || 3600),
            priority: Number(document.getElementById("schPri").value || 5),
          }),
        });
        showToast("Schedule added to min-heap.");
        renderScheduler(root);
      } catch (e) {
        showToast(e.message, true);
      }
    };
  }

  async function renderTimeline(root) {
    const data = await api("/api/timeline");
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Activity Timeline</h1><p class="page-sub">Backed by hand-written doubly LinkedList (newest first).</p></div></div>
      <div class="card card-tight">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>Event</th><th>Details</th></tr></thead>
            <tbody>
              ${data.items.length === 0
                ? `<tr><td colspan="3"><div class="empty-state">No activity recorded yet.</div></td></tr>`
                : data.items.map((ev) => `
                  <tr>
                    <td class="mono muted">${esc(ev.created_at)}</td>
                    <td><span class="badge badge-gray">${esc(ev.event_type)}</span></td>
                    <td>${esc(ev.message)}</td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  async function renderCampaigns(root) {
    const data = await api("/api/campaigns");
    const items = data.items || [];
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Campaigns</h1><p class="page-sub">Create targeted crawl campaigns, run them, and inspect real fetched results.</p></div></div>
      <div class="card" style="margin-bottom:16px;">
        <div class="btn-row">
          <input class="input" id="campName" placeholder="Campaign name *" style="min-width:180px;" />
          <input class="input" id="campSeed" placeholder="Seed URL (https://...)" style="min-width:220px;" />
          <input class="input" id="campCat" placeholder="Target category" style="width:140px;" />
          <input class="input" id="campCountry" placeholder="Country" style="width:100px;" />
          <input class="input" id="campDesc" placeholder="Description" style="min-width:160px;" />
          <button class="btn btn-primary" id="campSave">Create Campaign</button>
        </div>
      </div>
      <div class="card card-tight">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Seed URL</th><th>Jobs</th><th>Fetched / Failed</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${items.length === 0
                ? `<tr><td colspan="6"><div class="empty-state">No campaigns created yet.</div></td></tr>`
                : items.map((c) => `
                  <tr>
                    <td><strong>${esc(c.name)}</strong><div class="muted" style="font-size:12px;">${esc([c.target_category, c.target_country].filter(Boolean).join(" · ") || c.description || "")}</div></td>
                    <td class="mono">${esc(c.seed_url || "—")}</td>
                    <td class="tabular">${(c.job_ids || []).length}</td>
                    <td class="tabular">${c.pages_fetched ?? 0} / ${c.pages_failed ?? 0}</td>
                    <td>${statusBadge(c.status)}</td>
                    <td>
                      <div class="btn-row">
                        <button class="btn btn-sm btn-primary" data-camp-run="${esc(c.id)}" data-camp-seed="${esc(c.seed_url || "")}">Run Crawl</button>
                        <button class="btn btn-sm" data-camp-res="${esc(c.id)}">Results</button>
                      </div>
                    </td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
      <div id="campResultsBox" class="card hidden" style="margin-top:16px;"></div>
    `;
    document.getElementById("campSave").onclick = async () => {
      try {
        await api("/api/campaigns", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: document.getElementById("campName").value,
            seed_url: document.getElementById("campSeed").value,
            target_category: document.getElementById("campCat").value,
            target_country: document.getElementById("campCountry").value,
            description: document.getElementById("campDesc").value,
          }),
        });
        showToast("Campaign created.");
        renderCampaigns(root);
      } catch (e) {
        showToast(e.message, true);
      }
    };
    root.querySelectorAll("[data-camp-run]").forEach((btn) => {
      btn.onclick = async () => {
        let seed = btn.dataset.campSeed || "";
        if (!seed) {
          seed = prompt("Enter seed URL to crawl (https://...):") || "";
          if (!seed.trim()) return;
        }
        try {
          const out = await api(`/api/campaigns/${encodeURIComponent(btn.dataset.campRun)}/run`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ seed_url: seed.trim(), mode: "bfs", max_depth: 1, max_pages: 10 }),
          });
          showToast(`Dispatched crawl job ${out.job.id}`);
          renderCampaigns(root);
        } catch (e) {
          showToast(e.message, true);
        }
      };
    });
    root.querySelectorAll("[data-camp-res]").forEach((btn) => {
      btn.onclick = async () => {
        const box = document.getElementById("campResultsBox");
        try {
          const res = await api(`/api/campaigns/${encodeURIComponent(btn.dataset.campRes)}/results`);
          box.classList.remove("hidden");
          box.innerHTML = `
            <h3 class="card-title" style="margin-bottom:8px;">Results: ${esc(res.campaign.name)} (${res.summary.job_count} jobs, ${res.summary.pages_fetched} fetched, ${res.summary.pages_failed} failed)</h3>
            ${res.jobs.length === 0
              ? `<div class="muted" style="font-size:13px;">No crawl jobs run for this campaign yet.</div>`
              : `<table><thead><tr><th>Job ID</th><th>Seed</th><th>Status</th><th>Fetched / Failed</th></tr></thead><tbody>
                  ${res.jobs.map((j) => `<tr><td class="mono">${esc(j.id)}</td><td class="mono">${esc(j.seed_url)}</td><td>${statusBadge(j.status)}</td><td class="tabular">${j.pages_fetched} / ${j.pages_failed}</td></tr>`).join("")}
                </tbody></table>`}
          `;
        } catch (e) {
          showToast(e.message, true);
        }
      };
    });
  }

  async function renderCollections(root) {
    const data = await api("/api/collections");
    const items = data.items || [];
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Saved Collections</h1><p class="page-sub">Snapshots of filtered company lists persisted in SQLite.</p></div></div>
      <div class="card card-tight">
        <div class="table-wrap">
          <table>
            <thead><tr><th>Collection</th><th>Description</th><th>Saved IDs</th><th>Created</th></tr></thead>
            <tbody>
              ${items.length === 0
                ? `<tr><td colspan="4"><div class="empty-state">No saved collections yet. Click <strong>Save Collection</strong> inside Companies.</div></td></tr>`
                : items.map((c) => `
                  <tr>
                    <td><strong>${esc(c.name)}</strong></td>
                    <td>${esc(c.description || "—")}</td>
                    <td class="tabular">${(c.company_ids || []).length}</td>
                    <td class="mono muted">${esc(c.created_at)}</td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  async function renderAnalyzer(root) {
    const data = await api("/api/analyzer/links");
    const pages = data.pages || [];
    root.innerHTML = `
      <div class="page-header"><div><h1 class="page-title">Website Analyzer</h1><p class="page-sub">Directed internal link graph and sitemap built from completed crawl jobs (${data.node_count} nodes, ${data.edge_count} internal edges).</p></div></div>
      <div class="card card-tight">
        <div class="table-wrap">
          <table>
            <thead><tr><th>URL</th><th>Title</th><th>Depth</th><th>Out Links</th></tr></thead>
            <tbody>
              ${pages.length === 0
                ? `<tr><td colspan="4"><div class="empty-state">No crawled pages analyzed yet. Dispatch a job in Web Crawler.</div></td></tr>`
                : pages.map((p) => `
                  <tr>
                    <td class="mono">${esc(p.url)}</td>
                    <td>${esc(p.title || "—")}</td>
                    <td class="tabular">${p.depth}</td>
                    <td class="tabular">${p.out_links}</td>
                  </tr>
                `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  // Wire global shell listeners
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.onclick = () => setActiveNav(btn.dataset.view);
  });
  document.getElementById("drawerClose").onclick = () => document.getElementById("profileDrawer").classList.add("hidden");
  document.getElementById("profileDrawer").onclick = (e) => {
    if (e.target.id === "profileDrawer") e.currentTarget.classList.add("hidden");
  };

  document.getElementById("csvFileInput").onchange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api("/api/import/csv", { method: "POST", body: fd });
      showToast(`Imported ${res.imported} companies (${res.skipped} skipped).`);
      refreshHealth();
      renderView();
    } catch (err) {
      showToast(err.message, true);
    } finally {
      e.target.value = "";
    }
  };

  // Trie Autocomplete in topbar
  const acInput = document.getElementById("globalAcInput");
  const acDrop = document.getElementById("acDropdown");
  let acTimer = null;
  acInput.oninput = () => {
    clearTimeout(acTimer);
    const val = acInput.value.trim();
    if (!val) { acDrop.classList.add("hidden"); return; }
    acTimer = setTimeout(async () => {
      try {
        const res = await api(`/api/autocomplete?q=${encodeURIComponent(val)}&limit=8`);
        if (!res.items.length) {
          acDrop.innerHTML = `<div class="ac-item muted">No matches</div>`;
        } else {
          acDrop.innerHTML = res.items.map((it) => `
            <div class="ac-item" data-ac="${esc(it.id)}">
              <strong>${esc(it.label)}</strong>
              <div class="mono muted">${esc(it.domain || [it.city, it.country].filter(Boolean).join(", "))}</div>
            </div>
          `).join("");
          acDrop.querySelectorAll("[data-ac]").forEach((row) => {
            row.onclick = () => {
              acDrop.classList.add("hidden");
              openProfile(row.dataset.ac);
            };
          });
        }
        acDrop.classList.remove("hidden");
      } catch {
        acDrop.classList.add("hidden");
      }
    }, 150);
  };
  document.addEventListener("click", (e) => {
    if (!acInput.contains(e.target) && !acDrop.contains(e.target)) {
      acDrop.classList.add("hidden");
    }
  });

  // Boot
  refreshHealth();
  renderView();
})();
