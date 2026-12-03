"""
Google Search Console + Indexing API integration for Numi.

Provides the SEO & GEO Specialist agent with tools to:
- Submit/refresh sitemaps
- Inspect individual URL indexing status
- Request immediate indexing of new pages via Google Indexing API

Authentication:
  Set GOOGLE_SERVICE_ACCOUNT_JSON in .env with the full contents of the
  service account JSON key file (downloaded from Google Cloud Console).
  The service account (service-account@your-project.iam.gserviceaccount.com)
  must be added as Owner in Google Search Console for the target property.

Usage:
  from src.integrations.google_search_console import GoogleSearchConsole

  gsc = GoogleSearchConsole()

  # Submit/refresh sitemap
  gsc.submit_sitemap("https://numi.so/", "https://numi.so/sitemap.xml")

  # Check if a URL is indexed
  status = gsc.inspect_url("https://numi.so/", "https://numi.so/blog/my-post")

  # Request Google to crawl/index a URL immediately
  result = gsc.request_indexing("https://numi.so/blog/my-post")

  # List all registered sitemaps
  sitemaps = gsc.list_sitemaps("https://numi.so/")
"""

import json
import os
from typing import Optional
from urllib.parse import quote

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

# OAuth scopes required
_SCOPES_WEBMASTERS = ["https://www.googleapis.com/auth/webmasters"]
_SCOPES_INDEXING = ["https://www.googleapis.com/auth/indexing"]
_SCOPES_ALL = _SCOPES_WEBMASTERS + _SCOPES_INDEXING

# API base URLs
_GSC_BASE = "https://searchconsole.googleapis.com"
_INDEXING_BASE = "https://indexing.googleapis.com/v3"


