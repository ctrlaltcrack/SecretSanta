function escHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function priorityLabel(p) {
  if (p === "must_have") return "⭐ Must Have";
  if (p === "nice_to_have") return "✨ Nice to Have";
  return "❤️ Would Love";
}

function buildWhatsAppDirectUrl(rawPhone, encodedText) {
  let digits = String(rawPhone || "").replace(/\D/g, "");
  if (digits.length === 10) {
    digits = "91" + digits; // Default India (+91) for 10-digit mobile numbers
  } else if (digits.length === 11 && digits.startsWith("0")) {
    digits = "91" + digits.slice(1);
  }
  return digits.length >= 10
    ? `https://wa.me/${digits}?text=${encodedText}`
    : `https://wa.me/?text=${encodedText}`;
}

// ============================================================================
// ORGANISER DASHBOARD CONTROLLER
// ============================================================================
window.OrganiserApp = {
  token: null,
  state: null,

  async init() {
    const root = document.getElementById("organiser-app");
    if (!root) return;
    this.token = root.dataset.token;
    await this.refresh();
  },

  async refresh() {
    const res = await fetch(`/api/organiser/${encodeURIComponent(this.token)}`);
    if (!res.ok) {
      showToast("Could not load organiser dashboard.", "error");
      return;
    }
    this.state = await res.json();
    this.render();
  },

  render() {
    const { group, participants, exclusions } = this.state;
    document.getElementById("org-title").textContent = group.title;
    document.getElementById("org-message").textContent = group.invitation_message;
    document.getElementById("org-public-code").textContent = group.public_code;

    document.getElementById("org-meta-chips").innerHTML = `
      <span class="meta-chip">📅 ${escHtml(group.celebration_date)}</span>
      <span class="meta-chip">💰 Budget: Up to ${escHtml(group.budget_formatted)}</span>
      <span class="meta-chip">👥 ${participants.filter((p) => p.participates).length} Players in Draw</span>
      <span class="meta-chip">${group.is_drawn ? "✅ Names Drawn" : "⏳ Draw Pending"}</span>
    `;

    const orgMember = participants.find((p) => p.is_organiser && p.participates);
    document.getElementById("org-my-portal-wrap").innerHTML = orgMember
      ? `<a href="${escHtml(orgMember.invite_path)}" target="_blank" class="btn btn-emerald btn-sm">
           🎅 Open My Own Secret Santa Portal (${escHtml(orgMember.name)}) &nearr;
         </a>`
      : "";

    document.getElementById("org-draw-alert").style.display = group.is_drawn ? "none" : "block";

    const canWebShare = typeof navigator !== "undefined" && typeof navigator.share === "function";
    const origin = window.location.origin;
    const listEl = document.getElementById("org-participants-list");
    listEl.innerHTML = participants
      .map((p) => {
        const fullLink = `${origin}${p.invite_path}`;
        const plainShareMsg = `🎁 Salem Fellowship Youth Secret Santa!\nHi ${p.name}, you're invited to ${group.title} (${group.celebration_date}, Budget: Up to ${group.budget_formatted}).\n\nOpen your private link to draw a name and create your Private Santa-Only Wish List:\n${fullLink}`;
        const waText = encodeURIComponent(plainShareMsg);
        const mailSubject = encodeURIComponent(`🎁 Salem Fellowship Youth Secret Santa — Private Link for ${p.name}`);
        const safeNameJs = escHtml(p.name).replace(/'/g, "\\'");

        let statusHtml = "";
        if (!p.participates) {
          statusHtml = `<span class="status-badge status-locked">Organiser Only (Not in draw)</span>`;
        } else if (!group.is_drawn) {
          statusHtml = `<span class="status-badge status-pending">⏳ Draw Not Run Yet</span>`;
        } else if (p.has_viewed_draw) {
          statusHtml = `<span class="status-badge status-unlocked">🎁 Viewed Secret Match</span>`;
        } else {
          statusHtml = `<span class="status-badge status-pending">✉️ Waiting to Open Link</span>`;
        }

        const waHref = buildWhatsAppDirectUrl(p.whatsapp, waText);
        const contactParts = [];
        if (p.age) contactParts.push(`🎂 Age: ${escHtml(p.age)}`);
        if (p.whatsapp) contactParts.push(`📱 ${escHtml(p.whatsapp)}`);
        if (p.email) contactParts.push(`📧 ${escHtml(p.email)}`);

        return `
          <div class="roster-row">
            <div>
              <div style="font-weight: 800; font-size: 1rem;">
                ${escHtml(p.name)}
                ${p.is_organiser ? '<span style="font-size: 0.75rem; color: var(--primary); margin-left: 6px;">(Organiser)</span>' : ""}
              </div>
              ${
                contactParts.length
                  ? `<div style="font-size: 0.81rem; color: var(--text-secondary); margin-top: 3px;">${contactParts.join(" &bull; ")}</div>`
                  : ""
              }
              <div style="margin-top: 6px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                ${statusHtml}
                <span style="font-size: 0.78rem; color: var(--text-muted);">🔒 Wish list hidden from organiser &amp; group</span>
              </div>
            </div>
            <div class="roster-actions">
              ${
                p.participates
                  ? `
                  <a href="${escHtml(p.invite_path)}" target="_blank" class="btn btn-primary btn-sm">
                    Open Portal &nearr;
                  </a>
                  ${
                    canWebShare
                      ? `<button type="button" class="btn btn-emerald btn-sm" onclick="OrganiserApp.nativeShare('${escHtml(fullLink)}', '${safeNameJs}')">
                           📲 Share
                         </button>`
                      : ""
                  }
                  <button type="button" class="btn btn-outline btn-sm" onclick="OrganiserApp.copyLink('${escHtml(fullLink)}', '${safeNameJs}')">
                    📋 Copy Link
                  </button>
                  <a href="${waHref}" target="_blank" rel="noopener" class="btn btn-emerald btn-sm">
                    💬 WhatsApp
                  </a>
                  <a href="mailto:${escHtml(p.email || "")}?subject=${mailSubject}&body=${waText}" class="btn btn-secondary btn-sm">
                    ✉️ Email
                  </a>
                `
                  : ""
              }
              ${
                !p.is_organiser
                  ? `<button type="button" class="btn btn-danger btn-sm" onclick="OrganiserApp.removeParticipant(${p.id}, '${safeNameJs}')">✕</button>`
                  : ""
              }
            </div>
          </div>
        `;
      })
      .join("");

    // Exclusions summary
    const byId = Object.fromEntries(participants.map((p) => [p.id, p.name]));
    const exclEl = document.getElementById("org-exclusions-summary");
    if (!exclusions.length) {
      exclEl.innerHTML = "No exclusions configured — everyone can draw anyone else.";
    } else {
      exclEl.innerHTML = exclusions
        .map((ex) => `<div>&bull; <strong>${escHtml(byId[ex.giver_id])}</strong> won't draw <strong>${escHtml(byId[ex.excluded_receiver_id])}</strong></div>`)
        .join("");
    }
  },

  async copyLink(url, name) {
    await window.copyTextSafe(url);
    showToast(`Copied private invite link for ${name}!`, "success");
  },

  async nativeShare(url, name) {
    const g = this.state.group;
    if (navigator.share) {
      try {
        await navigator.share({
          title: `🎁 Salem Fellowship Youth Secret Santa — ${g.title}`,
          text: `Hi ${name}! Open your private Salem Fellowship Youth Secret Santa link for ${g.title} (${g.celebration_date}, Budget: Up to ${g.budget_formatted}):`,
          url,
        });
        return;
      } catch (_) {
        // User cancelled native share sheet
      }
    }
    await this.copyLink(url, name);
  },

  async copyGroupCode() {
    await window.copyTextSafe(this.state.group.public_code);
    showToast(`Copied Group Code ${this.state.group.public_code}!`, "success");
  },

  async addParticipant() {
    const nameEl = document.getElementById("new-member-name");
    const ageEl = document.getElementById("new-member-age");
    const emailEl = document.getElementById("new-member-email");
    const waEl = document.getElementById("new-member-whatsapp");

    const name = nameEl.value.trim();
    const age = parseInt(ageEl.value, 10);
    const email = emailEl.value.trim();
    const whatsapp = waEl.value.trim();

    if (!name) {
      showToast("Enter the participant's full name.", "error");
      return;
    }
    if (!age || age < 5 || age > 120) {
      showToast("Enter a valid age (5–120).", "error");
      return;
    }
    if (email && !email.includes("@")) {
      showToast("Enter a valid Mail ID.", "error");
      return;
    }
    if (whatsapp.replace(/\D/g, "").length < 10) {
      showToast("Enter a valid 10-digit WhatsApp number.", "error");
      return;
    }

    const res = await fetch(`/api/organiser/${encodeURIComponent(this.token)}/participants`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, age, email, whatsapp }),
    });
    const data = await res.json();
    if (!res.ok) {
      const msg = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
      showToast(msg || "Could not add member.", "error");
      return;
    }
    nameEl.value = "";
    ageEl.value = "";
    emailEl.value = "";
    waEl.value = "";
    showToast(`Registered ${name}! Tap 'Draw Names Now' to assign matches.`, "success");
    await this.refresh();
  },

  async removeParticipant(id, name) {
    if (!confirm(`Remove ${name} from the group? Names will need to be redrawn.`)) return;
    const res = await fetch(`/api/organiser/${encodeURIComponent(this.token)}/participants/${id}`, {
      method: "DELETE",
    });
    if (!res.ok) {
      const err = await res.json();
      showToast(err.detail || "Failed to remove participant.", "error");
      return;
    }
    showToast(`Removed ${name}.`, "default");
    await this.refresh();
  },

  async redrawNames(skipConfirm = false) {
    if (!skipConfirm && this.state.group.is_drawn) {
      if (!confirm("Redraw all Secret Santa assignments? Every member will receive a fresh random match.")) {
        return;
      }
    }
    const res = await fetch(`/api/organiser/${encodeURIComponent(this.token)}/draw`, {
      method: "POST",
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || "Could not draw names.", "error");
      return;
    }
    showToast("Secret Santa names drawn successfully! 🎁", "success");
    await this.refresh();
  },

  openSettingsModal() {
    const g = this.state.group;
    document.getElementById("edit-group-title").value = g.title;
    document.getElementById("edit-group-date").value = g.celebration_date;
    document.getElementById("edit-group-budget").value = g.budget_inr;
    document.getElementById("edit-group-message").value = g.invitation_message;
    document.getElementById("org-settings-modal").classList.add("open");
  },

  closeSettingsModal() {
    document.getElementById("org-settings-modal").classList.remove("open");
  },

  async saveSettings() {
    const res = await fetch(`/api/organiser/${encodeURIComponent(this.token)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: document.getElementById("edit-group-title").value.trim(),
        celebration_date: document.getElementById("edit-group-date").value.trim(),
        budget_inr: parseFloat(document.getElementById("edit-group-budget").value) || 0,
        invitation_message: document.getElementById("edit-group-message").value.trim(),
      }),
    });
    if (!res.ok) {
      showToast("Could not update details.", "error");
      return;
    }
    this.closeSettingsModal();
    showToast("Celebration details updated!", "success");
    await this.refresh();
  },

  openExclusionsModal() {
    const active = this.state.participants.filter((p) => p.participates);
    const existingSet = new Set(
      this.state.exclusions.map((ex) => `${ex.giver_id}:${ex.excluded_receiver_id}`)
    );

    const editor = document.getElementById("org-exclusions-editor");
    editor.innerHTML = active
      .map(
        (giver) => `
        <div style="background: var(--surface-muted); border-radius: 12px; padding: 12px 14px; margin-bottom: 10px;">
          <div style="font-weight: 700; margin-bottom: 8px;">${escHtml(giver.name)} won't draw:</div>
          <div style="display: flex; flex-wrap: wrap; gap: 10px;">
            ${active
              .filter((r) => r.id !== giver.id)
              .map(
                (r) => `
                <label style="display: inline-flex; align-items: center; gap: 6px; background: #fff; padding: 5px 10px; border-radius: 999px; border: 1px solid var(--border); font-size: 0.85rem; cursor: pointer;">
                  <input
                    type="checkbox"
                    class="js-org-excl"
                    data-giver="${giver.id}"
                    data-receiver="${r.id}"
                    ${existingSet.has(`${giver.id}:${r.id}`) ? "checked" : ""}
                  />
                  <span>${escHtml(r.name)}</span>
                </label>
              `
              )
              .join("")}
          </div>
        </div>
      `
      )
      .join("");

    document.getElementById("org-exclusions-modal").classList.add("open");
  },

  closeExclusionsModal() {
    document.getElementById("org-exclusions-modal").classList.remove("open");
  },

  async saveExclusions() {
    const pairs = [];
    document.querySelectorAll(".js-org-excl:checked").forEach((cb) => {
      pairs.push({
        giver_id: Number(cb.dataset.giver),
        excluded_receiver_id: Number(cb.dataset.receiver),
      });
    });

    const res = await fetch(`/api/organiser/${encodeURIComponent(this.token)}/exclusions`, {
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
    showToast("Exclusions saved! Click 'Redraw All Names' to apply them to a fresh draw.", "success");
    await this.refresh();
  },
};


// ============================================================================
// MEMBER PRIVATE PORTAL CONTROLLER
// ============================================================================
window.MemberApp = {
  token: null,
  state: null,
  messages: { to_my_recipient: [], from_my_santa: [] },
  activeTab: "giftee",
  modalOffset: 0,
  modalLimit: 24,
  searchTimer: null,

  async init() {
    const root = document.getElementById("member-app");
    if (!root) return;
    this.token = root.dataset.token;
    localStorage.setItem("active_member_token", this.token);
    await this.refresh();
    await this.refreshMessages();
  },

  async refresh() {
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}`);
    if (!res.ok) {
      showToast("Could not load member portal.", "error");
      return;
    }
    this.state = await res.json();
    localStorage.setItem("active_member_name", this.state.me.name);
    this.render();
  },

  async refreshMessages() {
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/messages`);
    if (res.ok) {
      this.messages = await res.json();
      this.renderChats();
    }
  },

  switchTab(tab) {
    this.activeTab = tab;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    document.getElementById("tab-panel-giftee").style.display = tab === "giftee" ? "block" : "none";
    document.getElementById("tab-panel-my-wishlist").style.display = tab === "my-wishlist" ? "block" : "none";
    document.getElementById("tab-panel-roster").style.display = tab === "roster" ? "block" : "none";
  },

  render() {
    const { me, group, assigned_recipient, recipient_wishlist, my_wishlist, roster } = this.state;

    document.getElementById("mem-group-title").textContent = group.title;
    document.getElementById("mem-welcome-msg").textContent = group.invitation_message;
    document.getElementById("mem-meta-chips").innerHTML = `
      <span class="meta-chip">📅 ${escHtml(group.celebration_date)}</span>
      <span class="meta-chip">💰 Budget: Up to ${escHtml(group.budget_formatted)}</span>
      // <span class="meta-chip">👑 Organised by ${escHtml(group.organiser_name)}</span>
    `;

    document.getElementById("mem-org-link-wrap").innerHTML = group.organiser_dashboard_url
      ? `<a href="${escHtml(group.organiser_dashboard_url)}" class="btn btn-outline btn-sm">⚙️ Organiser Dashboard</a>`
      : "";

    document.getElementById("my-wishlist-count").textContent = my_wishlist.length;

    // Draw stage visibility
    const revealStage = document.getElementById("draw-reveal-stage");
    const pendingStage = document.getElementById("draw-pending-stage");
    const matchedBanner = document.getElementById("matched-banner");

    if (!group.is_drawn) {
      revealStage.style.display = "none";
      pendingStage.style.display = "block";
      matchedBanner.style.display = "none";
    } else if ((!me.has_viewed_draw && me.can_draw_now) || this.replayMode) {
      revealStage.style.display = "block";
      pendingStage.style.display = "none";
      matchedBanner.style.display = this.replayMode && assigned_recipient ? "flex" : "none";
      this.drawWheelCanvas();
    } else if (assigned_recipient) {
      revealStage.style.display = "none";
      pendingStage.style.display = "none";
      matchedBanner.style.display = "flex";
    }

    if (assigned_recipient) {
      document.getElementById("matched-recipient-name").textContent = assigned_recipient.age
        ? `${assigned_recipient.name} (Age ${assigned_recipient.age})`
        : assigned_recipient.name;
      document.querySelectorAll(".js-recipient-name").forEach((el) => {
        el.textContent = assigned_recipient.name;
      });
      document.getElementById("tab-giftee-label").textContent = `${assigned_recipient.name}'s Private Wish List (${(recipient_wishlist || []).length})`;
    }

    // Tab 1: Giftee private wish list
    if (assigned_recipient && me.has_viewed_draw) {
      document.getElementById("giftee-locked-notice").style.display = "none";
      document.getElementById("giftee-unlocked-content").style.display = "block";
      this.renderRecipientWishlist(recipient_wishlist || [], assigned_recipient.name, group.budget_inr);
    } else {
      document.getElementById("giftee-locked-notice").style.display = "block";
      document.getElementById("giftee-unlocked-content").style.display = "none";
    }

    // Tab 2: My own private wish list
    this.renderMyWishlist(my_wishlist);

    // Tab 3: Group Roster & Privacy Lock proof
    this.renderRoster(roster);
  },

  getWheelCandidates() {
    const others = (this.state?.roster || []).filter((r) => !r.is_me);
    if (!others.length) return [{ id: 0, name: "Secret Match" }];
    if (others.length === 1) {
      return [others[0], others[0], others[0], others[0]];
    }
    if (others.length === 2) {
      return [others[0], others[1], others[0], others[1]];
    }
    return others;
  },

  drawWheelCanvas() {
    const canvas = document.getElementById("santa-wheel-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const size = canvas.width;
    const cx = size / 2;
    const cy = size / 2;
    const radius = size / 2 - 6;

    const candidates = this.getWheelCandidates();
    const n = candidates.length;
    const sliceRad = (2 * Math.PI) / n;

    // Use active Christmas theme wheel palette (with classic fallback)
    const activeTheme = document.documentElement.getAttribute("data-theme") || "santa-evergreen";
    const palette =
      (window.CHRISTMAS_THEMES && window.CHRISTMAS_THEMES[activeTheme] && window.CHRISTMAS_THEMES[activeTheme].wheel) ||
      ["#6E0D25", "#145A32", "#B8142C", "#9E7408", "#4A0718", "#1E7B46"];

    ctx.clearRect(0, 0, size, size);

    for (let i = 0; i < n; i++) {
      const startAngle = -Math.PI / 2 + i * sliceRad;
      const endAngle = startAngle + sliceRad;

      let colorIdx = i % palette.length;
      if (i === n - 1 && colorIdx === 0 && palette.length > 1) {
        colorIdx = 1;
      }

      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, radius, startAngle, endAngle);
      ctx.closePath();
      ctx.fillStyle = palette[colorIdx];
      ctx.fill();

      // Golden spoke divider
      ctx.lineWidth = 3;
      ctx.strokeStyle = "#FFD54F";
      ctx.stroke();

      // Festive gold pearl dot on outer rim of each slice
      const midAngle = startAngle + sliceRad / 2;
      const dotX = cx + (radius - 14) * Math.cos(startAngle);
      const dotY = cy + (radius - 14) * Math.sin(startAngle);
      ctx.beginPath();
      ctx.arc(dotX, dotY, 4.5, 0, 2 * Math.PI);
      ctx.fillStyle = "#FFF8E1";
      ctx.fill();

      // Draw Player Name radially along slice center
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(midAngle);
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillStyle = "#FFFFFF";
      const fontSize = n > 14 ? 16 : n > 9 ? 20 : 23;
      ctx.font = `800 ${fontSize}px Nunito, sans-serif`;
      ctx.shadowColor = "rgba(0, 0, 0, 0.55)";
      ctx.shadowBlur = 4;
      const rawName = candidates[i].name || "";
      const displayLabel = rawName.length > 15 ? rawName.slice(0, 14) + "…" : rawName;
      ctx.fillText(displayLabel, radius - 30, 0);
      ctx.restore();
    }
  },

  playTickAudio(freq = 520, duration = 0.03) {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      if (!this._audioCtx) this._audioCtx = new AudioCtx();
      const ctx = this._audioCtx;
      if (ctx.state === "suspended") ctx.resume();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(freq, ctx.currentTime);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + duration);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + duration);
    } catch (_) {}
  },

  playWinChime() {
    const notes = [523.25, 659.25, 783.99, 1046.5];
    notes.forEach((f, idx) => {
      setTimeout(() => this.playTickAudio(f, 0.18), idx * 110);
    });
  },

  openWheelReplay() {
    this.replayMode = true;
    document.getElementById("wheel-result-callout").style.display = "none";
    document.getElementById("close-replay-btn").style.display = "inline-flex";
    const spinBtn = document.getElementById("spin-wheel-btn");
    if (spinBtn) {
      spinBtn.disabled = false;
      spinBtn.textContent = "🎡 Spin the Christmas Wheel!";
    }
    this.render();
    document.getElementById("draw-reveal-stage").scrollIntoView({ behavior: "smooth", block: "center" });
  },

  hideWheelReplay() {
    this.replayMode = false;
    this.render();
    this.switchTab("giftee");
  },

  async spinWheelAndReveal() {
    if (this.isSpinning) return;
    this.isSpinning = true;

    const spinBtn = document.getElementById("spin-wheel-btn");
    const pointer = document.getElementById("wheel-pointer");
    const canvas = document.getElementById("santa-wheel-canvas");
    const callout = document.getElementById("wheel-result-callout");

    if (callout) callout.style.display = "none";
    if (spinBtn) {
      spinBtn.disabled = true;
      spinBtn.textContent = "🎡 Spinning the Christmas Wheel...";
    }

    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/reveal`, {
      method: "POST",
    });
    const data = await res.json();
    if (!res.ok) {
      this.isSpinning = false;
      if (spinBtn) {
        spinBtn.disabled = false;
        spinBtn.textContent = "🎡 Spin the Christmas Wheel!";
      }
      showToast(data.detail || "Could not draw name.", "error");
      return;
    }

    const winner = data.assigned_recipient;
    const candidates = this.getWheelCandidates();
    const n = candidates.length;
    const sliceDeg = 360 / n;

    // Locate winner slice on the wheel
    let winnerIdx = candidates.findIndex(
      (c) => c.id === winner.id || c.name.toLowerCase() === winner.name.toLowerCase()
    );
    if (winnerIdx < 0) winnerIdx = 0;

    // Compute exact clockwise rotation so winnerIdx lands dead-center under 12 o'clock pointer
    const centerDeg = (winnerIdx + 0.5) * sliceDeg;
    const jitter = (Math.random() - 0.5) * 0.34 * sliceDeg;
    const desiredMod = (360 - ((centerDeg + jitter) % 360) + 360) % 360;

    this.currentWheelDeg = this.currentWheelDeg || 0;
    const currentMod = ((this.currentWheelDeg % 360) + 360) % 360;
    const extraSpins = 7 * 360;
    const deltaDeg = extraSpins + ((desiredMod - currentMod + 360) % 360);
    this.currentWheelDeg += deltaDeg;

    if (pointer) pointer.classList.add("ticking");
    if (canvas) {
      canvas.style.transition = "transform 5s cubic-bezier(0.14, 0.86, 0.22, 1)";
      canvas.style.transform = `rotate(${this.currentWheelDeg}deg)`;
    }

    // Play decelerating wooden wheel ticks
    const tickSchedule = [120, 250, 390, 540, 700, 880, 1080, 1300, 1550, 1830, 2150, 2520, 2940, 3420, 3960, 4520];
    tickSchedule.forEach((ms) => {
      setTimeout(() => {
        if (this.isSpinning) this.playTickAudio(460 + Math.random() * 80, 0.025);
      }, ms);
    });

    setTimeout(async () => {
      if (pointer) pointer.classList.remove("ticking");
      this.isSpinning = false;

      if (window.launchChristmasConfetti) window.launchChristmasConfetti();
      this.playWinChime();

      if (callout) {
        callout.style.display = "block";
        document.getElementById("wheel-winner-text").textContent = winner.age
          ? `🎄 ${winner.name} (Age ${winner.age}) 🎁`
          : `🎄 ${winner.name} 🎁`;
      }
      if (spinBtn) {
        spinBtn.disabled = false;
        spinBtn.textContent = "🎡 Spin Again";
      }
      document.getElementById("close-replay-btn").style.display = "inline-flex";

      showToast(`🎄 Ho Ho Ho! The Wheel selected ${winner.name}!`, "success");

      // Refresh data while keeping the celebratory wheel visible for a moment before transitioning
      const wasFirstReveal = !this.replayMode;
      this.replayMode = true;
      await this.refresh();
      await this.refreshMessages();
      this.switchTab("giftee");

      if (wasFirstReveal) {
        setTimeout(() => {
          this.replayMode = false;
          this.render();
        }, 2800);
      }
    }, 5100);
  },

  renderRecipientWishlist(items, recipientName, budgetInr) {
    const container = document.getElementById("recipient-wishlist-list");
    if (!items.length) {
      container.innerHTML = `
        <div style="text-align: center; padding: 28px 18px; background: var(--surface-muted); border-radius: 14px;">
          <div style="font-size: 2.2rem; margin-bottom: 6px;">📝</div>
          <div style="font-weight: 700; margin-bottom: 4px;">${escHtml(recipientName)} hasn't added items to their wish list yet.</div>
          <div style="font-size: 0.88rem; color: var(--text-secondary);">
            Send ${escHtml(recipientName)} an anonymous question on the right to ask what they'd love, or browse the <a href="/gift-finder" target="_blank">Amazon.in Gift Finder</a>!
          </div>
        </div>
      `;
      return;
    }

    container.innerHTML = items
      .map((item) => {
        const withinBudget = item.price_inr != null && budgetInr > 0 && item.price_inr <= budgetInr;
        const imgSrc = item.image_url || window.FALLBACK_GIFT_SVG;
        return `
          <div class="wishlist-card ${item.santa_private_reserved ? "reserved-by-santa" : ""}">
            <div class="wishlist-thumb">
              <img src="${escHtml(imgSrc)}" alt="${escHtml(item.title)}" onerror="this.src=window.FALLBACK_GIFT_SVG" />
            </div>
            <div class="wishlist-info">
              <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 4px;">
                <span class="priority-badge priority-${escHtml(item.priority)}">${priorityLabel(item.priority)}</span>
                ${item.price_formatted ? `<strong style="font-size: 1.02rem;">${escHtml(item.price_formatted)}</strong>` : ""}
                ${withinBudget ? '<span class="status-badge status-unlocked">✓ Within Budget</span>' : ""}
                ${item.santa_private_reserved ? '<span class="status-badge status-unlocked">🎅 Your Chosen Gift (Hidden from ' + escHtml(recipientName) + ')</span>' : ""}
              </div>
              <div style="font-weight: 700; font-size: 0.95rem; line-height: 1.35; margin-bottom: 4px;">
                ${escHtml(item.title)}
              </div>
              ${item.note ? `<div style="font-size: 0.84rem; color: var(--text-secondary); background: var(--surface-muted); padding: 6px 10px; border-radius: 8px; margin-top: 4px;">💬 Note from ${escHtml(recipientName)}: "${escHtml(item.note)}"</div>` : ""}
              ${
                item.amazon_url
                  ? `<div class="product-link-bar">
                       <span>🔗</span>
                       <a href="${escHtml(item.amazon_url)}" target="_blank" rel="noopener">${escHtml(item.amazon_url)}</a>
                     </div>`
                  : ""
              }
              <div class="wishlist-actions">
                ${
                  item.amazon_url
                    ? `<a href="${escHtml(item.amazon_url)}" target="_blank" rel="noopener" class="btn btn-primary btn-sm">
                         ${item.amazon_url.toLowerCase().includes("amazon.") ? "🛒 View / Buy on Amazon.in &nearr;" : "🛒 Open Product Link &nearr;"}
                       </a>`
                    : ""
                }
                <button
                  type="button"
                  class="btn ${item.santa_private_reserved ? "btn-emerald" : "btn-secondary"} btn-sm"
                  onclick="MemberApp.toggleReserve(${item.id}, ${!item.santa_private_reserved})"
                >
                  ${item.santa_private_reserved ? "✓ Marked as Buying" : "Mark as Buying (Private)"}
                </button>
              </div>
            </div>
          </div>
        `;
      })
      .join("");
  },

  async toggleReserve(itemId, reserved) {
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/recipient-wishlist/${itemId}/reserve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reserved }),
    });
    if (!res.ok) {
      showToast("Could not update gift choice.", "error");
      return;
    }
    showToast(
      reserved
        ? "Marked as your gift choice! (Completely hidden from your giftee)"
        : "Unmarked gift choice.",
      "success"
    );
    await this.refresh();
  },

  renderMyWishlist(items) {
    const container = document.getElementById("my-wishlist-list");
    if (!items.length) {
      container.innerHTML = `
        <div style="text-align: center; padding: 30px 18px; background: var(--surface-muted); border-radius: 14px;">
          <div style="font-size: 2.2rem; margin-bottom: 6px;">🎁</div>
          <div style="font-weight: 700; margin-bottom: 4px;">Your private wish list is empty!</div>
          <div style="font-size: 0.88rem; color: var(--text-secondary); margin-bottom: 14px;">
            Pick gifts from our 360+ Amazon.in catalog or paste any Amazon link. Remember: <strong>only the 1 person who picked your name</strong> can see what you add!
          </div>
          <button type="button" class="btn btn-primary btn-sm" onclick="MemberApp.openCatalogModal()">
            🛍️ Browse 360+ Amazon.in Gifts
          </button>
        </div>
      `;
      return;
    }

    container.innerHTML = items
      .map((item) => {
        const imgSrc = item.image_url || window.FALLBACK_GIFT_SVG;
        return `
          <div class="wishlist-card">
            <div class="wishlist-thumb">
              <img src="${escHtml(imgSrc)}" alt="${escHtml(item.title)}" onerror="this.src=window.FALLBACK_GIFT_SVG" />
            </div>
            <div class="wishlist-info">
              <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 4px;">
                <select
                  class="select-field"
                  style="width: auto; padding: 4px 10px; font-size: 0.78rem; font-weight: 700;"
                  onchange="MemberApp.updateItemPriority(${item.id}, this.value)"
                >
                  <option value="must_have" ${item.priority === "must_have" ? "selected" : ""}>⭐ Must Have</option>
                  <option value="would_love" ${item.priority === "would_love" ? "selected" : ""}>❤️ Would Love</option>
                  <option value="nice_to_have" ${item.priority === "nice_to_have" ? "selected" : ""}>✨ Nice to Have</option>
                </select>
                ${item.price_formatted ? `<strong>${escHtml(item.price_formatted)}</strong>` : ""}
                <span style="font-size: 0.76rem; color: var(--emerald); font-weight: 700;">🔒 Visible only to your Secret Santa</span>
              </div>
              <div style="font-weight: 700; font-size: 0.94rem; line-height: 1.35;">${escHtml(item.title)}</div>
              ${item.note ? `<div style="font-size: 0.83rem; color: var(--text-secondary); margin-top: 4px;">Note: "${escHtml(item.note)}"</div>` : ""}
              ${
                item.amazon_url
                  ? `<div class="product-link-bar">
                       <span>🔗</span>
                       <a href="${escHtml(item.amazon_url)}" target="_blank" rel="noopener">${escHtml(item.amazon_url)}</a>
                     </div>`
                  : ""
              }
              <div class="wishlist-actions">
                ${
                  item.amazon_url
                    ? `<a href="${escHtml(item.amazon_url)}" target="_blank" rel="noopener" class="btn btn-outline btn-sm">
                         ${item.amazon_url.toLowerCase().includes("amazon.") ? "View on Amazon.in &nearr;" : "Open Product Link &nearr;"}
                       </a>`
                    : ""
                }
                <button type="button" class="btn btn-danger btn-sm" onclick="MemberApp.deleteWishlistItem(${item.id})">
                  Remove
                </button>
              </div>
            </div>
          </div>
        `;
      })
      .join("");
  },

  async updateItemPriority(itemId, priority) {
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/wishlist/${itemId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ priority }),
    });
    if (res.ok) {
      showToast("Updated gift priority!", "success");
      await this.refresh();
    }
  },

  async deleteWishlistItem(itemId) {
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/wishlist/${itemId}`, {
      method: "DELETE",
    });
    if (res.ok) {
      showToast("Removed item from your private wish list.", "default");
      await this.refresh();
    }
  },

  renderRoster(roster) {
    const wrap = document.getElementById("roster-list");
    wrap.innerHTML = roster
      .map((r) => {
        let badgeHtml = "";
        let actionHtml = "";

        if (r.wishlist_access === "owner") {
          badgeHtml = `<span class="status-badge status-unlocked">🟢 Your Own Wish List (Owner)</span>`;
          actionHtml = `<button type="button" class="btn btn-outline btn-sm" onclick="MemberApp.switchTab('my-wishlist')">Edit My Wish List</button>`;
        } else if (r.wishlist_access === "secret_santa") {
          badgeHtml = `<span class="status-badge status-unlocked">🔓 Picked by You! Wish List Unlocked</span>`;
          actionHtml = `<button type="button" class="btn btn-primary btn-sm" onclick="MemberApp.switchTab('giftee')">View ${escHtml(r.name)}'s Wish List</button>`;
        } else {
          badgeHtml = `<span class="status-badge status-locked">🔒 Private — Visible ONLY to ${escHtml(r.name)}'s Secret Santa</span>`;
          actionHtml = `<button type="button" class="btn btn-secondary btn-sm" onclick="MemberApp.verifyPrivacyLock(${r.id}, '${escHtml(r.name).replace(/'/g, "\\'")}')">🔒 Verify Privacy Lock</button>`;
        }

        return `
          <div class="roster-row">
            <div>
              <div style="font-weight: 800; font-size: 1rem;">
                ${escHtml(r.name)}
                ${r.is_me ? '<span style="color: var(--primary); font-size: 0.8rem;"> (You)</span>' : ""}
              </div>
              <div style="margin-top: 5px;">${badgeHtml}</div>
            </div>
            <div>${actionHtml}</div>
          </div>
        `;
      })
      .join("");
  },

  async verifyPrivacyLock(targetId, targetName) {
    const res = await fetch(`/api/participants/${targetId}/wishlist`, {
      headers: { "X-Participant-Token": this.token },
    });
    const data = await res.json();
    if (res.status === 403) {
      showToast(`🔒 HTTP 403 Enforced: ${data.detail}`, "error");
    } else {
      showToast(`Access role: ${data.access_role}`, "success");
    }
  },

  // Anonymous Chats
  editingMessageId: null,

  renderChatBubble(m) {
    const isEditing = m.is_mine && this.editingMessageId === m.id;
    const actionsHtml = m.is_mine && !isEditing
      ? `
        <div class="chat-bubble-actions">
          <button type="button" class="chat-action-btn" onclick="MemberApp.startEditMessage(${m.id})" title="Edit message">✏️ Edit</button>
          <button type="button" class="chat-action-btn chat-action-delete" onclick="MemberApp.deleteMessage(${m.id})" title="Delete message">🗑️ Delete</button>
        </div>
      `
      : "";

    const bodyHtml = isEditing
      ? `
        <div class="chat-inline-edit">
          <input
            type="text"
            id="chat-edit-input-${m.id}"
            class="input-field chat-edit-input"
            value="${escHtml(m.content)}"
            maxlength="1000"
            onkeydown="if(event.key==='Enter'){event.preventDefault();MemberApp.saveEditMessage(${m.id});}else if(event.key==='Escape'){MemberApp.cancelEditMessage();}"
          />
          <div class="chat-edit-btns">
            <button type="button" class="chat-action-btn chat-action-save" onclick="MemberApp.saveEditMessage(${m.id})">✓ Save</button>
            <button type="button" class="chat-action-btn" onclick="MemberApp.cancelEditMessage()">Cancel</button>
          </div>
        </div>
      `
      : `<div class="chat-text">${escHtml(m.content)}</div>`;

    return `
      <div class="chat-bubble ${m.is_mine ? "mine" : "theirs"}">
        <div class="chat-bubble-header">
          <div class="chat-sender">${escHtml(m.sender_label)}</div>
          ${actionsHtml}
        </div>
        ${bodyHtml}
      </div>
    `;
  },

  renderChats() {
    const toBox = document.getElementById("chat-to-recipient-box");
    if (toBox) {
      if (!this.messages.to_my_recipient.length) {
        toBox.innerHTML = `<div style="color: var(--text-muted); font-size: 0.85rem; text-align: center; padding: 14px;">No anonymous questions sent yet. Ask your giftee for a hint!</div>`;
      } else {
        toBox.innerHTML = this.messages.to_my_recipient
          .map((m) => this.renderChatBubble(m))
          .join("");
        if (!this.editingMessageId) toBox.scrollTop = toBox.scrollHeight;
      }
    }

    const fromBox = document.getElementById("chat-from-santa-box");
    if (fromBox) {
      if (!this.messages.from_my_santa.length) {
        fromBox.innerHTML = `<div style="color: var(--text-muted); font-size: 0.85rem; text-align: center; padding: 14px;">No messages from your Secret Santa yet. You can also drop them a helpful hint here!</div>`;
      } else {
        fromBox.innerHTML = this.messages.from_my_santa
          .map((m) => this.renderChatBubble(m))
          .join("");
        if (!this.editingMessageId) fromBox.scrollTop = fromBox.scrollHeight;
      }
    }

    if (this.editingMessageId) {
      const inp = document.getElementById(`chat-edit-input-${this.editingMessageId}`);
      if (inp) {
        inp.focus();
        inp.setSelectionRange(inp.value.length, inp.value.length);
      }
    }
  },

  startEditMessage(messageId) {
    this.editingMessageId = messageId;
    this.renderChats();
  },

  cancelEditMessage() {
    this.editingMessageId = null;
    this.renderChats();
  },

  async saveEditMessage(messageId) {
    const inp = document.getElementById(`chat-edit-input-${messageId}`);
    if (!inp) return;
    const content = inp.value.trim();
    if (!content) {
      showToast("Message cannot be empty.", "error");
      return;
    }
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/messages/${messageId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    });
    if (res.ok) {
      this.editingMessageId = null;
      showToast("Message updated!", "success");
      await this.refreshMessages();
    } else {
      const d = await res.json().catch(() => ({}));
      showToast(d.detail || "Could not edit message.", "error");
    }
  },

  async deleteMessage(messageId) {
    if (!confirm("Delete this message? It will be removed from the chat for both of you.")) return;
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/messages/${messageId}`, {
      method: "DELETE",
    });
    if (res.ok) {
      if (this.editingMessageId === messageId) this.editingMessageId = null;
      showToast("Message deleted.", "success");
      await this.refreshMessages();
    } else {
      const d = await res.json().catch(() => ({}));
      showToast(d.detail || "Could not delete message.", "error");
    }
  },

  async sendToRecipient() {
    const inp = document.getElementById("chat-to-recipient-input");
    const content = inp.value.trim();
    if (!content) return;
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/messages/to-recipient`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    });
    if (res.ok) {
      inp.value = "";
      showToast("Sent anonymous message to your giftee!", "success");
      await this.refreshMessages();
    }
  },

  async replyToSanta() {
    const inp = document.getElementById("chat-from-santa-input");
    const content = inp.value.trim();
    if (!content) return;
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/messages/to-santa`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    });
    if (res.ok) {
      inp.value = "";
      showToast("Sent reply to your Secret Santa!", "success");
      await this.refreshMessages();
    } else {
      const d = await res.json();
      showToast(d.detail || "Cannot send message yet.", "error");
    }
  },

  // Embedded Amazon Catalog Modal
  async openCatalogModal() {
    document.getElementById("catalog-picker-modal").classList.add("open");
    await this.searchModalCatalog(true);
  },

  closeCatalogModal() {
    document.getElementById("catalog-picker-modal").classList.remove("open");
  },

  debouncedCatalogSearch() {
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.searchModalCatalog(true), 220);
  },

  async searchModalCatalog(reset = true) {
    if (reset) this.modalOffset = 0;
    const q = document.getElementById("modal-gf-search").value.trim();
    const cat = document.getElementById("modal-gf-category").value;
    const maxP = document.getElementById("modal-gf-maxprice").value;
    const sort = document.getElementById("modal-gf-sort").value;

    const params = new URLSearchParams({
      offset: this.modalOffset,
      limit: this.modalLimit,
      sort,
    });
    if (q) params.set("q", q);
    if (cat && cat !== "all") params.set("category", cat);
    if (maxP) params.set("max_price", maxP);

    const res = await fetch(`/api/gifts?${params.toString()}`);
    const data = await res.json();

    // Populate categories dropdown once
    const catSelect = document.getElementById("modal-gf-category");
    if (catSelect.options.length <= 1 && data.categories) {
      data.categories.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.name;
        opt.textContent = `${c.name} (${c.count})`;
        catSelect.appendChild(opt);
      });
    }

    document.getElementById("modal-gf-results-info").textContent =
      `Showing ${Math.min(this.modalOffset + data.items.length, data.total)} of ${data.total} Amazon.in products`;

    const existingIds = new Set(
      (this.state.my_wishlist || []).map((it) => it.catalog_gift_id).filter(Boolean)
    );

    const grid = document.getElementById("modal-gf-grid");
    if (reset) grid.innerHTML = "";

    data.items.forEach((g) => {
      const added = existingIds.has(g.id);
      const card = document.createElement("div");
      card.className = "gift-card";
      card.innerHTML = `
        <div class="gift-img-wrap">
          ${g.trending ? '<span class="badge-trending">🔥 Trending</span>' : ""}
          <span class="badge-likes">❤️ ${g.likes.toLocaleString("en-IN")}</span>
          <img src="${escHtml(g.image_url)}" alt="${escHtml(g.title)}" loading="lazy" onerror="this.src=window.FALLBACK_GIFT_SVG" />
        </div>
        <div class="gift-body">
          <div class="gift-price-row">
            <span class="gift-price">${escHtml(g.price_formatted)}</span>
          </div>
          <div class="gift-cat">${escHtml(g.category)} &bull; ${escHtml(g.subcategory)}</div>
          <p class="gift-title" title="${escHtml(g.title)}">${escHtml(g.title)}</p>
          <div class="gift-actions">
            <button
              type="button"
              id="modal-add-btn-${g.id}"
              class="btn ${added ? "btn-emerald" : "btn-primary"} btn-sm"
              style="flex: 1;"
              onclick="MemberApp.addCatalogGiftToWishlist(${g.id})"
              ${added ? "disabled" : ""}
            >
              ${added ? "✓ In Wish List" : "+ Add to Wish List"}
            </button>
            <a href="${escHtml(g.amazon_url)}" target="_blank" rel="noopener" class="btn btn-secondary btn-sm" title="View on Amazon.in">
              &nearr;
            </a>
          </div>
        </div>
      `;
      grid.appendChild(card);
    });

    const loadMoreBtn = document.getElementById("modal-gf-loadmore");
    loadMoreBtn.style.display = this.modalOffset + data.items.length < data.total ? "inline-flex" : "none";
  },

  async loadMoreModalCatalog() {
    this.modalOffset += this.modalLimit;
    await this.searchModalCatalog(false);
  },

  async addCatalogGiftToWishlist(giftId) {
    const btn = document.getElementById(`modal-add-btn-${giftId}`);
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Adding...";
    }
    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/wishlist`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ catalog_gift_id: giftId, priority: "would_love" }),
    });
    if (res.ok) {
      if (btn) {
        btn.className = "btn btn-emerald btn-sm";
        btn.textContent = "✓ In Wish List";
      }
      showToast("Added Amazon.in gift to your Private Wish List! 🔒", "success");
      await this.refresh();
    } else {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "+ Add to Wish List";
      }
      showToast("Could not add gift.", "error");
    }
  },

  // Custom Product Link & Photo Modal
  customPhotoDataUrl: null,

  openCustomGiftModal() {
    document.getElementById("custom-amazon-url").value = "";
    document.getElementById("custom-gift-title").value = "";
    document.getElementById("custom-gift-price").value = "";
    document.getElementById("custom-gift-image").value = "";
    document.getElementById("custom-gift-note").value = "";
    this.clearCustomPhoto();
    document.getElementById("custom-gift-modal").classList.add("open");
  },

  closeCustomGiftModal() {
    document.getElementById("custom-gift-modal").classList.remove("open");
  },

  updateCustomPhotoPreview(src) {
    const wrap = document.getElementById("custom-photo-preview-wrap");
    const img = document.getElementById("custom-photo-preview-img");
    if (!wrap || !img) return;
    if (src) {
      img.src = src;
      wrap.classList.add("visible");
    } else {
      img.src = "";
      wrap.classList.remove("visible");
    }
  },

  clearCustomPhoto() {
    this.customPhotoDataUrl = null;
    const fileInp = document.getElementById("custom-gift-photo-file");
    if (fileInp) fileInp.value = "";
    const urlInp = document.getElementById("custom-gift-image");
    if (urlInp) urlInp.value = "";
    this.updateCustomPhotoPreview("");
  },

  handleCustomPhotoUrlInput(val) {
    this.customPhotoDataUrl = null;
    const fileInp = document.getElementById("custom-gift-photo-file");
    if (fileInp) fileInp.value = "";
    const trimmed = String(val || "").trim();
    this.updateCustomPhotoPreview(trimmed.startsWith("http") || trimmed.startsWith("data:image/") ? trimmed : "");
  },

  handleCustomPhotoFile(input) {
    const file = input && input.files && input.files[0];
    if (!file) return;
    if (!file.type || !file.type.startsWith("image/")) {
      showToast("Please select a valid image file (JPG, PNG, WEBP).", "error");
      input.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      const img = new Image();
      img.onload = () => {
        const maxDim = 480;
        let w = img.width;
        let h = img.height;
        if (w > maxDim || h > maxDim) {
          if (w >= h) {
            h = Math.round((h * maxDim) / w);
            w = maxDim;
          } else {
            w = Math.round((w * maxDim) / h);
            h = maxDim;
          }
        }
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, w, h);
        const compressed = canvas.toDataURL("image/jpeg", 0.78);
        this.customPhotoDataUrl = compressed;
        document.getElementById("custom-gift-image").value = "";
        this.updateCustomPhotoPreview(compressed);
        showToast("Product photo uploaded & ready! 📷", "success");
      };
      img.onerror = () => {
        showToast("Could not read that image file.", "error");
      };
      img.src = ev.target.result;
    };
    reader.readAsDataURL(file);
  },

  async autofillFromAmazonUrl() {
    const url = document.getElementById("custom-amazon-url").value.trim();
    if (!url) {
      showToast("Paste a product link first.", "error");
      return;
    }
    const res = await fetch("/api/gifts/parse-amazon-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    if (!res.ok) {
      showToast("Could not auto-fill from this link — you can enter title & photo manually.", "default");
      return;
    }
    const data = await res.json();
    if (data.title) document.getElementById("custom-gift-title").value = data.title;
    if (data.price_inr) document.getElementById("custom-gift-price").value = data.price_inr;
    if (data.image_url) {
      this.customPhotoDataUrl = null;
      document.getElementById("custom-gift-image").value = data.image_url;
      this.updateCustomPhotoPreview(data.image_url);
    }
    if (data.amazon_url) document.getElementById("custom-amazon-url").value = data.amazon_url;
    showToast("Auto-filled gift details from link!", "success");
  },

  async saveCustomGift() {
    const title = document.getElementById("custom-gift-title").value.trim();
    const amazonUrl = document.getElementById("custom-amazon-url").value.trim();
    const priceRaw = document.getElementById("custom-gift-price").value;
    const priority = document.getElementById("custom-gift-priority").value;
    const imageUrl = this.customPhotoDataUrl || document.getElementById("custom-gift-image").value.trim();
    const note = document.getElementById("custom-gift-note").value.trim();

    if (!title && !amazonUrl) {
      showToast("Please enter a gift title or paste a product link.", "error");
      return;
    }

    const res = await fetch(`/api/member/${encodeURIComponent(this.token)}/wishlist`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: title || null,
        amazon_url: amazonUrl || null,
        price_inr: priceRaw ? parseFloat(priceRaw) : null,
        priority,
        image_url: imageUrl || null,
        note: note || null,
      }),
    });
    if (!res.ok) {
      const err = await res.json();
      showToast(err.detail || "Could not save gift.", "error");
      return;
    }
    this.closeCustomGiftModal();
    showToast("Saved to your Private Santa-Only Wish List! 🔒", "success");
    await this.refresh();
  },
};
