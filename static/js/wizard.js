const THEMES = [
  "Secret Santa",
  "Christmas",
  "New Year's Eve",
  "Diwali",
  "World Children's Day",
  "Eid",
  "Valentine's Day",
  "Raksha Bandhan",
  "Mother's Day",
  "Father's Day",
  "Other",
];

const SUGGESTED_DATES = [
  { label: "Saturday, 19 December 2026", value: "Saturday, 19 December 2026" },
  { label: "Thursday, 24 December 2026", value: "Thursday, 24 December 2026" },
  { label: "Friday, 25 December 2026", value: "Friday, 25 December 2026" },
  { label: "Other date...", value: "custom" },
];

const BUDGET_PRESETS = [
  { label: "₹2,000", value: 2000 },
  { label: "₹1,500", value: 1500 },
  { label: "₹1,000", value: 1000 },
  { label: "₹500", value: 500 },
  { label: "₹200", value: 200 },
  { label: "Other...", value: "custom" },
];

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

window.Wizard = {
  currentStep: 1,
  totalSteps: 8,
  otherParticipants: ["", ""], // Starts with Add name 2, Add name 3
  useExclusions: false,
  exclusionsMap: {}, // giverIndex -> Set(excludedIndex)
  editingGiverIndex: null,
  selectedTheme: "Secret Santa",
  selectedDateOption: "Friday, 25 December 2026",
  selectedBudgetOption: 1000,
  reuseCode: null,

  init() {
    this.renderParticipantInputs();
    this.renderThemePills();
    this.renderDatePills();
    this.renderBudgetPills();
  },

  getAllMembers() {
    const orgName = document.getElementById("organiser-name").value.trim();
    const orgParticipates = document.getElementById("organiser-participates").checked;
    const list = [{ index: 0, name: orgName || "Organiser", participates: orgParticipates, isOrganiser: true }];
    let idx = 1;
    for (const raw of this.otherParticipants) {
      const nm = raw.trim();
      if (nm) {
        list.push({ index: idx, name: nm, participates: true, isOrganiser: false });
        idx++;
      }
    }
    return list;
  },

  goToStep(step) {
    this.currentStep = step;
    document.querySelectorAll(".wizard-step").forEach((el) => {
      el.style.display = Number(el.dataset.step) === step ? "block" : "none";
    });
    const pct = (step / this.totalSteps) * 100;
    document.getElementById("wizard-progress").style.width = `${pct}%`;

    if (step === 2) {
      const orgName = document.getElementById("organiser-name").value.trim();
      const orgPart = document.getElementById("organiser-participates").checked;
      document.getElementById("step2-org-preview").value = orgPart
        ? `${orgName} (Organiser — Participating)`
        : `${orgName} (Organiser — Not in draw)`;
      this.renderParticipantInputs();
    } else if (step === 3) {
      this.renderExclusionRows();
    } else if (step === 8) {
      this.renderReviewSummary();
    }
  },

  prevStep() {
    if (this.currentStep > 1) {
      this.goToStep(this.currentStep - 1);
    }
  },

  async nextStep() {
    if (this.currentStep === 1) {
      const orgName = document.getElementById("organiser-name").value.trim();
      if (!orgName) {
        showToast("Please enter your name to start.", "error");
        document.getElementById("organiser-name").focus();
        return;
      }
    }

    if (this.currentStep === 2) {
      this.syncParticipantInputsFromDOM();
      const members = this.getAllMembers();
      const activeCount = members.filter((m) => m.participates).length;
      if (activeCount < 2) {
        showToast("Please add at least 2 participating members (3+ recommended for secrecy).", "error");
        return;
      }
      const lowerSet = new Set();
      for (const m of members) {
        const low = m.name.toLowerCase();
        if (lowerSet.has(low)) {
          showToast(`Duplicate name "${m.name}". Please add an initial to distinguish everyone.`, "error");
          return;
        }
        lowerSet.add(low);
      }
    }

    if (this.currentStep === 3 && this.useExclusions) {
      const ok = await this.validateExclusionsWithServer();
      if (!ok) return;
    }

    if (this.currentStep === 5 && this.selectedDateOption === "custom") {
      const customVal = document.getElementById("custom-date-input").value.trim();
      if (!customVal) {
        showToast("Please pick a celebration date.", "error");
        return;
      }
    }

    if (this.currentStep === 6 && this.selectedBudgetOption === "custom") {
      const val = parseFloat(document.getElementById("custom-budget-input").value);
      if (isNaN(val) || val < 0) {
        showToast("Please enter a valid gift budget in ₹.", "error");
        return;
      }
    }

    if (this.currentStep < this.totalSteps) {
      this.goToStep(this.currentStep + 1);
    }
  },

  syncParticipantInputsFromDOM() {
    const inputs = document.querySelectorAll(".js-other-participant");
    this.otherParticipants = Array.from(inputs).map((inp) => inp.value);
  },

  renderParticipantInputs() {
    const container = document.getElementById("participants-container");
    container.innerHTML = "";
    this.otherParticipants.forEach((val, idx) => {
      const row = document.createElement("div");
      row.className = "participant-row";
      row.innerHTML = `
        <input
          type="text"
          class="input-field js-other-participant"
          placeholder="Add member ${idx + 2} name"
          value="${esc(val)}"
          maxlength="60"
        />
        ${
          this.otherParticipants.length > 2
            ? `<button type="button" class="icon-btn" title="Remove" onclick="Wizard.removeParticipantInput(${idx})">✕</button>`
            : ""
        }
      `;
      container.appendChild(row);
    });
  },

  addParticipantInput() {
    this.syncParticipantInputsFromDOM();
    this.otherParticipants.push("");
    this.renderParticipantInputs();
    const inputs = document.querySelectorAll(".js-other-participant");
    if (inputs.length) inputs[inputs.length - 1].focus();
  },

  removeParticipantInput(idx) {
    this.syncParticipantInputsFromDOM();
    this.otherParticipants.splice(idx, 1);
    this.exclusionsMap = {};
    this.renderParticipantInputs();
  },

  toggleExclusionMode(enabled) {
    this.useExclusions = enabled;
    document.getElementById("excl-off-btn").classList.toggle("active", !enabled);
    document.getElementById("excl-on-btn").classList.toggle("active", enabled);
    document.getElementById("exclusions-list-wrap").style.display = enabled ? "block" : "none";
    if (enabled) this.renderExclusionRows();
  },

  renderExclusionRows() {
    const members = this.getAllMembers().filter((m) => m.participates);
    const wrap = document.getElementById("exclusions-member-rows");
    wrap.innerHTML = "";
    const byIndex = Object.fromEntries(members.map((m) => [m.index, m]));

    members.forEach((m) => {
      const exclSet = this.exclusionsMap[m.index] || new Set();
      const excludedNames = Array.from(exclSet)
        .filter((id) => byIndex[id])
        .map((id) => byIndex[id].name);

      const div = document.createElement("div");
      div.className = "exclusion-member-row";
      div.innerHTML = `
        <div>
          <div style="font-weight: 700; font-size: 0.93rem;">${esc(m.name)} won't draw:</div>
          <div class="exclusion-tags">
            ${excludedNames.length ? esc(excludedNames.join(", ")) : '<span style="color: var(--text-muted); font-weight: 500;">No exclusions</span>'}
          </div>
        </div>
        <button type="button" class="btn btn-outline btn-sm" onclick="Wizard.openExclusionModal(${m.index})">
          Choose
        </button>
      `;
      wrap.appendChild(div);
    });
  },

  openExclusionModal(giverIndex) {
    this.editingGiverIndex = giverIndex;
    const members = this.getAllMembers().filter((m) => m.participates);
    const giver = members.find((m) => m.index === giverIndex);
    const currentSet = this.exclusionsMap[giverIndex] || new Set();

    document.getElementById("excl-modal-title").textContent = `${giver.name} won't draw:`;
    const boxWrap = document.getElementById("excl-modal-checkboxes");
    boxWrap.innerHTML = members
      .filter((m) => m.index !== giverIndex)
      .map(
        (m) => `
        <label class="checkbox-row" style="padding: 8px 10px; background: var(--surface-muted); border-radius: 10px;">
          <input type="checkbox" class="js-excl-cb" value="${m.index}" ${currentSet.has(m.index) ? "checked" : ""} />
          <span>${esc(m.name)}</span>
        </label>
      `
      )
      .join("");

    document.getElementById("exclusion-modal").classList.add("open");
  },

  closeExclusionModal() {
    document.getElementById("exclusion-modal").classList.remove("open");
  },

  async saveExclusionModal() {
    const selected = new Set();
    document.querySelectorAll(".js-excl-cb:checked").forEach((cb) => {
      selected.add(Number(cb.value));
    });
    this.exclusionsMap[this.editingGiverIndex] = selected;
    this.closeExclusionModal();
    this.renderExclusionRows();
    await this.validateExclusionsWithServer();
  },

  getExclusionPairsArray() {
    if (!this.useExclusions) return [];
    const pairs = [];
    for (const [gStr, setObj] of Object.entries(this.exclusionsMap)) {
      const g = Number(gStr);
      for (const r of setObj) {
        pairs.push({ giver_index: g, excluded_index: Number(r) });
      }
    }
    return pairs;
  },

  async validateExclusionsWithServer() {
    const members = this.getAllMembers();
    const errEl = document.getElementById("exclusions-error");
    const res = await fetch("/api/exclusions/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        participant_names: members.map((m) => m.name),
        organiser_participates: document.getElementById("organiser-participates").checked,
        exclusions: this.getExclusionPairsArray(),
      }),
    });
    const data = await res.json();
    if (!data.valid) {
      errEl.style.display = "block";
      errEl.textContent = "⚠️ " + (data.error || "Invalid exclusion combination.");
      showToast(data.error || "Exclusions make a draw impossible.", "error");
      return false;
    }
    errEl.style.display = "none";
    return true;
  },

  renderThemePills() {
    const wrap = document.getElementById("theme-pills");
    wrap.innerHTML = THEMES.map(
      (t) => `
      <button
        type="button"
        class="choice-pill ${this.selectedTheme === t ? "active" : ""}"
        onclick="Wizard.selectTheme('${esc(t).replace(/'/g, "\\'")}')"
      >
        <span>${esc(t)}</span>
        <span>${this.selectedTheme === t ? "✓" : ""}</span>
      </button>
    `
    ).join("");
  },

  selectTheme(theme) {
    this.selectedTheme = theme;
    const titleInput = document.getElementById("group-title-input");
    titleInput.value =
      theme === "Secret Santa"
        ? "Salem Fellowship Youth Secret Santa"
        : theme === "Other"
        ? "Salem Fellowship Youth Gift Exchange"
        : `Salem Fellowship Youth — ${theme} 2026`;
    const msgEl = document.getElementById("invitation-message");
    msgEl.value = `✨ Welcome to ${titleInput.value}! Add your favorite gifts to your private wish list and draw a name. Remember: your wish list is visible ONLY to the Secret Santa who picks your name!`;
    this.renderThemePills();
  },

  renderDatePills() {
    const wrap = document.getElementById("date-pills");
    wrap.innerHTML = SUGGESTED_DATES.map(
      (d) => `
      <button
        type="button"
        class="choice-pill ${this.selectedDateOption === d.value ? "active" : ""}"
        onclick="Wizard.selectDate('${d.value}')"
      >
        <span>${esc(d.label)}</span>
        <span>${this.selectedDateOption === d.value ? "✓" : "📅"}</span>
      </button>
    `
    ).join("");
    document.getElementById("custom-date-wrap").style.display =
      this.selectedDateOption === "custom" ? "block" : "none";
  },

  selectDate(val) {
    this.selectedDateOption = val;
    this.renderDatePills();
  },

  renderBudgetPills() {
    const wrap = document.getElementById("budget-pills");
    wrap.innerHTML = BUDGET_PRESETS.map(
      (b) => `
      <button
        type="button"
        class="choice-pill ${this.selectedBudgetOption === b.value ? "active" : ""}"
        onclick="Wizard.selectBudget('${b.value}')"
      >
        <span>${esc(b.label)}</span>
        <span>${this.selectedBudgetOption === b.value ? "✓" : ""}</span>
      </button>
    `
    ).join("");
    document.getElementById("custom-budget-wrap").style.display =
      this.selectedBudgetOption === "custom" ? "block" : "none";
  },

  selectBudget(val) {
    this.selectedBudgetOption = val === "custom" ? "custom" : Number(val);
    this.renderBudgetPills();
  },

  getFinalDateString() {
    if (this.selectedDateOption === "custom") {
      return document.getElementById("custom-date-input").value.trim();
    }
    return this.selectedDateOption;
  },

  getFinalBudgetInr() {
    if (this.selectedBudgetOption === "custom") {
      return parseFloat(document.getElementById("custom-budget-input").value) || 1000;
    }
    return Number(this.selectedBudgetOption);
  },

  renderReviewSummary() {
    const members = this.getAllMembers();
    const activeMembers = members.filter((m) => m.participates);
    const title = document.getElementById("group-title-input").value.trim() || "Salem Fellowship Youth Secret Santa";
    const budget = this.getFinalBudgetInr();
    const exclCount = this.getExclusionPairsArray().length;

    document.getElementById("review-summary").innerHTML = `
      <div><strong>🎉 Celebration:</strong> ${esc(title)}</div>
      <div><strong>📅 Exchange Date:</strong> ${esc(this.getFinalDateString())}</div>
      <div><strong>💰 Gift Budget:</strong> ₹${budget.toLocaleString("en-IN")}</div>
      <div><strong>👥 Players Drawing Names (${activeMembers.length}):</strong> ${esc(activeMembers.map((m) => m.name).join(", "))}</div>
      <div><strong>🚫 Draw Exclusions:</strong> ${exclCount ? `${exclCount} exclusion rule(s) active` : "None"}</div>
      <div style="color: var(--emerald); font-weight: 700; margin-top: 4px;">
        🔒 Privacy Mode: Every player's wish list is visible ONLY to the 1 Secret Santa who picks them!
      </div>
    `;
  },

  quickDemoFill() {
    document.getElementById("organiser-name").value = "Person A";
    document.getElementById("organiser-participates").checked = true;
    this.otherParticipants = ["Person B", "Person C", "Person D"];
    this.renderParticipantInputs();
    showToast("Pre-filled 4 players (Person A, B, C, D)! Click Continue or jump through steps.", "success");
    this.goToStep(2);
  },

  openReuseModal(e) {
    if (e) e.preventDefault();
    document.getElementById("reuse-modal").classList.add("open");
  },

  closeReuseModal() {
    document.getElementById("reuse-modal").classList.remove("open");
  },

  async loadPreviousGroup() {
    const code = document.getElementById("reuse-code-input").value.trim().toUpperCase();
    if (!code) {
      showToast("Enter your 8-character Group Code.", "error");
      return;
    }
    const res = await fetch(`/api/groups/by-code/${encodeURIComponent(code)}`);
    if (!res.ok) {
      showToast("Group Code not found. Please check and try again.", "error");
      return;
    }
    const data = await res.json();
    document.getElementById("organiser-name").value = data.organiser_name;
    document.getElementById("organiser-participates").checked = data.organiser_participates;
    if (data.organiser_email) {
      document.getElementById("organiser-email").value = data.organiser_email;
    }
    this.otherParticipants = data.participants
      .filter((p) => !p.is_organiser)
      .map((p) => p.name);
    if (this.otherParticipants.length < 2) {
      while (this.otherParticipants.length < 2) this.otherParticipants.push("");
    }

    this.exclusionsMap = {};
    if (data.previous_draw_exclusions && data.previous_draw_exclusions.length > 0) {
      this.useExclusions = true;
      for (const pair of data.previous_draw_exclusions) {
        if (!this.exclusionsMap[pair.giver_index]) {
          this.exclusionsMap[pair.giver_index] = new Set();
        }
        this.exclusionsMap[pair.giver_index].add(pair.excluded_index);
      }
      this.toggleExclusionMode(true);
    }

    this.reuseCode = code;
    this.closeReuseModal();
    showToast(`Imported ${data.participants.length} members & auto-excluded last draw's matches!`, "success");
    this.goToStep(2);
  },

  async submitGroup() {
    const btn = document.getElementById("submit-group-btn");
    btn.disabled = true;
    btn.textContent = "Drawing Secret Santa Names...";

    this.syncParticipantInputsFromDOM();
    const orgName = document.getElementById("organiser-name").value.trim();
    const orgEmail = document.getElementById("organiser-email").value.trim();
    const orgPart = document.getElementById("organiser-participates").checked;
    const others = this.otherParticipants
      .map((nm) => nm.trim())
      .filter(Boolean)
      .map((nm) => ({ name: nm }));

    try {
      const res = await fetch("/api/groups", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          organiser_name: orgName,
          organiser_email: orgEmail || null,
          organiser_participates: orgPart,
          participants: others,
          exclusions: this.getExclusionPairsArray(),
          celebration_type: this.selectedTheme,
          title: document.getElementById("group-title-input").value.trim() || "Salem Fellowship Youth Secret Santa",
          celebration_date: this.getFinalDateString(),
          budget_inr: this.getFinalBudgetInr(),
          invitation_message: document.getElementById("invitation-message").value.trim(),
          auto_draw: true,
          reuse_group_code: this.reuseCode,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.detail || "Could not create Secret Santa group.", "error");
        btn.disabled = false;
        btn.textContent = "🎁 Create Group & Draw Names";
        return;
      }
      window.location.href = data.organiser_url;
    } catch (err) {
      showToast("Network error while creating group.", "error");
      btn.disabled = false;
      btn.textContent = "🎁 Create Group & Draw Names";
    }
  },
};

document.addEventListener("DOMContentLoaded", () => Wizard.init());
