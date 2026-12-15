import os
import tempfile

# Point SQLAlchemy to an isolated temporary SQLite database before importing app
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["SECRET_SANTA_DB_URL"] = f"sqlite:///{_tmp_db.name}"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.derangement import DrawImpossibleError, solve_secret_santa_draw
from app.main import app


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


client = TestClient(app)


def test_amazon_catalog_has_all_360_products_and_filters():
    res = client.get("/api/gifts?limit=360")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 360
    assert len(data["items"]) == 360

    # Every product has an Amazon.in link, INR price, title, category, and Amazon image URL
    for item in data["items"]:
        assert "amazon.in" in item["amazon_url"]
        assert item["image_url"].startswith("https://m.media-amazon.com/images/I/")
        assert item["price_inr"] > 0
        assert item["title"]

    # Search & price filter test
    filtered = client.get("/api/gifts?q=power+bank&max_price=1000").json()
    assert filtered["total"] >= 1
    for item in filtered["items"]:
        assert item["price_inr"] <= 1000

    # Custom Amazon URL parser test
    parsed = client.post(
        "/api/gifts/parse-amazon-url",
        json={"url": "https://www.amazon.in/AMYTEL-10000mAh-Compact-Power-Bank/dp/B0HSBGDK4F?ref=sr_1_1"},
    )
    assert parsed.status_code == 200
    pdata = parsed.json()
    assert pdata["is_amazon"] is True
    assert pdata["asin"] == "B0HSBGDK4F"
    assert pdata["amazon_url"] == "https://www.amazon.in/dp/B0HSBGDK4F"


def test_derangement_solver_and_exclusions():
    ids = [10, 20, 30, 40]
    # Force deterministic cycle: 10->20, 20->30, 30->40, 40->10
    exclusions = [
        (10, 30), (10, 40),
        (20, 10), (20, 40),
        (30, 10), (30, 20),
        (40, 20), (40, 30),
    ]
    for _ in range(10):
        mapping = solve_secret_santa_draw(ids, exclusions)
        assert mapping == {10: 20, 20: 30, 30: 40, 40: 10}

    # Impossible exclusion: 10 excludes everyone else
    with pytest.raises(DrawImpossibleError):
        solve_secret_santa_draw(ids, [(10, 20), (10, 30), (10, 40)])


