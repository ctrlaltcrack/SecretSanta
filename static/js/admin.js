function escAdm(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildWaDirect(rawPhone, encodedText) {
  let digits = String(rawPhone || "").replace(/\D/g, "");
  if (digits.length === 10) digits = "91" + digits;
  else if (digits.length === 11 && digits.startsWith("0")) digits = "91" + digits.slice(1);
  return digits.length >= 10
    ? `https://wa.me/${digits}?text=${encodedText}`
    : `https://wa.me/?text=${encodedText}`;
}

function catLabel() {
  return "🎄 Secret Santa Group";
}

window.AdminApp = {
  groups: [],
  registrations: [],
  selectedGroupId: null,
  selectedDetail: null,
  createCategory: "general",
  createBudget: 1000,
  createMembers: [
    { name: "", age: "", email: "", whatsapp: "" },
    { name: "", age: "", email: "", whatsapp: "" },
    { name: "", age: "", email: "", whatsapp: "" },
  ],

  async init() {
    await this.loadGroups(true);
  },

  async loadGroups(autoSelectFirst = false) {
    const res = await fetch("/api/admin/groups");
    if (res.status === 401) {
      window.location.href = "/admin/login";
      return;
    }
    const data = await res.json();
    this.groups = data.groups || [];

    const countAllEl = document.getElementById("count-all");
    if (countAllEl) countAllEl.textContent = this.groups.length;

    this.renderGroupsShelf();
    await this.loadRegistrationsDashboard();

    if (this.selectedGroupId && this.groups.some((g) => g.id === this.selectedGroupId)) {
      await this.selectGroup(this.selectedGroupId);
    } else if (autoSelectFirst && this.groups.length > 0) {
      await this.selectGroup(this.groups[0].id);
    } else if (this.groups.length === 0) {
      this.selectedGroupId = null;
      this.selectedDetail = null;
      document.getElementById("admin-group-detail").style.display = "none";
    }
  },

  async loadRegistrationsDashboard() {
    const res = await fetch("/api/admin/registrations");
    if (!res.ok) return;
    const data = await res.json();
    this.registrations = data.registrations || [];

    const setTxt = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.textContent = val;
    };
    setTxt("kpi-total-registered", data.total_registered ?? 0);
    setTxt("kpi-total-groups", data.total_groups ?? 0);
    setTxt("kpi-total-spun", data.total_spun ?? 0);
    setTxt("kpi-total-gifts", data.total_gifts ?? 0);

    this.renderRegistrationsTable();
  },

  renderRegistrationsTable() {
    const tbody = document.getElementById("admin-registrations-tbody");
    if (!tbody) return;
    const q = (document.getElementById("reg-search-input")?.value || "").trim().toLowerCase();
    const rows = this.registrations.filter((r) => {
      if (!q) return true;
      return (
        String(r.name || "").toLowerCase().includes(q) ||
        String(r.whatsapp || "").toLowerCase().includes(q) ||
        String(r.email || "").toLowerCase().includes(q) ||
        String(r.age || "").toLowerCase().includes(q) ||
        String(r.group_title || "").toLowerCase().includes(q)
      );
    });

    if (!rows.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="11" style="text-align: center; padding: 18px; color: var(--text-secondary); font-weight: 700;">
            ${this.registrations.length ? "No matching registrations found." : "No members registered yet."}
          </td>
        </tr>
      `;
      return;
    }

    const origin = window.location.origin;
    tbody.innerHTML = rows
      .map((r, idx) => {
        const fullLink = `${origin}${r.invite_path}`;
        return `
          <tr>
            <td><strong>${idx + 1}</strong></td>
            <td><strong>${escAdm(r.name)}</strong></td>
            <td>${r.age != null ? escAdm(r.age) : "—"}</td>
            <td>${escAdm(r.whatsapp || "—")}</td>
            <td>${escAdm(r.email || "—")}</td>
            <td>
              <span class="status-badge ${r.has_viewed_draw ? "status-unlocked" : "status-pending"}">
                ${r.has_viewed_draw ? "🎡 Spun" : "⏳ Pending"}
              </span>
            </td>
            <td>${escAdm(r.picked_recipient_name || "—")}</td>
            <td>${escAdm(r.picked_by_name || "—")}</td>
            <td style="text-align: center;"><strong>${r.wishlist_count}</strong></td>
            <td style="white-space: nowrap;">${escAdm(r.created_at || "—")}</td>
            <td>
              <a href="${escAdm(fullLink)}" target="_blank" rel="noopener" style="color: #a50b24; font-weight: 800; text-decoration: underline;">
                Open Portal &nearr;
              </a>
            </td>
          </tr>
        `;
      })
      .join("");
  },

  renderGroupsShelf() {
    const grid = document.getElementById("admin-groups-grid");
    const filtered = this.groups;

    if (!filtered.length) {
      grid.innerHTML = `
        <div style="grid-column: 1 / -1; text-align: center; padding: 28px 16px; background: rgba(255, 255, 255, 0.1); border: 1px dashed rgba(255, 213, 79, 0.45); border-radius: 14px; color: #ffffff;">
          <div style="font-size: 2rem; margin-bottom: 6px;">🎄</div>
          <div style="font-weight: 800; margin-bottom: 6px; color: #ffffff;">No Secret Santa group created yet!</div>
          <div style="font-size: 0.88rem; color: #fff6e5; margin-bottom: 14px;">
            Create your unified <strong>Secret Santa Group</strong> using the button below.
          </div>
          <div style="display: flex; gap: 8px; justify-content: center; flex-wrap: wrap;">
            <button type="button" class="btn btn-primary btn-sm" onclick="AdminApp.openCreateModal()">🎄 + New Secret Santa Group</button>
          </div>
        </div>
      `;
      return;
    }

    grid.innerHTML = filtered
      .map((g) => {
        const isSelected = g.id === this.selectedGroupId;
        const borderCol = isSelected ? "var(--gold-bright)" : "rgba(255, 213, 79, 0.35)";
        const bgCol = isSelected ? "rgba(110, 13, 37, 0.52)" : "rgba(255, 255, 255, 0.12)";
        return `
          <div
            style="background: ${bgCol}; backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); border: 2px solid ${borderCol}; border-radius: 16px; padding: 15px; cursor: pointer; display: flex; flex-direction: column; gap: 8px; transition: all 0.15s ease; color: #ffffff;"
            onclick="AdminApp.selectGroup(${g.id})"
          >
            <div style="display: flex; align-items: center; justify-content: space-between; gap: 6px;">
              <span class="status-badge status-unlocked">${catLabel()}</span>
              <span style="font-size: 0.76rem; font-weight: 800; color: var(--gold-bright);">${g.is_drawn ? "✅ Drawn" : "⏳ Pending"}</span>
            </div>
            <div style="font-weight: 800; font-size: 1.02rem; color: #ffffff;">${escAdm(g.title)}</div>
            <div style="font-size: 0.82rem; color: #fff6e5; line-height: 1.45;">
              📅 ${escAdm(g.celebration_date)} &bull; 💰 Up to ${escAdm(g.budget_formatted)}<br/>
              👥 ${g.member_count} Players &bull; 🎡 ${g.revealed_count}/${g.member_count} Spun &bull; 🎁 ${g.total_wishlist_items} Opted Gifts
            </div>
            <div style="margin-top: auto; display: flex; justify-content: space-between; align-items: center; padding-top: 6px;">
              <span style="font-size: 0.82rem; font-weight: 800; color: var(--gold-bright);">
                ${isSelected ? "👁️ Viewing Details" : "Inspect Pairings & Gifts →"}
              </span>
            </div>
          </div>
        `;
      })
      .join("");
  },

  async selectGroup(groupId) {
    this.selectedGroupId = groupId;
    this.renderGroupsShelf();

    const res = await fetch(`/api/admin/groups/${groupId}`);
    if (!res.ok) {
      showToast("Could not load group oversight details.", "error");
      return;
    }
    this.selectedDetail = await res.json();
    this.renderGroupDetail();
  },

  renderGroupDetail() {
    const { group, draw_chains, participants } = this.selectedDetail;
    const panel = document.getElementById("admin-group-detail");
    panel.style.display = "block";

    const badge = document.getElementById("detail-category-badge");
    badge.textContent = catLabel(group.group_category);
    document.getElementById("detail-group-title").textContent = group.title;

    document.getElementById("detail-group-meta").innerHTML = `
      <span class="meta-chip">👑 Organised by Salem Youth The TIE</span>
      <span class="meta-chip">📅 ${escAdm(group.celebration_date)}</span>
      <span class="meta-chip">💰 Budget: Up to ${escAdm(group.budget_formatted)}</span>
      <span class="meta-chip">👥 ${group.member_count} Players</span>
      <span class="meta-chip">🎡 ${group.revealed_count}/${group.member_count} Spun Wheel</span>
      <span class="meta-chip">🎁 ${group.total_wishlist_items} Total Opted Gifts</span>
    `;

    const chainBanner = document.getElementById("admin-chain-banner");
    const chainEl = document.getElementById("admin-draw-chains");
    if (group.is_drawn && draw_chains && draw_chains.length) {
      chainBanner.style.display = "flex";
      chainEl.innerHTML = draw_chains.map((c) => `<div>🎄 ${escAdm(c)}</div>`).join("");
    } else {
      chainBanner.style.display = "none";
    }

    document.getElementById("admin-redraw-alert").style.display = group.is_drawn ? "none" : "block";

    const origin = window.location.origin;
    const container = document.getElementById("admin-members-oversight");

    container.innerHTML = participants
      .map((p) => {
        const fullLink = `${origin}${p.invite_path}`;
        const shareMsg = `🎄 Salem Fellowship Youth Secret Santa!\nHi ${p.name}, you are registered in ${group.title} (${group.celebration_date}, Budget: Up to ${group.budget_formatted}).\n\nOpen your personal link to spin the Christmas wheel and add your private wish list:\n${fullLink}`;
        const waHref = buildWaDirect(p.whatsapp, encodeURIComponent(shareMsg));
        const mailSub = encodeURIComponent(`🎄 ${group.title} — Your Secret Santa Link`);
        const safeName = escAdm(p.name).replace(/'/g, "\\'");

        const pickedHtml = p.picked_recipient
          ? `<strong style="color: #7ef2a6;">${escAdm(p.name)} &rarr; picked &rarr; ${escAdm(p.picked_recipient.name)}</strong>`
          : `<span style="color: rgba(255, 246, 229, 0.72);">Not drawn yet</span>`;

        const pickedByHtml = p.picked_by
          ? `<strong style="color: var(--gold-bright);">${escAdm(p.picked_by.name)} &rarr; picked &rarr; ${escAdm(p.name)}</strong>`
          : `<span style="color: rgba(255, 246, 229, 0.72);">Not drawn yet</span>`;

        const giftsHtml =
          p.wishlist_items && p.wishlist_items.length
            ? p.wishlist_items
                .map(
                  (it) => `
                  <div style="display: flex; align-items: center; gap: 10px; background: rgba(255, 255, 255, 0.14); border: 1px solid rgba(255, 213, 79, 0.35); border-radius: 10px; padding: 8px 10px; margin-top: 6px; color: #ffffff;">
                    <img src="${escAdm(it.image_url || window.FALLBACK_GIFT_SVG)}" alt="" style="width: 44px; height: 44px; object-fit: contain; border-radius: 6px; flex-shrink: 0; background: #fff; padding: 2px;" onerror="this.src=window.FALLBACK_GIFT_SVG" />
                    <div style="flex: 1; min-width: 0;">
                      <div style="font-weight: 700; font-size: 0.85rem; line-height: 1.3; color: #ffffff;">${escAdm(it.title)}</div>
                      <div style="font-size: 0.78rem; color: #fff6e5; margin-top: 2px;">
                        ${it.price_formatted ? `<strong style="color: #7ef2a6;">${escAdm(it.price_formatted)}</strong> &bull; ` : ""}
                        ${it.priority === "must_have" ? "⭐ Must Have" : it.priority === "nice_to_have" ? "✨ Nice to Have" : "❤️ Would Love"}
                        ${it.santa_private_reserved ? ` &bull; <strong style="color: #7ef2a6;">✓ Marked Buying by ${escAdm(p.picked_by ? p.picked_by.name : "Santa")}</strong>` : ""}
                        ${it.note ? ` &bull; Note: "${escAdm(it.note)}"` : ""}
                      </div>
                    </div>
                    ${
                      it.amazon_url
                        ? `<a href="${escAdm(it.amazon_url)}" target="_blank" rel="noopener" class="btn btn-outline btn-sm" style="min-height: 32px; padding: 4px 10px; font-size: 0.76rem;">Open Link &nearr;</a>`
                        : ""
                    }
                  </div>
                `
                )
                .join("")
            : `<div style="font-size: 0.82rem; color: rgba(255, 246, 229, 0.75); margin-top: 4px;">No gifts added to wish list yet.</div>`;

        return `
          <div style="background: rgba(255, 255, 255, 0.11); backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px); border: 1.5px solid rgba(255, 213, 79, 0.35); border-left: 5px solid var(--gold-bright); border-radius: 16px; padding: 15px 16px; margin-bottom: 14px; color: #ffffff;">
            <div style="display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 10px;">
              <div>
                <div style="font-weight: 800; font-size: 1.04rem; color: #ffffff;">
                  ${escAdm(p.name)}
                  ${p.age ? `<span style="font-size: 0.8rem; color: #fff6e5; font-weight: 700;">(Age ${p.age})</span>` : ""}
                  <span class="status-badge ${p.has_viewed_draw ? "status-unlocked" : "status-pending"}" style="margin-left: 6px;">
                    ${p.has_viewed_draw ? "🎡 Spun & Revealed" : "⏳ Pending Spin"}
                  </span>
                </div>
                <div style="font-size: 0.83rem; color: #fff6e5; margin-top: 4px;">
                  📱 WhatsApp: <strong>${escAdm(p.whatsapp || "—")}</strong> &bull;
                  📧 Mail ID: <strong>${escAdm(p.email || "—")}</strong>
                </div>
                <div class="member-portal-link-box">
                  🔗 Personal Link: <a href="${escAdm(fullLink)}" target="_blank" rel="noopener">${escAdm(fullLink)}</a>
                </div>
              </div>
              <div class="roster-actions">
                <a href="${escAdm(p.invite_path)}" target="_blank" class="btn btn-primary btn-sm">Open Portal &nearr;</a>
                <button type="button" class="btn btn-outline btn-sm" onclick="AdminApp.copyMemberLink('${escAdm(fullLink)}', '${safeName}')">📋 Copy Link</button>
                <a href="${waHref}" target="_blank" rel="noopener" class="btn btn-emerald btn-sm">💬 WhatsApp</a>
                ${p.email ? `<a href="mailto:${escAdm(p.email)}?subject=${mailSub}&body=${encodeURIComponent(shareMsg)}" class="btn btn-secondary btn-sm">✉️ Email</a>` : ""}
                <button type="button" class="btn btn-danger btn-sm" onclick="AdminApp.removeParticipant(${p.id}, '${safeName}')">✕</button>
              </div>
            </div>

            <!-- Drawer & Picker Relationship Box -->
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; background: rgba(24, 6, 12, 0.42); border: 1px solid rgba(255, 213, 79, 0.38); border-radius: 12px; padding: 10px 12px; margin-top: 10px; font-size: 0.86rem; color: #ffffff;">
              <div>🎁 <strong>Drawer &rarr; Picker (Gives gift to):</strong><br/>${pickedHtml}</div>
              <div>🎅 <strong>Picked By (Secret Santa for ${escAdm(p.name)}):</strong><br/>${pickedByHtml}</div>
            </div>

            <!-- Opted Gifts Section -->
            <div style="margin-top: 10px;">
              <div style="font-size: 0.83rem; font-weight: 800; color: var(--gold-bright);">
                🛍️ Opted Wish List Gifts for ${escAdm(p.name)} (${(p.wishlist_items || []).length}):
              </div>
              ${giftsHtml}
            </div>
          </div>
        `;
      })
      .join("");
  },

  async copyMemberLink(url, name) {
    await window.copyTextSafe(url);
    showToast(`Copied private login link for ${name}!`, "success");
  },

  // Create Modal
  openCreateModal() {
    this.createCategory = "general";
    this.createMembers = [
      { name: "", age: "", email: "", whatsapp: "" },
      { name: "", age: "", email: "", whatsapp: "" },
      { name: "", age: "", email: "", whatsapp: "" },
    ];
    const titleInp = document.getElementById("create-group-title");
    if (titleInp) titleInp.value = "Salem Fellowship Youth Secret Santa";
    this.selectCreateBudget(1000);
    this.renderCreateMemberRows();
    document.getElementById("admin-create-modal").classList.add("open");
  },

  closeCreateModal() {
    document.getElementById("admin-create-modal").classList.remove("open");
  },

  selectCreateBudget(val) {
    this.createBudget = val;
    document.querySelectorAll("[data-create-budget]").forEach((btn) => {
      btn.classList.toggle("active", String(btn.dataset.createBudget) === String(val));
    });
    document.getElementById("create-custom-budget").style.display = val === "custom" ? "block" : "none";
  },

  syncCreateMembersFromDOM() {
    const rows = document.querySelectorAll(".js-admin-create-member");
    if (!rows.length) return;
    this.createMembers = Array.from(rows).map((r) => ({
      name: r.querySelector(".js-cm-name").value,
      age: r.querySelector(".js-cm-age").value,
      email: r.querySelector(".js-cm-email").value,
      whatsapp: r.querySelector(".js-cm-wa").value,
    }));
  },

  renderCreateMemberRows() {
    const wrap = document.getElementById("create-members-container");
    wrap.innerHTML = this.createMembers
      .map(
        (m, idx) => `
        <div class="participant-reg-card js-admin-create-member">
          <div class="participant-reg-header">
            <span>Member ${idx + 1}</span>
            ${
              this.createMembers.length > 2
                ? `<button type="button" class="btn btn-danger btn-sm" style="min-height: 26px; padding: 2px 9px; font-size: 0.74rem;" onclick="AdminApp.removeCreateMemberRow(${idx})">✕ Remove</button>`
                : ""
            }
          </div>
          <div class="participant-reg-grid">
            <input type="text" class="input-field js-cm-name" placeholder="Full Name *" value="${escAdm(m.name)}" />
            <input type="number" class="input-field js-cm-age" placeholder="Age *" min="5" max="120" value="${escAdm(m.age)}" />
          </div>
          <div class="participant-reg-grid-bottom">
            <input type="email" class="input-field js-cm-email" placeholder="Mail ID (Optional)" value="${escAdm(m.email)}" />
            <input type="tel" class="input-field js-cm-wa" placeholder="WhatsApp No. *" value="${escAdm(m.whatsapp)}" />
          </div>
        </div>
      `
      )
      .join("");
  },

  addCreateMemberRow() {
    this.syncCreateMembersFromDOM();
    this.createMembers.push({ name: "", age: "", email: "", whatsapp: "" });
    this.renderCreateMemberRows();
  },

  removeCreateMemberRow(idx) {
    this.syncCreateMembersFromDOM();
    this.createMembers.splice(idx, 1);
    this.renderCreateMemberRows();
  },

  async submitCreateGroup() {
    this.syncCreateMembersFromDOM();
    const filled = this.createMembers.filter(
      (m) => m.name.trim() || String(m.age).trim() || m.email.trim() || m.whatsapp.trim()
    );
    if (filled.length < 2) {
      showToast("Register at least 2 members (3+ recommended).", "error");
      return;
    }
    for (let i = 0; i < filled.length; i++) {
      const m = filled[i];
      const lbl = m.name.trim() || `Member ${i + 1}`;
      if (!m.name.trim()) return showToast(`Enter Full Name for Member ${i + 1}.`, "error");
      const age = parseInt(m.age, 10);
      if (!age || age < 5 || age > 120) return showToast(`Enter valid Age for ${lbl}.`, "error");
      if (m.email.trim() && !m.email.includes("@")) return showToast(`Enter valid Mail ID for ${lbl}.`, "error");
      if (m.whatsapp.replace(/\D/g, "").length < 10) return showToast(`Enter valid 10-digit WhatsApp for ${lbl}.`, "error");
    }

    const budgetVal =
      this.createBudget === "custom"
        ? parseFloat(document.getElementById("create-custom-budget").value) || 500
        : Number(this.createBudget);

    const first = filled[0];
    const rest = filled.slice(1).map((m) => ({
      name: m.name.trim(),
      age: parseInt(m.age, 10),
      email: m.email.trim(),
      whatsapp: m.whatsapp.trim(),
    }));

    const btn = document.getElementById("create-group-submit-btn");
    btn.disabled = true;
    btn.textContent = "Creating & Drawing...";

    try {
      const res = await fetch("/api/admin/groups", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          group_category: this.createCategory,
          title: document.getElementById("create-group-title").value.trim(),
          celebration_date: document.getElementById("create-group-date").value.trim(),
          budget_inr: budgetVal,
          invitation_message: document.getElementById("create-group-message").value.trim(),
          organiser_name: first.name.trim(),
          organiser_age: parseInt(first.age, 10),
          organiser_email: first.email.trim(),
          organiser_whatsapp: first.whatsapp.trim(),
          organiser_participates: true,
          participants: rest,
          auto_draw: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        const msg = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
        showToast(msg || "Could not create group.", "error");
        return;
      }
      this.closeCreateModal();
      this.selectedGroupId = data.group.id;
      showToast(`Created ${data.group.title} & drew all Secret Santa matches! 🎄`, "success");
      await this.loadGroups(false);
    } finally {
      btn.disabled = false;
      btn.textContent = "🎁 Create Group & Draw Names";
    }
  },

  async addParticipant() {
    if (!this.selectedGroupId) return;
    const nameEl = document.getElementById("admin-add-name");
    const ageEl = document.getElementById("admin-add-age");
    const emailEl = document.getElementById("admin-add-email");
    const waEl = document.getElementById("admin-add-whatsapp");

    const name = nameEl.value.trim();
    const age = parseInt(ageEl.value, 10);
    const email = emailEl.value.trim();
    const whatsapp = waEl.value.trim();

    if (!name) return showToast("Enter Full Name.", "error");
    if (!age || age < 5 || age > 120) return showToast("Enter valid Age.", "error");
    if (email && !email.includes("@")) return showToast("Enter valid Mail ID.", "error");
    if (whatsapp.replace(/\D/g, "").length < 10) return showToast("Enter valid 10-digit WhatsApp number.", "error");

    const res = await fetch(`/api/admin/groups/${this.selectedGroupId}/participants`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, age, email: email || null, whatsapp }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Could not add member.", "error");
      return;
    }
    nameEl.value = "";
    ageEl.value = "";
    emailEl.value = "";
    waEl.value = "";
    showToast(`Added ${name}! Tap 'Draw / Redraw Names' to assign matches.`, "success");
    await this.loadGroups(false);
  },

  async removeParticipant(pid, name) {
    if (!confirm(`Remove ${name} from this group? Names will need to be redrawn.`)) return;
    const res = await fetch(`/api/admin/groups/${this.selectedGroupId}/participants/${pid}`, {
      method: "DELETE",
    });
    if (!res.ok) {
      const err = await res.json();
      showToast(err.detail || "Could not remove member.", "error");
      return;
    }
    showToast(`Removed ${name}.`, "default");
    await this.loadGroups(false);
  },

  async drawSelectedGroup() {
    if (!this.selectedGroupId) return;
    if (this.selectedDetail?.group?.is_drawn) {
      if (!confirm("Redraw all Secret Santa pairings for this group?")) return;
    }
    const res = await fetch(`/api/admin/groups/${this.selectedGroupId}/draw`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Could not draw names.", "error");
      return;
    }
    showToast("Secret Santa matches drawn! 🎄", "success");
    await this.loadGroups(false);
  },

  async deleteSelectedGroup() {
    if (!this.selectedGroupId) return;
    const title = this.selectedDetail?.group?.title || "this group";
    if (!confirm(`Permanently delete "${title}" and free up database space?`)) return;
    const res = await fetch(`/api/admin/groups/${this.selectedGroupId}`, { method: "DELETE" });
    if (res.ok) {
      this.selectedGroupId = null;
      showToast(`Deleted "${title}".`, "default");
      await this.loadGroups(true);
    }
  },

  openEditGroupModal() {
    const g = this.selectedDetail.group;
    document.getElementById("edit-adm-title").value = g.title;
    document.getElementById("edit-adm-date").value = g.celebration_date;
    document.getElementById("edit-adm-budget").value = g.budget_inr;
    document.getElementById("edit-adm-message").value = g.invitation_message;
    document.getElementById("admin-edit-modal").classList.add("open");
  },

  closeEditGroupModal() {
    document.getElementById("admin-edit-modal").classList.remove("open");
  },

  async saveEditGroup() {
    const res = await fetch(`/api/admin/groups/${this.selectedGroupId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: document.getElementById("edit-adm-title").value.trim(),
        celebration_date: document.getElementById("edit-adm-date").value.trim(),
        budget_inr: parseFloat(document.getElementById("edit-adm-budget").value) || 0,
        invitation_message: document.getElementById("edit-adm-message").value.trim(),
      }),
    });
    if (res.ok) {
      this.closeEditGroupModal();
      showToast("Updated group details!", "success");
      await this.loadGroups(false);
    }
  },

  openExclusionsModal() {
    const active = this.selectedDetail.participants.filter((p) => p.participates);
    const existingSet = new Set(
      (this.selectedDetail.exclusions || []).map((ex) => `${ex.giver_id}:${ex.excluded_receiver_id}`)
    );
    document.getElementById("admin-exclusions-editor").innerHTML = active
      .map(
        (g) => `
        <div style="background: var(--surface-muted); border-radius: 12px; padding: 11px 13px; margin-bottom: 10px;">
          <div style="font-weight: 800; margin-bottom: 7px;">${escAdm(g.name)} won't draw:</div>
          <div style="display: flex; flex-wrap: wrap; gap: 8px;">
            ${active
              .filter((r) => r.id !== g.id)
              .map(
                (r) => `
                <label style="display: inline-flex; align-items: center; gap: 5px; background: #fff; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border); font-size: 0.84rem; cursor: pointer;">
                  <input type="checkbox" class="js-adm-excl" data-giver="${g.id}" data-receiver="${r.id}" ${
                  existingSet.has(`${g.id}:${r.id}`) ? "checked" : ""
                } />
                  <span>${escAdm(r.name)}</span>
                </label>
              `
              )
              .join("")}
          </div>
        </div>
      `
      )
      .join("");
    document.getElementById("admin-exclusions-modal").classList.add("open");
  },

  closeExclusionsModal() {
    document.getElementById("admin-exclusions-modal").classList.remove("open");
  },

  async saveExclusions() {
    const pairs = [];
    document.querySelectorAll(".js-adm-excl:checked").forEach((cb) => {
      pairs.push({ giver_id: Number(cb.dataset.giver), excluded_receiver_id: Number(cb.dataset.receiver) });
    });
    const res = await fetch(`/api/admin/groups/${this.selectedGroupId}/exclusions`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exclusions: pairs }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Invalid exclusions.", "error");
      return;
    }
    this.closeExclusionsModal();
    showToast("Exclusions saved! Tap 'Draw / Redraw Names' to apply.", "success");
    await this.loadGroups(false);
  },

  openPasswordModal() {
    document.getElementById("pwd-current").value = "";
    document.getElementById("pwd-new").value = "";
    document.getElementById("admin-password-modal").classList.add("open");
  },

  closePasswordModal() {
    document.getElementById("admin-password-modal").classList.remove("open");
  },

  async savePassword() {
    const res = await fetch("/api/admin/change-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        current_password: document.getElementById("pwd-current").value,
        new_password: document.getElementById("pwd-new").value,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Could not update password.", "error");
      return;
    }
    this.closePasswordModal();
    showToast("Admin password updated securely! 🔑", "success");
  },

  async logout() {
    await fetch("/api/admin/logout", { method: "POST" });
    window.location.href = "/admin/login";
  },
};

document.addEventListener("DOMContentLoaded", () => AdminApp.init());
