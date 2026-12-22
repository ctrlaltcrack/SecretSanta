import os
import tempfile

# Point SQLAlchemy to an isolated temporary SQLite database before importing app
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["SECRET_SANTA_DB_URL"] = f"sqlite:///{_tmp_db.name}"

import pytest
from fastapi.testclient import TestClient

from app.auth import DEFAULT_ADMIN_PASSWORD, DEFAULT_ADMIN_USERNAME
from app.database import Base, engine
from app.derangement import DrawImpossibleError, solve_secret_santa_draw
from app.main import app


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def make_client() -> TestClient:
    return TestClient(app)


def login_admin(c: TestClient, username: str = DEFAULT_ADMIN_USERNAME, password: str = DEFAULT_ADMIN_PASSWORD):
    res = c.post("/api/admin/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res


def test_amazon_catalog_has_all_920_products_and_filters():
    c = make_client()
    res = c.get("/api/gifts?limit=920")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 920
    assert len(data["items"]) == 920

    for item in data["items"]:
        assert "amazon.in" in item["amazon_url"]
        assert item["image_url"].startswith("https://m.media-amazon.com/images/I/")
        assert item["price_inr"] > 0
        assert item["title"]

    xmas = c.get("/api/gifts?category=Christmas+%26+Santa&limit=200").json()
    assert xmas["total"] >= 80

    under_500 = c.get("/api/gifts?max_price=500&limit=920").json()
    assert under_500["total"] >= 750
    for item in under_500["items"]:
        assert item["price_inr"] <= 500

    filtered = c.get("/api/gifts?q=power+bank&max_price=1000").json()
    assert filtered["total"] >= 1
    for item in filtered["items"]:
        assert item["price_inr"] <= 1000

    parsed = c.post(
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
    exclusions = [
        (10, 30), (10, 40),
        (20, 10), (20, 40),
        (30, 10), (30, 20),
        (40, 20), (40, 30),
    ]
    for _ in range(10):
        mapping = solve_secret_santa_draw(ids, exclusions)
        assert mapping == {10: 20, 20: 30, 30: 40, 40: 10}

    with pytest.raises(DrawImpossibleError):
        solve_secret_santa_draw(ids, [(10, 20), (10, 30), (10, 40)])


def test_admin_auth_gate_and_public_protection():
    """
    Random internet visitors must NOT be able to create groups or inspect Admin APIs.
    """
    anon = make_client()

    # /admin redirects unauthenticated users to /admin/login
    admin_page = anon.get("/admin", follow_redirects=False)
    assert admin_page.status_code == 302
    assert admin_page.headers["location"] == "/admin/login"

    # Admin APIs strictly require login
    assert anon.get("/api/admin/groups").status_code == 401
    assert anon.post("/api/admin/groups", json={"title": "Spam"}).status_code == 401
    assert anon.get("/api/admin/me").status_code == 401

    # Old public POST /api/groups endpoint no longer exists
    assert anon.post("/api/groups", json={}).status_code == 404

    # Wrong password fails with 401
    bad_login = anon.post("/api/admin/login", json={"username": DEFAULT_ADMIN_USERNAME, "password": "wrong-password"})
    assert bad_login.status_code == 401

    # Valid login sets persistent cookie and grants access
    login_admin(anon)
    me = anon.get("/api/admin/me")
    assert me.status_code == 200
    assert me.json()["username"] == DEFAULT_ADMIN_USERNAME

    # Change password works and old password stops working
    chg = anon.post(
        "/api/admin/change-password",
        json={"current_password": DEFAULT_ADMIN_PASSWORD, "new_password": "NewSalemPassword#2026"},
    )
    assert chg.status_code == 200
    anon.post("/api/admin/logout")
    assert anon.get("/api/admin/groups").status_code == 401
    assert anon.post(
        "/api/admin/login",
        json={"username": DEFAULT_ADMIN_USERNAME, "password": DEFAULT_ADMIN_PASSWORD},
    ).status_code == 401
    login_admin(anon, DEFAULT_ADMIN_USERNAME, "NewSalemPassword#2026")
    assert anon.get("/api/admin/me").status_code == 200


def test_boys_and_girls_groups_admin_oversight_and_member_privacy():
    """
    Verify:
      1. Admin logs in and creates TWO separate groups: Boys Santa Group & Girls Santa Group.
      2. Admin Superior Oversight (/api/admin/groups/{id}) sees:
         - Exact Drawer -> Picker AND Picked-By mapping (A -> B -> C -> D -> A)
         - Visual draw_chains
         - Every member's age, email, WhatsApp, private login link
         - Every member's opted wishlist gifts + private Santa reservation flag
      3. Member-to-member privacy is STILL strictly enforced:
         - B (owner) sees B's own wishlist (never sees santa_private_reserved)
         - A (who picked B) sees B's wishlist and can privately reserve an item
         - C and D get 403 Forbidden on B's wishlist and zero leakage in their portals
         - A gets 403 Forbidden on C's and D's wishlists
      4. Public Youth Member Lookup (/api/public/member-lookup) finds a member by email or WhatsApp.
      5. Admin can delete a group to free Render database space.
    """
    admin = make_client()
    login_admin(admin)

    # 1. Create Boys Santa Group with deterministic cycle A -> B -> C -> D -> A
    boys_res = admin.post(
        "/api/admin/groups",
        json={
            "group_category": "boys",
            "title": "Salem Youth Boys Secret Santa 2026",
            "organiser_name": "Boy A",
            "organiser_age": 22,
            "organiser_email": "boya@salem.org",
            "organiser_whatsapp": "9876543210",
            "organiser_participates": True,
            "participants": [
                {"name": "Boy B", "age": 20, "email": "boyb@salem.org", "whatsapp": "9876543211"},
                {"name": "Boy C", "age": 23, "email": "boyc@salem.org", "whatsapp": "9876543212"},
                {"name": "Boy D", "age": 19, "email": "boyd@salem.org", "whatsapp": "9876543213"},
            ],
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
            "celebration_date": "Friday, 25 December 2026",
            "budget_inr": 1000,
            "auto_draw": True,
        },
    )
    assert boys_res.status_code == 200, boys_res.text
    boys_id = boys_res.json()["group"]["id"]

    # 2. Create Girls Santa Group
    girls_res = admin.post(
        "/api/admin/groups",
        json={
            "group_category": "girls",
            "title": "Salem Youth Girls Secret Santa 2026",
            "organiser_name": "Girl 1",
            "organiser_age": 21,
            "organiser_email": "girl1@salem.org",
            "organiser_whatsapp": "9876500101",
            "organiser_participates": True,
            "participants": [
                {"name": "Girl 2", "age": 20, "email": "girl2@salem.org", "whatsapp": "9876500102"},
                {"name": "Girl 3", "age": 22, "email": "girl3@salem.org", "whatsapp": "9876500103"},
            ],
            "celebration_type": "Secret Santa",
            "celebration_date": "Friday, 25 December 2026",
            "budget_inr": 500,
            "auto_draw": True,
        },
    )
    assert girls_res.status_code == 200, girls_res.text
    girls_id = girls_res.json()["group"]["id"]

    # Admin lists all groups -> sees both Boys and Girls groups immediately upon login
    groups_list = admin.get("/api/admin/groups").json()["groups"]
    assert len(groups_list) == 2
    categories = {g["group_category"] for g in groups_list}
    assert categories == {"boys", "girls"}

    # Inspect Boys Group via Admin Super-Oversight
    boys_detail = admin.get(f"/api/admin/groups/{boys_id}").json()
    by_name = {p["name"]: p for p in boys_detail["participants"]}
    assert boys_detail["group"]["group_category"] == "boys"
    assert len(boys_detail["draw_chains"]) == 1
    assert boys_detail["draw_chains"][0] == "Boy A ➔ Boy B ➔ Boy C ➔ Boy D ➔ Boy A"

    # Verify exact Drawer -> Picker AND Picked-By oversight for Admin
    assert by_name["Boy A"]["picked_recipient"]["name"] == "Boy B"
    assert by_name["Boy A"]["picked_by"]["name"] == "Boy D"
    assert by_name["Boy B"]["picked_recipient"]["name"] == "Boy C"
    assert by_name["Boy B"]["picked_by"]["name"] == "Boy A"
    assert by_name["Boy B"]["age"] == 20
    assert by_name["Boy B"]["email"] == "boyb@salem.org"
    assert by_name["Boy B"]["whatsapp"] == "9876543211"

    token_a = by_name["Boy A"]["access_token"]
    token_b = by_name["Boy B"]["access_token"]
    token_c = by_name["Boy C"]["access_token"]
    token_d = by_name["Boy D"]["access_token"]
    id_b = by_name["Boy B"]["id"]
    id_c = by_name["Boy C"]["id"]
    id_d = by_name["Boy D"]["id"]

    # Boy B adds 2 gifts (1 from Amazon catalog, 1 custom Amazon.in link)
    anon = make_client()
    add1 = anon.post(
        f"/api/member/{token_b}/wishlist",
        json={"catalog_gift_id": 1, "priority": "must_have", "note": "White color please!"},
    )
    assert add1.status_code == 200
    item1_id = add1.json()["item"]["id"]

    add2 = anon.post(
        f"/api/member/{token_b}/wishlist",
        json={
            "title": "Sleepy Owl French Press Coffee Maker",
            "price_inr": 999,
            "amazon_url": "https://www.amazon.in/dp/B09EXAMPLE",
            "priority": "would_love",
        },
    )
    assert add2.status_code == 200

    # Boy A reveals draw -> confirms Boy A picked Boy B
    reveal_a = anon.post(f"/api/member/{token_a}/reveal")
    assert reveal_a.status_code == 200
    assert reveal_a.json()["assigned_recipient"]["name"] == "Boy B"
    assert len(reveal_a.json()["recipient_wishlist"]) == 2

    # Boy A privately marks item1 as buying
    res_mark = anon.post(
        f"/api/member/{token_a}/recipient-wishlist/{item1_id}/reserve",
        json={"reserved": True},
    )
    assert res_mark.status_code == 200
    assert res_mark.json()["item"]["santa_private_reserved"] is True

    # Admin Superior Oversight sees Boy B's opted gifts AND Boy A's reservation!
    boys_detail_after = admin.get(f"/api/admin/groups/{boys_id}").json()
    boy_b_admin = next(p for p in boys_detail_after["participants"] if p["name"] == "Boy B")
    assert len(boy_b_admin["wishlist_items"]) == 2
    assert any(it["santa_private_reserved"] is True for it in boy_b_admin["wishlist_items"])

    # Member-to-member privacy STILL enforced:
    # - Boy B sees own list without santa_private_reserved
    b_views_b = anon.get(f"/api/participants/{id_b}/wishlist", headers={"X-Participant-Token": token_b})
    assert b_views_b.status_code == 200
    for it in b_views_b.json()["items"]:
        assert "santa_private_reserved" not in it

    # - Boy A sees Boy B's list
    a_views_b = anon.get(f"/api/participants/{id_b}/wishlist", headers={"X-Participant-Token": token_a})
    assert a_views_b.status_code == 200
    assert a_views_b.json()["access_role"] == "secret_santa"

    # - Boy C & Boy D get 403 Forbidden on Boy B's list
    assert anon.get(f"/api/participants/{id_b}/wishlist", headers={"X-Participant-Token": token_c}).status_code == 403
    assert anon.get(f"/api/participants/{id_b}/wishlist", headers={"X-Participant-Token": token_d}).status_code == 403
    assert anon.get(f"/api/participants/{id_c}/wishlist", headers={"X-Participant-Token": token_a}).status_code == 403
    assert anon.get(f"/api/participants/{id_d}/wishlist", headers={"X-Participant-Token": token_a}).status_code == 403
    assert anon.get(f"/api/participants/{id_b}/wishlist").status_code == 401

    # - Boy C's portal has ZERO leakage of Boy B's gifts
    anon.post(f"/api/member/{token_c}/reveal")
    c_portal = anon.get(f"/api/member/{token_c}").json()
    assert c_portal["assigned_recipient"]["name"] == "Boy D"
    assert "Sleepy Owl" not in str(c_portal)

    # Public Member Lookup by Email and by WhatsApp works
    lookup_email = anon.post("/api/public/member-lookup", json={"identifier": "boyb@salem.org"})
    assert lookup_email.status_code == 200
    assert lookup_email.json()["matches"][0]["portal_url"] == f"/member/{token_b}"

    lookup_wa = anon.post("/api/public/member-lookup", json={"identifier": "+91 98765 43211"})
    assert lookup_wa.status_code == 200
    assert lookup_wa.json()["matches"][0]["portal_url"] == f"/member/{token_b}"

    # Admin deletes Girls group to save Render DB space
    del_res = admin.delete(f"/api/admin/groups/{girls_id}")
    assert del_res.status_code == 200
    remaining = admin.get("/api/admin/groups").json()["groups"]
    assert len(remaining) == 1
    assert remaining[0]["id"] == boys_id


def test_anonymous_qa_and_html_routes():
    admin = make_client()
    login_admin(admin)

    # Missing/invalid email or whatsapp rejected
    bad_res = admin.post(
        "/api/admin/groups",
        json={
            "group_category": "boys",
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

    create_res = admin.post(
        "/api/admin/groups",
        json={
            "group_category": "girls",
            "organiser_name": "Alice",
            "organiser_age": 21,
            "organiser_email": "alice@test.com",
            "organiser_whatsapp": "9876500001",
            "organiser_participates": True,
            "participants": [
                {"name": "Bob", "age": 22, "email": "bob@test.com", "whatsapp": "9876500002"},
                {"name": "Charlie", "age": 24, "email": "charlie@test.com", "whatsapp": "9876500003"},
            ],
            "exclusions": [{"giver_index": 0, "excluded_index": 2}],  # Alice -> Bob -> Charlie -> Alice
            "celebration_date": "2026-12-25",
            "budget_inr": 500,
            "auto_draw": True,
        },
    )
    assert create_res.status_code == 200
    gid = create_res.json()["group"]["id"]
    dash = admin.get(f"/api/admin/groups/{gid}").json()
    by_name = {p["name"]: p for p in dash["participants"]}

    alice_tok = by_name["Alice"]["access_token"]
    bob_tok = by_name["Bob"]["access_token"]
    charlie_tok = by_name["Charlie"]["access_token"]

    # Alice sends anonymous question to Bob
    q_res = admin.post(
        f"/api/member/{alice_tok}/messages/to-recipient",
        json={"content": "Do you prefer black or blue headphones?"},
    )
    assert q_res.status_code == 200

    # Bob sees message from "Your Secret Santa 🎅" without Alice's name
    bob_msgs = admin.get(f"/api/member/{bob_tok}/messages").json()
    assert len(bob_msgs["from_my_santa"]) == 1
    assert bob_msgs["from_my_santa"][0]["sender_label"] == "Your Secret Santa 🎅"
    assert "Alice" not in str(bob_msgs["from_my_santa"])
    alice_msg_id = bob_msgs["from_my_santa"][0]["id"]

    # Bob and Charlie CANNOT edit or delete Alice's message (403 Forbidden)
    assert admin.patch(
        f"/api/member/{bob_tok}/messages/{alice_msg_id}",
        json={"content": "Hacked!"},
    ).status_code == 403
    assert admin.delete(f"/api/member/{bob_tok}/messages/{alice_msg_id}").status_code == 403
    assert admin.delete(f"/api/member/{charlie_tok}/messages/{alice_msg_id}").status_code == 403

    # Alice CAN edit her own message, and Bob sees the updated text
    edit_res = admin.patch(
        f"/api/member/{alice_tok}/messages/{alice_msg_id}",
        json={"content": "Do you prefer black, blue, or green headphones?"},
    )
    assert edit_res.status_code == 200
    bob_msgs_edited = admin.get(f"/api/member/{bob_tok}/messages").json()
    assert bob_msgs_edited["from_my_santa"][0]["content"] == "Do you prefer black, blue, or green headphones?"

    # Bob replies to his Secret Santa, edits his reply, and Alice CANNOT edit/delete Bob's reply
    reply_res = admin.post(
        f"/api/member/{bob_tok}/messages/to-santa",
        json={"content": "Blue please!"},
    )
    assert reply_res.status_code == 200
    bob_msgs_after_reply = admin.get(f"/api/member/{bob_tok}/messages").json()
    bob_reply_id = next(m["id"] for m in bob_msgs_after_reply["from_my_santa"] if m["is_mine"])

    assert admin.patch(
        f"/api/member/{alice_tok}/messages/{bob_reply_id}",
        json={"content": "Tampered"},
    ).status_code == 403
    assert admin.delete(f"/api/member/{alice_tok}/messages/{bob_reply_id}").status_code == 403

    bob_edit = admin.patch(
        f"/api/member/{bob_tok}/messages/{bob_reply_id}",
        json={"content": "Actually matte black please!"},
    )
    assert bob_edit.status_code == 200
    alice_msgs = admin.get(f"/api/member/{alice_tok}/messages").json()
    assert any(m["content"] == "Actually matte black please!" for m in alice_msgs["to_my_recipient"])

    # Both Alice and Bob can delete their own messages
    assert admin.delete(f"/api/member/{alice_tok}/messages/{alice_msg_id}").status_code == 200
    assert admin.delete(f"/api/member/{bob_tok}/messages/{bob_reply_id}").status_code == 200
    assert admin.get(f"/api/member/{bob_tok}/messages").json()["from_my_santa"] == []

    charlie_msgs = admin.get(f"/api/member/{charlie_tok}/messages").json()
    assert charlie_msgs["from_my_santa"] == []
    assert charlie_msgs["to_my_recipient"] == []

    # Verify HTML pages render 200 OK, branding, logo, mobile viewport, and removed footer text
    for path in ["/", "/admin/login", "/admin", "/gift-finder", f"/member/{alice_tok}"]:
        resp = admin.get(path)
        assert resp.status_code == 200
        html = resp.text
        assert "Salem Fellowship Youth" in html
        assert "Secret Santa" in html
        assert "/static/img/salem-fellowship-logo.png" in html
        assert "/static/img/favicon.png" in html
        assert "Strict 1-to-1 Santa Wishlist Privacy" not in html
        assert 'name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover"' in html

    # Verify assets and spinning wheel
    assert admin.get("/static/img/salem-fellowship-logo.png").status_code == 200
    assert admin.get("/static/img/youth-bg-1.jpg").status_code == 200
    assert admin.get("/static/img/youth-bg-2.jpg").status_code == 200
    assert admin.get("/static/img/youth-bg-3.jpg").status_code == 200

    admin_js = admin.get("/static/js/admin.js").text
    assert "Secret Santa Group" in admin_js
    assert "Boys Santa Group" not in admin_js
    assert "Girls Santa Group" not in admin_js
    assert "js-cm-age" in admin_js
    admin_html = admin.get("/admin").text
    assert "Up to ₹1,000" in admin_html
    assert "admin-add-age" in admin_html
    assert "Boys Santa Group" not in admin_html
    assert "Girls Santa Group" not in admin_html

    member_html = admin.get(f"/member/{alice_tok}").text
    assert "santa-wheel-canvas" in member_html
    assert "spinWheelAndReveal" in member_html
    assert "custom-gift-photo-file" in member_html
    assert "christmas-bg-stage" in member_html

    # Verify custom product with non-Amazon link + uploaded base64 photo saves cleanly
    custom_photo_res = admin.post(
        f"/api/member/{alice_tok}/wishlist",
        json={
            "title": "Custom Hoodie from Myntra",
            "price_inr": 899,
            "amazon_url": "https://www.myntra.com/sweatshirts/example/12345/buy",
            "image_url": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA==",
            "priority": "must_have",
        },
    )
    assert custom_photo_res.status_code == 200, custom_photo_res.text
    assert custom_photo_res.json()["item"]["image_url"].startswith("data:image/jpeg;base64,")

    # Verify home page has public self-registration button and form
    home_html = admin.get("/").text
    assert "openSelfRegisterModal" in home_html
    assert "self-register-modal" in home_html

    # Verify public self-registration works WITHOUT email (Mail ID is optional)
    anon_reg = make_client()
    self_reg_res = anon_reg.post(
        "/api/public/register",
        json={"name": "Grace", "age": 20, "whatsapp": "9876599901"},
    )
    assert self_reg_res.status_code == 200, self_reg_res.text
    self_reg_data = self_reg_res.json()
    assert self_reg_data["member_name"] == "Grace"
    assert self_reg_data["portal_url"].startswith("/member/")

    # Duplicate WhatsApp self-registration is rejected cleanly
    dup_reg = anon_reg.post(
        "/api/public/register",
        json={"name": "Grace 2", "age": 20, "whatsapp": "9876599901"},
    )
    assert dup_reg.status_code == 400

    # Verify admin can also add a participant without Mail ID
    no_email_add = admin.post(
        f"/api/admin/groups/{gid}/participants",
        json={"name": "Hannah", "age": 21, "whatsapp": "9876599902"},
    )
    assert no_email_add.status_code == 200, no_email_add.text

    # Verify Admin Registrations Dashboard API & Excel (.xlsx) Export
    assert anon_reg.get("/api/admin/registrations").status_code == 401
    assert anon_reg.get("/api/admin/registrations/export.xlsx").status_code == 401

    reg_dash = admin.get("/api/admin/registrations")
    assert reg_dash.status_code == 200
    reg_data = reg_dash.json()
    assert reg_data["total_registered"] >= 5
    reg_names = {r["name"] for r in reg_data["registrations"]}
    assert {"Alice", "Bob", "Charlie", "Grace", "Hannah"}.issubset(reg_names)

    xlsx_resp = admin.get("/api/admin/registrations/export.xlsx")
    assert xlsx_resp.status_code == 200
    assert "spreadsheetml.sheet" in xlsx_resp.headers["content-type"]
    assert "salem_secret_santa_registrations.xlsx" in xlsx_resp.headers["content-disposition"]
    import io, zipfile
    with zipfile.ZipFile(io.BytesIO(xlsx_resp.content)) as zf:
        assert "xl/worksheets/sheet1.xml" in zf.namelist()
        sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "Grace" in sheet_xml
        assert "9876599901" in sheet_xml
        assert "Hannah" in sheet_xml

    css_resp = admin.get("/static/css/styles.css")
    assert css_resp.status_code == 200
    css_low = css_resp.text.lower()
    assert "#6e0d25" in css_low
    assert "#c8102e" in css_low
    assert "#145a32" in css_low
    assert "#d4af37" in css_low
    assert "@media (max-width: 640px)" in css_low
    for theme_id in ["santa-evergreen", "candlelight-pine", "peppermint", "gingerbread", "poinsettia"]:
        assert f'data-theme="{theme_id}"' in css_low
        assert theme_id in admin_html