def test_strict_santa_only_wishlist_privacy_a_picks_b():
    """
    CORE REQUIREMENT VERIFICATION:
    4 players: Person A (Organiser), Person B, Person C, Person D.
    Exclusions force the exact draw:
      - Person A picks Person B
      - Person B picks Person C
      - Person C picks Person D
      - Person D picks Person A

    Person B adds Amazon gifts to Person B's wish list.
    Verify:
      1. Person B (Owner) CAN view & edit B's wish list (without seeing A's private reservation flag).
      2. Person A (who picked B!) CAN view B's wish list and privately mark an item as reserved.
      3. Person C CANNOT view B's wish list (HTTP 403 Forbidden + zero leakage in C's portal).
      4. Person D CANNOT view B's wish list (HTTP 403 Forbidden + zero leakage in D's portal).
      5. Person A (even as Organiser!) CANNOT view C's or D's wish lists (HTTP 403 Forbidden),
         and the Organiser Dashboard API leaks ZERO draw assignments or wish lists!
    """
    create_res = client.post(
        "/api/groups",
        json={
            "organiser_name": "Person A",
            "organiser_age": 22,
            "organiser_email": "a@example.com",
            "organiser_whatsapp": "9876543210",
            "organiser_participates": True,
            "participants": [
                {"name": "Person B", "age": 20, "email": "b@example.com", "whatsapp": "9876543211"},
                {"name": "Person C", "age": 23, "email": "c@example.com", "whatsapp": "9876543212"},
                {"name": "Person D", "age": 19, "email": "d@example.com", "whatsapp": "9876543213"},
            ],
            # Indices: 0=A, 1=B, 2=C, 3=D -> Force A->B->C->D->A
            "exclusions": [
                {"giver_index": 0, "excluded_index": 2},
                {"giver_index": 0, "excluded_index": 3},
                {"giver_index": 1, "excluded_index": 0},
                {"giver_index": 1, "excluded_index": 3},
                {"giver_index": 2, "excluded_index": 0},
                {"giver_index": 2, "excluded_index": 1},
                {"giver_index": 3, "excluded_index": 1},
                {"giver_index": 3, "excluded_index": 2},
            ],
            "celebration_type": "Secret Santa",
            "title": "Secret Santa 2026",
            "celebration_date": "Friday, 25 December 2026",
            "budget_inr": 1000,
            "auto_draw": True,
        },
    )
    assert create_res.status_code == 200
    group_info = create_res.json()
    org_token = group_info["organiser_token"]

    # Check Organiser Dashboard API stores registration fields & leaks ZERO assignments or wishlists
    org_dash = client.get(f"/api/organiser/{org_token}").json()
    by_name = {p["name"]: p for p in org_dash["participants"]}
    assert by_name["Person A"]["age"] == 22
    assert by_name["Person A"]["whatsapp"] == "9876543210"
    assert by_name["Person B"]["age"] == 20
    assert by_name["Person B"]["email"] == "b@example.com"
    assert by_name["Person B"]["whatsapp"] == "9876543211"
    for p in org_dash["participants"]:
        assert "assigned_recipient_id" not in p
        assert "wishlist_items" not in p

    token_a = by_name["Person A"]["access_token"]
    token_b = by_name["Person B"]["access_token"]
    token_c = by_name["Person C"]["access_token"]
    token_d = by_name["Person D"]["access_token"]

    id_b = by_name["Person B"]["id"]
    id_c = by_name["Person C"]["id"]
    id_d = by_name["Person D"]["id"]

    # Person B adds 2 gifts (1 from the 360 Amazon catalog, 1 custom Amazon.in link)
    add1 = client.post(
        f"/api/member/{token_b}/wishlist",
        json={"catalog_gift_id": 1, "priority": "must_have", "note": "White color please!"},
    )
    assert add1.status_code == 200
    item1_id = add1.json()["item"]["id"]

    add2 = client.post(
        f"/api/member/{token_b}/wishlist",
        json={
            "title": "Sleepy Owl French Press Coffee Maker",
            "price_inr": 999,
            "amazon_url": "https://www.amazon.in/dp/B09EXAMPLE",
            "priority": "would_love",
        },
    )
    assert add2.status_code == 200

    # Person C also adds a private gift to C's own list
    add_c = client.post(
        f"/api/member/{token_c}/wishlist",
        json={"catalog_gift_id": 2, "priority": "must_have"},
    )
    assert add_c.status_code == 200

    # 1. Person A reveals draw -> confirms Person A picked Person B (with Person B's age)
    reveal_a = client.post(f"/api/member/{token_a}/reveal")
    assert reveal_a.status_code == 200
    assert reveal_a.json()["assigned_recipient"]["name"] == "Person B"
    assert reveal_a.json()["assigned_recipient"]["age"] == 20
    assert len(reveal_a.json()["recipient_wishlist"]) == 2

    # 2. Person A CAN access Person B's wishlist via dedicated endpoint
    a_views_b = client.get(
        f"/api/participants/{id_b}/wishlist",
        headers={"X-Participant-Token": token_a},
    )
    assert a_views_b.status_code == 200
    assert a_views_b.json()["access_role"] == "secret_santa"
    assert len(a_views_b.json()["items"]) == 2
    assert "AMYTEL 10000mAh Compact Power Bank" in a_views_b.json()["items"][1]["title"] or any(
        "AMYTEL" in it["title"] for it in a_views_b.json()["items"]
    )

    # Person A privately marks item1 as "Buying for B"
    res_mark = client.post(
        f"/api/member/{token_a}/recipient-wishlist/{item1_id}/reserve",
        json={"reserved": True},
    )
    assert res_mark.status_code == 200
    assert res_mark.json()["item"]["santa_private_reserved"] is True

    # 3. Person B (Owner) views B's own wishlist -> sees 2 items, NEVER sees `santa_private_reserved`
    b_views_b = client.get(
        f"/api/participants/{id_b}/wishlist",
        headers={"X-Participant-Token": token_b},
    )
    assert b_views_b.status_code == 200
    assert b_views_b.json()["access_role"] == "owner"
    for it in b_views_b.json()["items"]:
        assert "santa_private_reserved" not in it

    # 4. Person C tries to view Person B's wishlist -> STRICT 403 FORBIDDEN!
    c_views_b = client.get(
        f"/api/participants/{id_b}/wishlist",
        headers={"X-Participant-Token": token_c},
    )
    assert c_views_b.status_code == 403

    # 5. Person D tries to view Person B's wishlist -> STRICT 403 FORBIDDEN!
    d_views_b = client.get(
        f"/api/participants/{id_b}/wishlist",
        headers={"X-Participant-Token": token_d},
    )
    assert d_views_b.status_code == 403

    # 6. Person C's portal payload has ZERO leakage of Person B's wishlist
    client.post(f"/api/member/{token_c}/reveal")
    c_portal = client.get(f"/api/member/{token_c}").json()
    assert c_portal["assigned_recipient"]["name"] == "Person D"
    b_roster_entry = next(r for r in c_portal["roster"] if r["name"] == "Person B")
    assert b_roster_entry["wishlist_access"] == "locked"
    assert "AMYTEL" not in str(c_portal)
    assert "Sleepy Owl" not in str(c_portal)

    # 7. Even Person A (the Organiser!) gets 403 FORBIDDEN on Person C's and Person D's wishlists!
    a_views_c = client.get(
        f"/api/participants/{id_c}/wishlist",
        headers={"X-Participant-Token": token_a},
    )
    assert a_views_c.status_code == 403

    a_views_d = client.get(
        f"/api/participants/{id_d}/wishlist",
        headers={"X-Participant-Token": token_a},
    )
    assert a_views_d.status_code == 403

    # 8. Unauthenticated request gets 401
    unauth = client.get(f"/api/participants/{id_b}/wishlist")
    assert unauth.status_code == 401


