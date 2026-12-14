"""Builds app/data/amazon_gifts.json with all 360 real DrawNames India Amazon.in products."""
import json
import os
import re
import sys
import urllib.parse

SCRATCH_DIR = r"C:\Users\AKSHARA\.gemini\antigravity\brain\0b00e5c1-d45d-4074-8699-9751e1369ff7\scratch"
sys.path.insert(0, SCRATCH_DIR)

from raw_part1 import PART1
from raw_part2 import PART2

VERIFIED_ASINS = {
    0: "B0HSBGDK4F",
    1: "B0G1MW1GX3",
    2: "B0C2J1FKLY",
    67: "B000GAYQJ0",  # Casio Vintage A-158WA-1Q
}


def map_official_category(subcat: str, title: str) -> str:
    text = f"{subcat} {title}".lower()
    if any(k in text for k in ["gift certificate", "gift card", "shopping voucher"]):
        return "Gift Cards & Vouchers"
    if any(k in text for k in [
        "power bank", "headphone", "earbud", "airdopes", "speaker", "soundbar",
        "camera", "digicam", "smart tv", "television", "keyboard", "mouse",
        "laptop stand", "computer stand", "laptop sleeve", "phone holder",
        "mobile holder", "wireless charger", "induction charger", "thermal printer",
        "photo printer", "cable organiser", "suction phone", "karaoke"
    ]):
        return "Electronics"
    if any(k in text for k in [
        "lip ", "lipstick", "eyeshadow", "mascara", "blush", "make-up", "makeup",
        "cosmetic", "press on nails", "artificial nails", "fake nail", "facial",
        "face mask", "toner", "eau de parfum", "perfume", "fragrance mist",
        "body spray", "hair clip", "claw clip"
    ]):
        return "Beauty"
    if any(k in text for k in [
        "massager", "massage gun", "trimmer", "hair dryer", "blow dryer",
        "hot air brush", "airstyler", "straightener", "toothbrush", "bath set",
        "strawberry skin", "curls", "bonnet", "scalp", "posture corrector",
        "weighing machine", "bathroom scale"
    ]):
        return "Personal Care"
    if any(k in text for k in [
        "handbag", "shoulder bag", "sling", "tote", "hobo", "backpack", "daypack",
        "messenger bag", "purse", "wallet", "duffle", "duffel", "toiletry", "packing cubes"
    ]):
        return "Shoes & Handbags"
    if any(k in text for k in [
        "bracelet", "bangle", "necklace", "earring", "jhumka", "ring ", "finger ring",
        "jewellery", "jewelry", "waist chain", "watch box", "wrist watch", "casio", "analog wrist watch"
    ]):
        return "Jewelry"
    if any(k in text for k in [
        "hoodie", "sweatshirt", "t-shirt", "jogger", "jacket", "socks",
        "baseball cap", "sunglasses", "top for", "tops for", "blouse", "pajama",
        "pants chain", "jeans button"
    ]):
        return "Clothing & Accessories"
    if any(k in text for k in [
        "rc ", "remote control", "soft toy", "plush", "stuffed", "hot wheels",
        "die-cast", "diecast", "uno ", "board game", "cattan", "chess", "fidget",
        "squishy", "squishies", "toy gun", "bullet gun", "action figure", "drone",
        "helicopter", "airplane"
    ]):
        return "Toys & Games"
    if any(k in text for k in [
        "murdle", "murdoku", "sherlock holmes", "kafka", "colouring book", "books set", "puzzle book"
    ]):
        return "Books"
    if any(k in text for k in [
        "marker", "sketch pen", "fineliner", "journal", "diary", "sticker",
        "pencil holder", "pen and makeup brush holder", "desk organiser", "bedazzling", "poster"
    ]):
        return "Stationery & Office Supplies"
    if any(k in text for k in [
        "chocolate", "kinder joy", "davidoff", "instant coffee", "ramen", "noodles"
    ]):
        return "Food & Drinks"
    if any(k in text for k in [
        "dumbbell", "home gym", "pull up bar", "pullup bar", "gym gloves", "rucksack", "trekking"
    ]):
        return "Sports & Outdoors"
    if any(k in text for k in ["tool kit", "tyre inflator", "screwdriver"]):
        return "Tools & Home Improvement"
    return "Home & Kitchen"


def infer_genders(category: str, title: str) -> list:
    t = title.lower()
    has_women = any(w in t for w in ["women", "woman", "girl", "ladies", "lip ", "lipstick", "mascara", "jhumka", "saree", "bikini", "victoria's secret", "nykaa"])
    has_men = any(w in t for w in [" for men", "for man", "mens ", "men's", "beard", "ceo men", "old money perfume for man", "hydra energy perfume for men"])
    if "unisex" in t or ("men" in t and "women" in t) or ("boys" in t and "girls" in t):
        return ["women", "men"]
    if has_women and not has_men:
        return ["women"]
    if has_men and not has_women:
        return ["men"]
    if category in ("Beauty",):
        return ["women"]
    return ["women", "men"]


def infer_ages(category: str, title: str) -> list:
    t = title.lower()
    if any(k in t for k in ["kids", "2-5 years", "boys & girls", "toy gun", "soft bullet"]):
        return ["under_12", "12_18", "18_25"]
    if category == "Toys & Games":
        return ["under_12", "12_18", "18_25", "25_35"]
    return ["12_18", "18_25", "25_35", "35_50", "50_plus"]


def build_amazon_url(index: int, title: str) -> str:
    if index in VERIFIED_ASINS:
        return f"https://www.amazon.in/dp/{VERIFIED_ASINS[index]}"
    # Extract clean primary product name before '|' orexcessive punctuation for exact Amazon.in lookup
    primary = title.split("|")[0].strip()
    primary = re.sub(r"\s+", " ", primary)[:110].strip()
    return f"https://www.amazon.in/s?k={urllib.parse.quote_plus(primary)}"


def format_inr(amount: float) -> str:
    if float(amount).is_integer():
        return f"₹{int(amount):,}"
    return f"₹{amount:,.2f}"


def main():
    all_raw = PART1 + PART2
    assert len(all_raw) == 360, f"Expected 360 items, got {len(all_raw)}"

    gifts = []
    for idx, img_file, price_inr, likes, trending, subcat, variant, title in all_raw:
        category = map_official_category(subcat, title)
        gifts.append({
            "id": idx + 1,
            "title": title,
            "price_inr": float(price_inr),
            "price_formatted": format_inr(float(price_inr)),
            "category": category,
            "subcategory": subcat,
            "variant": variant,
            "likes": int(likes) if likes is not None else 4000,
            "trending": bool(trending),
            "genders": infer_genders(category, title),
            "ages": infer_ages(category, title),
            "image_url": f"https://m.media-amazon.com/images/I/{img_file}",
            "amazon_url": build_amazon_url(idx, title),
        })

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app", "data")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "amazon_gifts.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(gifts, f, ensure_ascii=False, indent=2)

    cats = {}
    for g in gifts:
        cats[g["category"]] = cats.get(g["category"], 0) + 1
    print(f"Successfully built {len(gifts)} Amazon.in products across {len(cats)} categories:")
    for c, cnt in sorted(cats.items(), key=lambda x: -x[1]):
        print(f"  - {c}: {cnt}")


if __name__ == "__main__":
    main()
