import json
import os
import re
import urllib.parse
from functools import lru_cache
from typing import Any, Dict, List, Optional

DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "amazon_gifts.json")

OFFICIAL_CATEGORIES = [
    "Christmas & Santa",
    "Home & Kitchen",
    "Electronics",
    "Beauty",
    "Shoes & Handbags",
    "Personal Care",
    "Toys & Games",
    "Clothing & Accessories",
    "Jewelry",
    "Stationery & Office Supplies",
    "Sports & Outdoors",
    "Books",
    "Food & Drinks",
    "Gift Cards & Vouchers",
    "Tools & Home Improvement",
]


@lru_cache(maxsize=1)
def load_catalog() -> List[Dict[str, Any]]:
    if not os.path.exists(DATA_PATH):
        return []
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def get_gift_by_id(gift_id: int) -> Optional[Dict[str, Any]]:
    for item in load_catalog():
        if item["id"] == gift_id:
            return item
    return None


def search_catalog(
    q: Optional[str] = None,
    category: Optional[str] = None,
    gender: Optional[str] = None,
    age: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    sort: str = "popular",
    offset: int = 0,
    limit: int = 48,
) -> Dict[str, Any]:
    items = load_catalog()
    results = []

    q_tokens = [tok for tok in (q or "").lower().strip().split() if tok]

    for item in items:
        if category and category != "all" and item["category"].lower() != category.lower():
            continue
        if gender and gender not in ("all", "no_preference", ""):
            if gender.lower() not in item.get("genders", []):
                continue
        if age and age not in ("all", ""):
            if age.lower() not in item.get("ages", []):
                continue
        if min_price is not None and item["price_inr"] < min_price:
            continue
        if max_price is not None and item["price_inr"] > max_price:
            continue
        if q_tokens:
            haystack = f"{item['title']} {item['category']} {item['subcategory']} {item.get('variant', '')}".lower()
            if not all(tok in haystack for tok in q_tokens):
                continue
        results.append(item)

    if sort == "price_asc":
        results.sort(key=lambda x: (x["price_inr"], -x["likes"]))
    elif sort == "price_desc":
        results.sort(key=lambda x: (-x["price_inr"], -x["likes"]))
    elif sort == "trending":
        results.sort(key=lambda x: (not x.get("trending", False), -x["likes"]))
    else:
        # Default: Trending first, then popularity likes descending (matches DrawNames India)
        results.sort(key=lambda x: (not x.get("trending", False), -x["likes"]))

    total = len(results)
    sliced = results[offset : offset + limit]

    # Category counts across all catalog items for filter pills
    category_counts: Dict[str, int] = {}
    for it in items:
        category_counts[it["category"]] = category_counts.get(it["category"], 0) + 1

    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": sliced,
        "categories": [
            {"name": c, "count": category_counts.get(c, 0)}
            for c in OFFICIAL_CATEGORIES
            if category_counts.get(c, 0) > 0
        ],
    }


ASIN_PATTERNS = [
    re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})", re.IGNORECASE),
]


def parse_amazon_url(raw_url: str) -> Dict[str, Any]:
    """
    Parses any pasted Amazon product link (amazon.in, amazon.com, amzn.in, etc.)
    and extracts a clean title slug, ASIN (if present), normalized URL, and catalog match if already in our 360 items.
    """
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    is_amazon = any(d in host for d in ("amazon.", "amzn."))

    asin = None
    for pat in ASIN_PATTERNS:
        m = pat.search(parsed.path)
        if m:
            asin = m.group(1).upper()
            break

    # Extract readable slug from URL path if available (e.g. /boAt-Airdopes-141-Bluetooth-Wireless/dp/B09...)
    inferred_title = None
    segments = [seg for seg in parsed.path.split("/") if seg]
    for seg in segments:
        if seg.lower() in ("dp", "gp", "product", "aw", "d", "s", "ref"):
            break
        if asin and seg.upper() == asin:
            break
        if len(seg) > 4 and "-" in seg:
            inferred_title = urllib.parse.unquote(seg).replace("-", " ").strip().title()
            break

    # Check query param ?k= if it's an Amazon search link
    qs = urllib.parse.parse_qs(parsed.query)
    if not inferred_title and "k" in qs and qs["k"]:
        inferred_title = qs["k"][0].strip()

    # Check if ASIN or title matches one of our 360 catalog items to autofill image & price!
    matched_item = None
    if asin:
        for item in load_catalog():
            if asin in item["amazon_url"].upper():
                matched_item = item
                break
    if not matched_item and inferred_title:
        low_title = inferred_title.lower()
        for item in load_catalog():
            if low_title in item["title"].lower():
                matched_item = item
                break

    clean_url = url
    if asin and "amazon.in" in host:
        clean_url = f"https://www.amazon.in/dp/{asin}"
    elif asin and "amazon.com" in host:
        clean_url = f"https://www.amazon.com/dp/{asin}"

    if matched_item:
        return {
            "is_amazon": True,
            "asin": asin,
            "title": matched_item["title"],
            "price_inr": matched_item["price_inr"],
            "category": matched_item["category"],
            "image_url": matched_item["image_url"],
            "amazon_url": clean_url if asin else matched_item["amazon_url"],
            "catalog_gift_id": matched_item["id"],
        }

    return {
        "is_amazon": is_amazon,
        "asin": asin,
        "title": inferred_title or (f"Amazon Gift ({asin})" if asin else "Custom Gift Link"),
        "price_inr": None,
        "category": "Amazon.in Custom Link" if is_amazon else "Custom Gift",
        "image_url": None,
        "amazon_url": clean_url,
        "catalog_gift_id": None,
    }
