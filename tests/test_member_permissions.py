"""PRD section 7 "Permission dan role" — `PUT /v1/members/{id}/permissions`
grants a member extra permission codes on top of their role template
(`BusinessUser.effective_permissions()` unions the two). Granting bumps
`perm_version`, which immediately revokes any access token already issued
for that membership (`apps.core.authentication`'s `pv` claim check) — the
member needs a fresh token to see the new grant.
"""

import uuid

import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture
def team_member_login(api, business):
    """A TEAM_MEMBER business_user with no extra grants, plus a helper to
    mint a fresh token for it (role templates grant team_member nothing
    checkout-related under the default `cashier` flow).
    """
    from apps.business.models import Business
    from apps.core.models import User
    from apps.member.models import BusinessUser, Role

    biz = Business.objects.get(uuid=business["business_id"])
    user = User.objects.create(
        email=f"tm-{uuid.uuid4().hex[:8]}@example.test", first_name="Team", last_name="Member",
    )
    user.set_password("whatever-not-used")
    user.save(update_fields=["password"])
    member_bu = BusinessUser.all_objects.create(business=biz, user=user, role=Role.TEAM_MEMBER)
    return member_bu


def _client_with_token(api, business_user):
    from apps.core.auth_service import issue_token_pair

    business_user.refresh_from_db()  # perm_version may have been bumped since the caller's instance was loaded
    tokens = issue_token_pair(user=business_user.user, business_user=business_user)
    member_api = api.__class__()
    member_api.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access_token']}")
    return member_api, tokens


def test_owner_can_grant_an_extra_permission_to_a_team_member(api, business, team_member_login):
    bu = team_member_login
    stale_api, _ = _client_with_token(api, bu)
    assert stale_api.get("/v1/checkouts").status_code == 403

    grant = api.put(f"/v1/members/{bu.uuid}/permissions", {"codes": ["checkout.read"]}, format="json")
    assert grant.status_code == 200, grant.content

    # The token minted before the grant is now revoked (perm_version bumped).
    # DRF's auth failures come back as 403 here, not 401 — our authenticator
    # has no WWW-Authenticate header, so DRF coerces it (same convention as
    # tests/test_auth.py's unauthenticated-request case) — so the assertion
    # is on the error code, to tell "token revoked" apart from a plain
    # permission denial that would also be a 403.
    revoked = stale_api.get("/v1/checkouts")
    assert revoked.status_code == 403
    assert revoked.json()["error"]["code"] == "authentication_failed"

    fresh_api, _ = _client_with_token(api, bu)
    assert fresh_api.get("/v1/checkouts").status_code == 200


def test_setting_permissions_replaces_the_previous_grant_set(api, business, team_member_login):
    bu = team_member_login
    api.put(f"/v1/members/{bu.uuid}/permissions", {"codes": ["checkout.read"]}, format="json")
    second = api.put(f"/v1/members/{bu.uuid}/permissions", {"codes": ["catalog.read"]}, format="json")
    assert second.status_code == 200, second.content

    member_api, _ = _client_with_token(api, bu)
    # catalog.read is already in the team_member role template, so this
    # isn't a useful positive check on its own — the real assertion is that
    # the earlier checkout.read grant did NOT survive the replacement.
    assert member_api.get("/v1/checkouts").status_code == 403


def test_unknown_permission_code_is_rejected(api, business, team_member_login):
    bu = team_member_login
    resp = api.put(f"/v1/members/{bu.uuid}/permissions", {"codes": ["not.a.real.permission"]}, format="json")
    assert resp.status_code == 422, resp.content


def test_the_owner_membership_cannot_be_changed(api, business):
    from apps.member.models import BusinessUser, Role

    owner_bu = BusinessUser.objects.get(business__uuid=business["business_id"], role=Role.OWNER)
    resp = api.put(f"/v1/members/{owner_bu.uuid}/permissions", {"codes": []}, format="json")
    assert resp.status_code == 403, resp.content