def test_anonymous_qa_and_html_routes():
    # Missing age / whatsapp / valid email must be rejected (422 or 400)
    bad_res = client.post(
        "/api/groups",
        json={
            "organiser_name": "Alice",
            "organiser_age": 21,
            "organiser_email": "invalid-email",
            "organiser_whatsapp": "123",
            "organiser_participates": True,
            "participants": [{"name": "Bob", "age": 22, "email": "bob@test.com", "whatsapp": "9876500002"}],
            "celebration_date": "2026-12-25",
            "budget_inr": 500,
        },
    )
    assert bad_res.status_code in (400, 422)

    create_res = client.post(
        "/api/groups",
        json={
            "organiser_name": "Alice",
            "organiser_age": 21,
            "organiser_email": "alice@test.com",
            "organiser_whatsapp": "9876500001",
            "organiser_participates": True,
            "participants": [
                {"name": "Bob", "age": 22, "email": "bob@test.com", "whatsapp": "9876500002"},
                {"name": "Charlie", "age": 24, "email": "charlie@test.com", "whatsapp": "9876500003"},
            ],
            "exclusions": [{"giver_index": 0, "excluded_index": 2}],  # Forces Alice -> Bob -> Charlie -> Alice
            "celebration_date": "2026-12-25",
            "budget_inr": 500,
            "auto_draw": True,
        },
    )
    assert create_res.status_code == 200
    info = create_res.json()
    dash = client.get(f"/api/organiser/{info['organiser_token']}").json()
    by_name = {p["name"]: p for p in dash["participants"]}

    alice_tok = by_name["Alice"]["access_token"]
    bob_tok = by_name["Bob"]["access_token"]
    charlie_tok = by_name["Charlie"]["access_token"]

    # Alice sends anonymous question to Bob
    q_res = client.post(
        f"/api/member/{alice_tok}/messages/to-recipient",
        json={"content": "Do you prefer black or blue headphones?"},
    )
    assert q_res.status_code == 200

    # Bob sees message from "Your Secret Santa 🎅" without Alice's name
    bob_msgs = client.get(f"/api/member/{bob_tok}/messages").json()
    assert len(bob_msgs["from_my_santa"]) == 1
    assert bob_msgs["from_my_santa"][0]["sender_label"] == "Your Secret Santa 🎅"
    assert "Alice" not in str(bob_msgs["from_my_santa"])

    # Charlie sees nothing of Alice->Bob's chat
    charlie_msgs = client.get(f"/api/member/{charlie_tok}/messages").json()
    assert charlie_msgs["from_my_santa"] == []
    assert charlie_msgs["to_my_recipient"] == []

    # Verify HTML pages render 200 OK, include Salem Fellowship Youth Secret Santa branding & logo, and mobile responsiveness
    for path in ["/", "/gift-finder", f"/organiser/{info['organiser_token']}", f"/member/{alice_tok}"]:
        resp = client.get(path)
        assert resp.status_code == 200
        html = resp.text
        assert "Salem Fellowship Youth" in html
        assert "Secret Santa" in html
        assert "/static/img/salem-fellowship-logo.png" in html
        assert "/static/img/favicon.png" in html
        assert "drawnames.private" not in html
        assert "SecretSanta.in" not in html
        assert 'name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover"' in html
        # Ensure no rigid desktop-only multi-column inline grids remain in templates
        assert "grid-template-columns: 2fr 1fr" not in html
        assert "grid-template-columns: 1.7fr 1fr" not in html
        assert "grid-template-columns: 2fr 1fr 1fr 1fr" not in html

    logo_resp = client.get("/static/img/salem-fellowship-logo.png")
    assert logo_resp.status_code == 200
    assert logo_resp.headers["content-type"] == "image/png"

    home_html = client.get("/").text
    assert "Quick Fill 4 Players" not in home_html
    assert "quickDemoFill" not in home_html

    wizard_js = client.get("/static/js/wizard.js").text
    assert "Up to ₹1,000" in wizard_js
    assert "Up to ₹500" in wizard_js
    assert "Up to ₹100" in wizard_js
    assert "₹2,000" not in wizard_js
    assert "₹1,500" not in wizard_js

    css_resp = client.get("/static/css/styles.css")
    assert css_resp.status_code == 200
    assert "@media (max-width: 640px)" in css_resp.text
    assert "@media (max-width: 370px)" in css_resp.text
    # Verify Burgundy (#6e0d25), Crimson (#c8102e), Evergreen Pine (#145a32), Gold (#d4af37) & Christmas fonts
    css_low = css_resp.text.lower()
    assert "#6e0d25" in css_low
    assert "#c8102e" in css_low
    assert "#145a32" in css_low
    assert "#d4af37" in css_low
    assert "berkshire swash" in css_low
    assert "youth-bg-1.jpg" in css_low
    assert "youth-bg-2.jpg" in css_low

    # Verify both uploaded Salem Fellowship Youth background photos are served cleanly
    for bg_img in ["/static/img/youth-bg-1.jpg", "/static/img/youth-bg-2.jpg"]:
        bg_resp = client.get(bg_img)
        assert bg_resp.status_code == 200
        assert bg_resp.headers["content-type"] == "image/jpeg"

    # Verify footer phrase removed & Spinning Wheel of Secret Santa present on member portal
    for p_url in ["/", "/gift-finder", f"/organiser/{info['organiser_token']}", f"/member/{alice_tok}"]:
        page_text = client.get(p_url).text
        assert "Strict 1-to-1 Santa Wishlist Privacy" not in page_text

    member_html = client.get(f"/member/{alice_tok}").text
    assert "santa-wheel-canvas" in member_html
    assert "spinWheelAndReveal" in member_html