def _load_credentials(scopes: list[str]) -> service_account.Credentials:
    """Load service account credentials from GOOGLE_SERVICE_ACCOUNT_JSON env var."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not raw:
        raise EnvironmentError(
            "GOOGLE_SERVICE_ACCOUNT_JSON is not set. "
            "Add the service account JSON contents to your .env file."
        )
    try:
        info = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON: {e}") from e

    return service_account.Credentials.from_service_account_info(info, scopes=scopes)


class GoogleSearchConsole:
    """
    Client for Google Search Console API and Google Indexing API.

    Instantiate once; the session handles token refresh automatically.
    """

    def __init__(self, default_site_url: Optional[str] = None):
        """
        Args:
            default_site_url: The Search Console property URL (e.g. "https://numi.so/").
                              Can be overridden per-call. Must match exactly how the
                              property is registered in Search Console.
        """
        creds = _load_credentials(_SCOPES_ALL)
        self._session = AuthorizedSession(creds)
        self.default_site_url = default_site_url or os.environ.get(
            "GOOGLE_SEARCH_CONSOLE_SITE", "https://numi.so/"
        )

    def _site(self, site_url: Optional[str]) -> str:
        url = site_url or self.default_site_url
        if not url:
            raise ValueError("site_url is required")
        # Domain properties (sc-domain:example.com) must NOT have a trailing slash.
        # URL-prefix properties (https://example.com/) must have one.
        if url.startswith("sc-domain:"):
            return url.rstrip("/")
        return url.rstrip("/") + "/"

    # ------------------------------------------------------------------ #
    # Sitemaps                                                              #
    # ------------------------------------------------------------------ #

    def list_sitemaps(self, site_url: Optional[str] = None) -> list[dict]:
        """Return all sitemaps registered for the property."""
        site = self._site(site_url)
        encoded_site = quote(site, safe="")
        url = f"{_GSC_BASE}/webmasters/v3/sites/{encoded_site}/sitemaps"
        resp = self._session.get(url)
        resp.raise_for_status()
        return resp.json().get("sitemap", [])

    def submit_sitemap(
        self, sitemap_url: str, site_url: Optional[str] = None
    ) -> dict:
        """
        Submit or refresh a sitemap. Call this whenever new content is published.

        Args:
            sitemap_url: Full URL of the sitemap (e.g. "https://numi.so/sitemap.xml").
            site_url:    Search Console property URL. Defaults to GOOGLE_SEARCH_CONSOLE_SITE.

        Returns:
            Empty dict on success (Google returns 204).
        """
        site = self._site(site_url)
        encoded_site = quote(site, safe="")
        encoded_sitemap = quote(sitemap_url, safe="")
        url = f"{_GSC_BASE}/webmasters/v3/sites/{encoded_site}/sitemaps/{encoded_sitemap}"
        resp = self._session.put(url)
        resp.raise_for_status()
        return {"status": "submitted", "sitemap_url": sitemap_url}

    def delete_sitemap(
        self, sitemap_url: str, site_url: Optional[str] = None
    ) -> dict:
        """Remove a sitemap from Search Console."""
        site = self._site(site_url)
        encoded_site = quote(site, safe="")
        encoded_sitemap = quote(sitemap_url, safe="")
        url = f"{_GSC_BASE}/webmasters/v3/sites/{encoded_site}/sitemaps/{encoded_sitemap}"
        resp = self._session.delete(url)
        resp.raise_for_status()
        return {"status": "deleted", "sitemap_url": sitemap_url}

    # ------------------------------------------------------------------ #
    # URL Inspection                                                        #
    # ------------------------------------------------------------------ #

    def inspect_url(
        self, page_url: str, site_url: Optional[str] = None
    ) -> dict:
        """
        Inspect a URL's indexing status in Search Console.

        Returns a dict with keys including:
          - indexStatusResult.coverageState  ("Submitted and indexed" | "URL is not on Google" | ...)
          - indexStatusResult.lastCrawlTime
          - indexStatusResult.googleCanonical
          - indexStatusResult.indexingState

        Args:
            page_url: The specific page URL to inspect.
            site_url: The Search Console property. Defaults to GOOGLE_SEARCH_CONSOLE_SITE.
        """
        site = self._site(site_url)
        url = f"{_GSC_BASE}/v1/urlInspection/index:inspect"
        payload = {
            "inspectionUrl": page_url,
            "siteUrl": site,
        }
        resp = self._session.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        result = data.get("inspectionResult", {})
        index_result = result.get("indexStatusResult", {})
        return {
            "url": page_url,
            "coverage_state": index_result.get("coverageState"),
            "indexing_state": index_result.get("indexingState"),
            "last_crawl_time": index_result.get("lastCrawlTime"),
            "google_canonical": index_result.get("googleCanonical"),
            "user_canonical": index_result.get("userCanonical"),
            "robots_txt_state": index_result.get("robotsTxtState"),
            "raw": data,
        }

    # ------------------------------------------------------------------ #
    # Google Indexing API                                                   #
    # ------------------------------------------------------------------ #

    def request_indexing(self, page_url: str, action: str = "URL_UPDATED") -> dict:
        """
        Notify Google that a URL was published or updated. Triggers near-immediate crawl.

        Note: Requires the service account to have Owner permission in Search Console,
        and the property must be verified. Rate limit: ~200 requests/day per property.

        Args:
            page_url: The URL to index (must be in a verified Search Console property).
            action:   "URL_UPDATED" (publish/update) or "URL_DELETED" (remove from index).

        Returns:
            dict with urlNotificationMetadata including latestUpdate.
        """
        url = f"{_INDEXING_BASE}/urlNotifications:publish"
        payload = {
            "url": page_url,
            "type": action,
        }
        resp = self._session.post(url, json=payload)
        resp.raise_for_status()
        return resp.json()

    def request_indexing_batch(self, page_urls: list[str]) -> list[dict]:
        """
        Submit multiple URLs for indexing. Calls request_indexing() for each.

        Args:
            page_urls: List of fully-qualified URLs to index.

        Returns:
            List of results, one per URL. Errors are captured per-URL (not raised).
        """
        results = []
        for page_url in page_urls:
            try:
                result = self.request_indexing(page_url)
                results.append({"url": page_url, "success": True, "data": result})
            except Exception as e:
                results.append({"url": page_url, "success": False, "error": str(e)})
        return results

    # ------------------------------------------------------------------ #
    # Performance / Search Analytics (bonus)                               #
    # ------------------------------------------------------------------ #

    def get_search_analytics(
        self,
        start_date: str,
        end_date: str,
        dimensions: Optional[list[str]] = None,
        row_limit: int = 25,
        site_url: Optional[str] = None,
    ) -> list[dict]:
        """
        Fetch click/impression data from Search Console.

        Args:
            start_date:  ISO date string e.g. "2026-03-01"
            end_date:    ISO date string e.g. "2026-03-31"
            dimensions:  List from ["query", "page", "country", "device"]. Default: ["query"].
            row_limit:   Max rows to return (max 25000).

        Returns:
            List of row dicts with keys: keys, clicks, impressions, ctr, position.
        """
        site = self._site(site_url)
        encoded_site = quote(site, safe="")
        url = f"{_GSC_BASE}/webmasters/v3/sites/{encoded_site}/searchAnalytics/query"
        payload = {
            "startDate": start_date,
            "endDate": end_date,
            "dimensions": dimensions or ["query"],
            "rowLimit": row_limit,
        }
        resp = self._session.post(url, json=payload)
        resp.raise_for_status()
        return resp.json().get("rows", [])
