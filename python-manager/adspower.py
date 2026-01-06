"""
AdsPower API client for browser profile management
"""
import os
import logging
import time
from typing import Optional, List, Dict, Any
import requests

logger = logging.getLogger("adspower")


class AdsPowerClient:
    def __init__(self, api_url: str, api_key: str):
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.session = requests.Session()
        self._last_request_time = 0
        self._min_request_interval = 1.2  # 1.2s between requests to avoid rate limit

    def _request(self, method: str, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Make API request to AdsPower"""
        # Rate limiting
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_request_interval:
            time.sleep(self._min_request_interval - elapsed)
        self._last_request_time = time.time()
        
        url = f"{self.api_url}{endpoint}"
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {self.api_key}"
        
        try:
            resp = self.session.request(method, url, headers=headers, timeout=10, **kwargs)
            resp.raise_for_status()
            data = resp.json()
            if data.get("code") != 0:
                logger.error(f"AdsPower API error: {data}")
            return data
        except Exception as e:
            logger.error(f"AdsPower request failed: {e}")
            return {"code": -1, "msg": str(e)}

    def list_profiles(self, page: int = 1, page_size: int = 100) -> List[Dict[str, Any]]:
        """Get list of ALL browser profiles (handles pagination automatically)"""
        all_profiles = []
        current_page = page
        
        while True:
            data = self._request("GET", "/api/v1/user/list", params={
                "page": current_page,
                "page_size": page_size
            })
            if data.get("code") != 0:
                logger.warning(f"Failed to fetch page {current_page}: {data.get('msg')}")
                break
            
            page_data = data.get("data", {})
            profiles = page_data.get("list", [])
            
            logger.info(f"Page {current_page}: got {len(profiles)} profiles")
            
            # Stop if no profiles returned
            if not profiles:
                break
            
            all_profiles.extend(profiles)
            
            # Stop if we got less than page_size (last page)
            if len(profiles) < page_size:
                break
            
            current_page += 1
        
        logger.info(f"Retrieved total {len(all_profiles)} profiles from AdsPower")
        return all_profiles

    def get_profile(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Get single profile info"""
        data = self._request("GET", "/api/v1/user/detail", params={"user_id": user_id})
        if data.get("code") == 0:
            return data.get("data")
        return None

    def start_profile(self, user_id: str, open_tabs: int = 0) -> Optional[Dict[str, Any]]:
        """
        Open browser profile
        Returns: {"ws": {"selenium": "...", "puppeteer": "..."}, "debug_port": "...", "webdriver": "..."}
        """
        data = self._request("GET", "/api/v1/browser/start", params={
            "user_id": user_id,
            "open_tabs": open_tabs  # 0 = no tabs
        })
        if data.get("code") == 0:
            return data.get("data")
        return None

    def stop_profile(self, user_id: str) -> bool:
        """Close browser profile"""
        data = self._request("GET", "/api/v1/browser/stop", params={"user_id": user_id})
        return data.get("code") == 0

    def check_profile_status(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Check if profile is running"""
        data = self._request("GET", "/api/v1/browser/active", params={"user_id": user_id})
        if data.get("code") == 0:
            return data.get("data")
        return None

    def create_profile(self, name: str, group_id: Optional[str] = None, **kwargs) -> Optional[str]:
        """
        Create new profile
        Returns: user_id
        """
        payload = {"name": name}
        if group_id:
            payload["group_id"] = group_id
        payload.update(kwargs)
        
        data = self._request("POST", "/api/v1/user/create", json=payload)
        if data.get("code") == 0:
            return data.get("data", {}).get("id")
        return None

    def update_profile(self, user_id: str, **kwargs) -> bool:
        """Update profile settings"""
        payload = {"user_id": user_id}
        payload.update(kwargs)
        data = self._request("POST", "/api/v1/user/update", json=payload)
        return data.get("code") == 0
