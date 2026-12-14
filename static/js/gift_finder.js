function escGf(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

window.GiftFinderApp = {
  selectedCategory: "all",
  offset: 0,
  limit: 36,
  memberToken: "",
  memberName: "",
  addedCatalogIds: new Set(),
  timer: null,

  async init() {
    const root = document.getElementById("gift-finder-app");
    if (!root) return;

    this.memberToken = root.dataset.memberToken || localStorage.getItem("active_member_token") || "";
    this.memberName = root.dataset.memberName || localStorage.getItem("active_member_name") || "";

    if (this.memberToken) {
      const res = await fetch(`/api/member/${encodeURIComponent(this.memberToken)}`);
      if (res.ok) {
        const data = await res.json();
        this.memberName = data.me.name;
        (data.my_wishlist || []).forEach((it) => {
          if (it.catalog_gift_id) this.addedCatalogIds.add(it.catalog_gift_id);
        });
        const banner = document.getElementById("gf-active-member-banner");
        banner.style.display = "flex";
        document.getElementById("gf-active-member-name").textContent = `${this.memberName}'s`;
        document.getElementById("gf-back-to-portal").href = `/member/${encodeURIComponent(this.memberToken)}`;
      } else {
        this.memberToken = "";
      }
    }

    await this.search(true);
  },

  debouncedSearch() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.search(true), 220);
  },

  selectCategory(cat) {
    this.selectedCategory = cat;
    this.search(true);
  },

  clearFilters() {
    document.getElementById("gf-search").value = "";
    document.getElementById("gf-gender").value = "all";
    document.getElementById("gf-age").value = "all";
    document.getElementById("gf-price").value = "";
    document.getElementById("gf-sort").value = "popular";
    this.selectedCategory = "all";
    this.search(true);
  },

  async search(reset = true) {
    if (reset) this.offset = 0;

    const q = document.getElementById("gf-search").value.trim();
    const gender = document.getElementById("gf-gender").value;
    const age = document.getElementById("gf-age").value;
    const priceRange = document.getElementById("gf-price").value;
    const sort = document.getElementById("gf-sort").value;

    const params = new URLSearchParams({
      offset: this.offset,
      limit: this.limit,
      sort,
    });
    if (q) params.set("q", q);
    if (this.selectedCategory && this.selectedCategory !== "all") {
      params.set("category", this.selectedCategory);
    }
    if (gender && gender !== "all") params.set("gender", gender);
    if (age && age !== "all") params.set("age", age);
    if (priceRange) {
      const [minP, maxP] = priceRange.split("-");
      if (minP) params.set("min_price", minP);
      if (maxP) params.set("max_price", maxP);
    }

    const res = await fetch(`/api/gifts?${params.toString()}`);
    const data = await res.json();

    this.renderCategoryChips(data.categories || []);

    const shownSoFar = this.offset + data.items.length;
    document.getElementById("gf-results-count").textContent =
      `Showing ${shownSoFar} of ${data.total} curated Amazon.in gifts`;

    const grid = document.getElementById("gf-products-grid");
    if (reset) grid.innerHTML = "";

    if (reset && data.items.length === 0) {
      grid.innerHTML = `
        <div class="card" style="grid-column: 1 / -1; text-align: center; padding: 36px;">
          <div style="font-size: 2.4rem; margin-bottom: 8px;">🔍</div>
          <div class="card-title">No matching gifts found</div>
          <div class="card-subtitle">Try clearing some filters or searching a broader keyword.</div>
          <button type="button" class="btn btn-primary btn-sm" onclick="GiftFinderApp.clearFilters()">Reset Filters</button>
        </div>
      `;
    }

    data.items.forEach((g) => {
      const isAdded = this.addedCatalogIds.has(g.id);
      const card = document.createElement("div");
      card.className = "gift-card";
      card.innerHTML = `
        <div class="gift-img-wrap">
          ${g.trending ? '<span class="badge-trending">🔥 Trending</span>' : ""}
          <span class="badge-likes">❤️ ${g.likes.toLocaleString("en-IN")}</span>
          <img src="${escGf(g.image_url)}" alt="${escGf(g.title)}" loading="lazy" onerror="this.src=window.FALLBACK_GIFT_SVG" />
        </div>
        <div class="gift-body">
          <div class="gift-price-row">
            <span class="gift-price">${escGf(g.price_formatted)}</span>
            <span style="font-size: 0.74rem; font-weight: 700; color: var(--text-muted);">Amazon.in</span>
          </div>
          <div class="gift-cat">${escGf(g.category)} &bull; ${escGf(g.subcategory)}</div>
          <p class="gift-title" title="${escGf(g.title)}">${escGf(g.title)}</p>
          <div class="gift-actions">
            ${
              this.memberToken
                ? `<button
                     type="button"
                     id="gf-add-${g.id}"
                     class="btn ${isAdded ? "btn-emerald" : "btn-primary"} btn-sm"
                     style="flex: 1;"
                     onclick="GiftFinderApp.addToWishlist(${g.id})"
                     ${isAdded ? "disabled" : ""}
                   >
                     ${isAdded ? "✓ In Wish List" : "+ Add to Wish List"}
                   </button>
                   <a href="${escGf(g.amazon_url)}" target="_blank" rel="noopener" class="btn btn-secondary btn-sm" title="Open on Amazon.in">&nearr;</a>`
                : `<a href="${escGf(g.amazon_url)}" target="_blank" rel="noopener" class="btn btn-primary btn-sm" style="flex: 1;">
                     🛒 View on Amazon.in &nearr;
                   </a>`
            }
          </div>
        </div>
      `;
      grid.appendChild(card);
    });

    const hasMore = shownSoFar < data.total;
    document.getElementById("gf-load-more").style.display = hasMore ? "inline-flex" : "none";
    document.getElementById("gf-end-wrap").style.display = !hasMore && data.total > 0 ? "block" : "none";
  },

  renderCategoryChips(categories) {
    const wrap = document.getElementById("gf-category-chips");
    const totalAll = categories.reduce((acc, c) => acc + c.count, 0);
    let html = `
      <button
        type="button"
        class="cat-chip ${this.selectedCategory === "all" ? "active" : ""}"
        onclick="GiftFinderApp.selectCategory('all')"
      >
        All Gifts (${totalAll})
      </button>
    `;
    categories.forEach((c) => {
      const active = this.selectedCategory === c.name;
      html += `
        <button
          type="button"
          class="cat-chip ${active ? "active" : ""}"
          onclick="GiftFinderApp.selectCategory('${escGf(c.name).replace(/'/g, "\\'")}')"
        >
          ${escGf(c.name)} (${c.count})
        </button>
      `;
    });
    wrap.innerHTML = html;
  },

  async loadMore() {
    this.offset += this.limit;
    await this.search(false);
  },

  async addToWishlist(giftId) {
    if (!this.memberToken) {
      showToast("Open your private Secret Santa member link first to add items to your wish list!", "error");
      return;
    }
    const btn = document.getElementById(`gf-add-${giftId}`);
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Adding...";
    }
    const res = await fetch(`/api/member/${encodeURIComponent(this.memberToken)}/wishlist`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ catalog_gift_id: giftId, priority: "would_love" }),
    });
    if (res.ok) {
      this.addedCatalogIds.add(giftId);
      if (btn) {
        btn.className = "btn btn-emerald btn-sm";
        btn.textContent = "✓ In Wish List";
      }
      showToast(`Added to ${this.memberName}'s Private Wish List (visible only to your Secret Santa)!`, "success");
    } else {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "+ Add to Wish List";
      }
      showToast("Failed to add item.", "error");
    }
  },
};

document.addEventListener("DOMContentLoaded", () => GiftFinderApp.init());
