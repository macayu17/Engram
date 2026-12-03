from fastapi import HTTPException
import pytest

from api.services.scopes import require_personal_permission, resolve_namespace

API_KEY_USER: dict[str, object] = {"id": "user"}
OAUTH_USER: dict[str, object] = {"id": "user", "oauth_namespace": "work"}


def test_api_key_user_keeps_requested_or_default_namespace() -> None:
    assert resolve_namespace(API_KEY_USER, "side-project.v2") == "side-project.v2"
    assert resolve_namespace(API_KEY_USER, None) is None


def test_api_key_user_cannot_use_invalid_namespace() -> None:
    with pytest.raises(HTTPException) as error:
        resolve_namespace(API_KEY_USER, "../other")
    assert error.value.status_code == 422


def test_oauth_user_is_pinned_to_granted_namespace() -> None:
    assert resolve_namespace(OAUTH_USER, None) == "work"
    assert resolve_namespace(OAUTH_USER, "work") == "work"
    with pytest.raises(HTTPException) as error:
        resolve_namespace(OAUTH_USER, "personal")
    assert error.value.status_code == 403


def test_only_api_key_users_can_include_personal_memories() -> None:
    require_personal_permission(API_KEY_USER, True)
    require_personal_permission(OAUTH_USER, False)
    with pytest.raises(HTTPException) as error:
        require_personal_permission(OAUTH_USER, True)
    assert error.value.status_code == 403
