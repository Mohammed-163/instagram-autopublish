"""
Instagram Graph API wrapper — direct publishing (no third-party agent).
Uses the container model: create container -> poll status -> publish.
Also handles token verification, exchange (renewal), and insights pulling.
"""
import time

import requests

from . import config


class InstagramAPIError(Exception):
    """No vendor response body, URL, or credential is safe to log."""

    def __init__(self, message="Instagram API request failed", *, status=None, code=None, subcode=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.subcode = subcode

    def diagnostic(self):
        fields = (("HTTP", self.status), ("Meta", self.code), ("subcode", self.subcode))
        return ", ".join(f"{key} {val}" for key, val in fields if type(val) is int) or "no numeric code"

    def access_alert(self):
        if self.code in (10, 200, 294):
            return "Meta رفضت صلاحية الوصول إلى Instagram", "تحقق من تفويض التطبيق وربطه بالحساب."
        if self.code in (102, 190) or self.status == 401:
            return "Meta رفضت مصادقة Instagram", "قد يكون التوكن منتهيًا أو أُلغي تفويضه."
        return "تعذّر فحص وصول Instagram", "أوقفنا هذه المحاولة قبل النشر؛ الخطأ لا يثبت انتهاء التوكن."


INSTAGRAM_LOGIN_BASE = "https://graph.instagram.com/v25.0"
INSTAGRAM_REFRESH_URL = "https://graph.instagram.com/refresh_access_token"


def auth_mode():
    mode = config.optional_env("IG_AUTH_MODE").strip() or "facebook"
    if mode not in ("facebook", "instagram"):
        raise ValueError("IG_AUTH_MODE must be facebook or instagram")
    return mode


def _api_result(resp):
    try:
        data = resp.json()
    except ValueError:
        raise InstagramAPIError("Invalid Instagram API response", status=resp.status_code) from None
    if not isinstance(data, dict) or not 200 <= resp.status_code < 300 or "error" in data:
        error = data.get("error") if isinstance(data, dict) else None
        error = error if isinstance(error, dict) else {}
        code, subcode = error.get("code"), error.get("error_subcode")
        raise InstagramAPIError(
            status=resp.status_code,
            code=code if type(code) is int else None,
            subcode=subcode if type(subcode) is int else None,
        )
    return data


class InstagramClient:
    def __init__(self, access_token: str, ig_business_id: str, *, mode: str = "facebook"):
        self.access_token = access_token
        self.ig_business_id = ig_business_id
        self.mode = mode
        self.base = INSTAGRAM_LOGIN_BASE if mode == "instagram" else config.GRAPH_API_BASE

    @classmethod
    def from_env(cls):
        if auth_mode() == "instagram":
            return cls(config.require_env("IG_LOGIN_ACCESS_TOKEN"), config.require_env("IG_LOGIN_ACCOUNT_ID"),
                       mode="instagram")
        return cls(config.require_env("IG_ACCESS_TOKEN"), config.require_env("IG_BUSINESS_ID"))

    def verify_account(self, expected_username: str | None = None):
        data = self._request("GET", self.ig_business_id, params={"fields": "username"})
        username = data.get("username")
        if not isinstance(username, str) or not username:
            raise InstagramAPIError("Instagram did not return an account name")
        if expected_username is not None and username.casefold() != expected_username.strip().lstrip("@").casefold():
            raise InstagramAPIError("Instagram account does not match IG_EXPECTED_USERNAME")

    def verify_publishing_access(self):
        """Check the publishing quota endpoint without creating any media."""
        data = self._request("GET", f"{self.ig_business_id}/content_publishing_limit",
                             params={"fields": "quota_usage"})
        entries = data.get("data")
        if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict) or type(entries[0].get("quota_usage")) is not int:
            raise InstagramAPIError("Instagram did not confirm publishing-quota access")

    @staticmethod
    def refresh_instagram_login(token: str) -> tuple[str, int]:
        try:
            response = requests.get(INSTAGRAM_REFRESH_URL,
                                    params={"grant_type": "ig_refresh_token", "access_token": token},
                                    timeout=30, allow_redirects=False)
        except requests.RequestException:
            raise InstagramAPIError("Instagram refresh network failure") from None
        data = _api_result(response)
        candidate, lifetime = data.get("access_token"), data.get("expires_in")
        if not isinstance(candidate, str) or not candidate.strip() or type(lifetime) is not int or not 45*86400 <= lifetime <= 65*86400:
            raise InstagramAPIError("Instagram did not return a usable long-lived token and lifetime")
        return candidate, lifetime

    def _request(self, method: str, path: str, **kwargs) -> dict:
        url = f"{self.base}/{path}"
        params = kwargs.pop("params", {})
        timeout = kwargs.pop("timeout", 30)
        headers = {**kwargs.pop("headers", {}), "Authorization": f"Bearer {self.access_token}"}
        try:
            resp = requests.request(method, url, params=params, headers=headers, timeout=timeout,
                                    allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise InstagramAPIError("Instagram API network failure") from None
        return _api_result(resp)

    # -- Publishing ---------------------------------------------------------
    def create_reel_container(self, video_url: str, caption: str, *, thumb_offset_ms: int | None = None) -> str:
        params = {
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "share_to_feed": "true",
        }
        if thumb_offset_ms is not None:
            if type(thumb_offset_ms) is not int or thumb_offset_ms < 0:
                raise ValueError("Reel thumbnail offset must be non-negative milliseconds")
            params["thumb_offset"] = str(thumb_offset_ms)
        data = self._request("POST", f"{self.ig_business_id}/media", params=params)
        return data["id"]

    def check_container_status(self, container_id: str) -> str:
        data = self._request("GET", container_id, params={"fields": "status_code"})
        return data.get("status_code", "UNKNOWN")

    def wait_for_container(self, container_id: str) -> None:
        for _ in range(config.CONTAINER_POLL_MAX_ATTEMPTS):
            status = self.check_container_status(container_id)
            if status == "FINISHED":
                return
            if status == "ERROR":
                raise InstagramAPIError(f"Container {container_id} processing failed")
            time.sleep(config.CONTAINER_POLL_INTERVAL_SECONDS)
        raise InstagramAPIError(f"Container {container_id} timed out waiting for FINISHED status")

    def publish_container(self, container_id: str) -> str:
        data = self._request(
            "POST", f"{self.ig_business_id}/media_publish",
            params={"creation_id": container_id},
        )
        return data["id"]

    def publish_reel(self, video_url: str, caption: str) -> str:
        """Full flow: create container, wait, publish. Returns media ID."""
        container_id = self.create_reel_container(video_url, caption)
        self.wait_for_container(container_id)
        return self.publish_container(container_id)

    # -- Insights -------------------------------------------------------------
    def get_media_insights(self, media_id: str) -> dict:
        data = self._request(
            "GET", f"{media_id}/insights",
            params={"metric": "reach,saved,shares,likes,comments"},
        )
        result = {}
        for item in data.get("data", []):
            values = item.get("values", [])
            result[item["name"]] = values[0]["value"] if values else None
        return result

    def get_recent_media(self, limit: int = 30) -> list:
        data = self._request(
            "GET", f"{self.ig_business_id}/media",
            params={"fields": "id,caption,timestamp,media_type", "limit": limit},
        )
        return data.get("data", [])

    # -- Token management -------------------------------------------------------
    def verify_token(self) -> bool:
        try:
            self.verify_account()
            return True
        except InstagramAPIError:
            return False

    @staticmethod
    def exchange_token(app_id: str, app_secret: str, current_token: str) -> str:
        """Legacy Facebook token exchange; a successful exchange need not extend expiry."""
        resp = requests.get(
            "https://graph.facebook.com/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": app_id,
                "client_secret": app_secret,
                "fb_exchange_token": current_token,
            },
            timeout=30,
            allow_redirects=False,
        )
        data = _api_result(resp)
        token = data.get("access_token")
        if not isinstance(token, str) or not token:
            raise InstagramAPIError("No token in Facebook exchange response")
        return token
