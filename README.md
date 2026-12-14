# Salem Fellowship Youth Secret Santa

A full-stack, mobile-responsive **FastAPI + SQLite + Vanilla JS** web application built for **Salem Fellowship Youth**, featuring the official **Salem Fellowship** YouTube emblem logo, **strict 1-to-1 Santa-only Wish List Privacy**, and **360+ curated Amazon.in Gift Finder products**.

---

## 🔒 Key Innovation: Strict 1-to-1 Santa-Only Wish List Privacy

In **Salem Fellowship Youth Secret Santa**, wish lists are **strictly private between a Recipient and their assigned Secret Santa**:
- Suppose **Person A** draws **Person B** (`A → B`).
- **Person B** builds their wish list (choosing from the **360+ built-in Amazon.in products** or pasting any custom `amazon.in` link).
- **Person B's wish list is visible ONLY to:**
  1. **Person B** (the owner, to add/edit/remove items), and
  2. **Person A** (because B got picked by A!).
- **All other players (Person C, Person D, etc.) — and even the Group Organiser (if the organiser did not draw B) — are blocked (`HTTP 403 Forbidden`)** and cannot see B's wish list items anywhere in the UI or API.
- **Person A** can also privately mark an item on B's wish list as *"Buying / Reserved"* without B ever seeing that mark!

---

## ✨ Features

1. **8-Step DrawNames-Style Generator Wizard (`/`)**
   - Organiser setup & participation toggle
   - Dynamic participant roster + **1-click Demo Pre-fill (`Person A, B, C, D`)**
   - **Draw Exclusions** with real-time bipartite matching / derangement validation so impossible exclusions are caught immediately
   - **Reuse Previous Group** by 8-character Group Code (automatically imports members and excludes last draw's pairings)
   - 11 Celebration themes (`Secret Santa`, `Christmas`, `Diwali`, `New Year's Eve`, etc.), date presets, INR budget presets (`₹200` – `₹2,000` or custom), and custom group welcome message
2. **360+ Real Amazon.in Products Gift Finder (`/gift-finder` & Embedded Picker)**
   - Includes all **360 featured Amazon India products** from DrawNames India across 14 categories (`Home & Kitchen`, `Beauty`, `Electronics`, `Shoes & Handbags`, `Toys & Games`, `Personal Care`, `Jewelry`, `Clothing & Accessories`, `Stationery & Office Supplies`, `Sports & Outdoors`, `Books`, `Gift Cards & Vouchers`, `Food & Drinks`, `Tools & Home Improvement`)
   - Search by keyword, filter by Category, Gender, Age, and INR Price Range, sort by Popularity / Trending / Price
   - Paste **any** custom `amazon.in` URL to auto-extract ASIN & product info
3. **Organiser Celebration Hub (`/organiser/<organiser_token>`)**
   - Copy individual magic invite links or share via **WhatsApp** and **Email**
   - See who has opened & revealed their match **without** exposing who picked whom or anyone's private wish list
   - Add/remove participants, edit exclusions, update celebration details, and redraw names
4. **Private Member Portal (`/member/<access_token>`)**
   - Interactive animated gift-box draw reveal
   - **My Giftee's Private Wish List** (unlocked solely for the Santa who picked them) with direct **Buy on Amazon.in** buttons & private reservation toggle
   - **My Private Wish List** (hidden from the rest of the group)
   - **1-to-1 Anonymous Secret Santa Q&A** (ask your giftee hint questions without revealing your identity)
   - **Live Privacy Matrix** with one-click `HTTP 403` privacy lock verification

---

## 🚀 Running on Desktop & Mobile Phone (Same Wi-Fi)

```powershell
# Binds to 0.0.0.0:8000 and prints both your Desktop URL and Mobile Wi-Fi URL!
python run_server.py
```

- **On Desktop:** Open `http://127.0.0.1:8000`
- **On Your Mobile Phone:** Connect to the same Wi-Fi network and open the `http://<your-LAN-IP>:8000` URL printed in the terminal (make sure Windows Firewall allows Python on Private networks if prompted).

## 🧪 Running Automated Tests

```powershell
pytest -v
```
