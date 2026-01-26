"""
AdsPower API client for browser profile management
"""
import os
import logging
import time
from contextlib import suppress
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
        
        # Caching for UI responsiveness
        self._profiles_cache: List[Dict[str, Any]] = []
        self._profiles_cache_time: float = 0
        self._profiles_cache_ttl: float = 30  # Cache TTL in seconds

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

    def list_profiles(self, page: int = 1, page_size: int = 100, use_cache: bool = True) -> List[Dict[str, Any]]:
        """Get list of ALL browser profiles (handles pagination automatically)
        
        Args:
            use_cache: If True, return cached profiles if still valid (for UI responsiveness)
        """
        # Return cached data if valid and use_cache enabled
        if use_cache and self._profiles_cache:
            cache_age = time.time() - self._profiles_cache_time
            if cache_age < self._profiles_cache_ttl:
                logger.debug(f"Returning cached profiles ({len(self._profiles_cache)} items, {cache_age:.1f}s old)")
                return self._profiles_cache
        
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
        
        # Update cache
        self._profiles_cache = all_profiles
        self._profiles_cache_time = time.time()
        
        return all_profiles
    
    def invalidate_cache(self) -> None:
        """Invalidate profiles cache (call after profile changes)"""
        self._profiles_cache = []
        self._profiles_cache_time = 0

    def get_profile(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Get single profile info"""
        data = self._request("GET", "/api/v1/user/detail", params={"user_id": user_id})
        if data.get("code") == 0:
            return data.get("data")
        return None

    def start_profile(self, user_id: str, open_tabs: int = 0, visible: bool = True, retry_with_random_proxy: bool = True) -> Optional[Dict[str, Any]]:
        """
        Open browser profile
        Returns: {"ws": {"selenium": "...", "puppeteer": "..."}, "debug_port": "...", "webdriver": "..."}
        
        Args:
            retry_with_random_proxy: If True and start fails due to proxy, try changing to random proxy
        """
        data = self._request("GET", "/api/v1/browser/start", params={
            "user_id": user_id,
            "open_tabs": open_tabs,  # 0 = no tabs
            "headless": 0 if visible else 1  # 0 = show window, 1 = headless
        })
        
        if data.get("code") == 0:
            return data.get("data")
        
        # Якщо помилка і retry_with_random_proxy=True, спробувати змінити проксі
        if retry_with_random_proxy and data.get("code") == -1:
            error_msg = data.get("msg", "").lower()
            if "proxy" in error_msg or "timeout" in error_msg or "not open" in error_msg:
                logger.warning(f"AdsPower proxy error for {user_id}: {data.get('msg')}, changing to random proxy...")
                
                if self._change_to_random_proxy(user_id):
                    logger.info(f"Changed proxy for {user_id}, retrying start...")
                    import time
                    time.sleep(2)  # Wait for profile update
                    # Retry without further proxy changes
                    return self.start_profile(user_id, open_tabs, visible, retry_with_random_proxy=False)
        
        return None

    def start_profile_v2(self, profile_id: str, launch_args: Optional[List[str]] = None, open_tabs: int = 1, visible: bool = True) -> Optional[Dict[str, Any]]:
        """
        Open browser profile via API v2 with optional Chrome launch args (e.g. --load-extension=<path>)
        """
        payload: Dict[str, Any] = {"profile_id": profile_id, "headless": 0 if visible else 1}
        if open_tabs is not None:
            payload["open_tabs"] = open_tabs
        if launch_args:
            payload["launch_args"] = launch_args

        data = self._request("POST", "/api/v2/browser-profile/start", json=payload)
        if data.get("code") == 0:
            return data.get("data")
        logger.debug(f"API v2 start failed: {data}")
        return None

    def _change_to_random_proxy(self, user_id: str) -> bool:
        """
        Change proxy to random server for profile.
        
        Returns:
            True if proxy changed successfully
        """
        try:
            # Всі 300+ проксі з файлу proxi (формат: http://user:pass@host:port)
            free_proxies = [
                "http://316TH4F2:O5XX9KEB@91.211.33.145:45784", "http://316TH4F2:O5XX9KEB@91.211.32.39:46260",
                "http://316TH4F2:O5XX9KEB@82.29.111.253:48026", "http://316TH4F2:O5XX9KEB@91.211.33.99:45682",
                "http://316TH4F2:O5XX9KEB@5.253.67.249:47068", "http://316TH4F2:O5XX9KEB@91.211.34.141:46326",
                "http://316TH4F2:O5XX9KEB@91.211.32.248:45452", "http://316TH4F2:O5XX9KEB@213.145.72.88:46190",
                "http://316TH4F2:O5XX9KEB@91.211.33.108:45704", "http://316TH4F2:O5XX9KEB@82.29.110.205:47422",
                "http://316TH4F2:O5XX9KEB@45.65.118.99:45196", "http://316TH4F2:O5XX9KEB@91.211.33.224:46028",
                "http://316TH4F2:O5XX9KEB@213.145.76.166:47362", "http://316TH4F2:O5XX9KEB@45.65.118.40:45078",
                "http://316TH4F2:O5XX9KEB@91.211.32.49:45056", "http://316TH4F2:O5XX9KEB@82.29.111.198:47916",
                "http://316TH4F2:O5XX9KEB@82.29.111.113:47746", "http://316TH4F2:O5XX9KEB@91.211.35.141:46860",
                "http://316TH4F2:O5XX9KEB@91.211.32.119:45172", "http://316TH4F2:O5XX9KEB@5.253.67.223:47016",
                "http://316TH4F2:O5XX9KEB@91.211.32.78:47246", "http://316TH4F2:O5XX9KEB@91.211.34.111:46188",
                "http://316TH4F2:O5XX9KEB@91.211.34.252:46560", "http://316TH4F2:O5XX9KEB@213.145.77.249:48036",
                "http://316TH4F2:O5XX9KEB@91.211.32.238:45432", "http://316TH4F2:O5XX9KEB@91.211.33.166:45828",
                "http://316TH4F2:O5XX9KEB@91.211.35.182:46872", "http://316TH4F2:O5XX9KEB@91.211.35.46:46662",
                "http://316TH4F2:O5XX9KEB@91.211.33.94:45672", "http://316TH4F2:O5XX9KEB@31.57.44.101:46204",
                "http://316TH4F2:O5XX9KEB@91.211.33.231:45948", "http://316TH4F2:O5XX9KEB@91.211.32.42:47324",
                "http://316TH4F2:O5XX9KEB@91.211.35.22:46610", "http://316TH4F2:O5XX9KEB@91.211.32.61:46640",
                "http://316TH4F2:O5XX9KEB@91.211.34.101:46240", "http://316TH4F2:O5XX9KEB@91.211.32.10:45318",
                "http://316TH4F2:O5XX9KEB@5.253.67.197:46964", "http://316TH4F2:O5XX9KEB@91.211.34.41:46116",
                "http://316TH4F2:O5XX9KEB@45.65.118.205:45408", "http://316TH4F2:O5XX9KEB@146.103.9.169:46844",
                "http://316TH4F2:O5XX9KEB@178.208.178.102:52922", "http://316TH4F2:O5XX9KEB@91.211.33.28:45526",
                "http://316TH4F2:O5XX9KEB@146.103.9.3:46512", "http://316TH4F2:O5XX9KEB@91.211.33.204:45904",
                "http://316TH4F2:O5XX9KEB@82.29.110.44:47100", "http://316TH4F2:O5XX9KEB@91.211.34.156:46358",
                "http://316TH4F2:O5XX9KEB@91.211.34.124:46290", "http://316TH4F2:O5XX9KEB@91.211.35.6:46578",
                "http://316TH4F2:O5XX9KEB@91.211.33.210:45916", "http://316TH4F2:O5XX9KEB@91.211.35.111:46800",
                "http://316TH4F2:O5XX9KEB@141.11.162.129:47266", "http://316TH4F2:O5XX9KEB@141.11.163.137:47788",
                "http://316TH4F2:O5XX9KEB@141.11.168.113:57533", "http://316TH4F2:O5XX9KEB@141.11.169.218:58610",
                "http://316TH4F2:O5XX9KEB@141.11.170.182:56216", "http://316TH4F2:O5XX9KEB@141.11.171.191:57005",
                "http://316TH4F2:O5XX9KEB@141.11.206.188:45368", "http://316TH4F2:O5XX9KEB@141.11.207.43:45584",
                "http://316TH4F2:O5XX9KEB@141.11.54.115:48246", "http://316TH4F2:O5XX9KEB@141.11.55.121:48764",
                "http://316TH4F2:O5XX9KEB@146.103.8.72:46144", "http://316TH4F2:O5XX9KEB@146.103.9.4:46514",
                "http://316TH4F2:O5XX9KEB@154.16.18.102:52160", "http://316TH4F2:O5XX9KEB@154.16.76.165:51587",
                "http://316TH4F2:O5XX9KEB@178.208.178.80:52856", "http://316TH4F2:O5XX9KEB@178.208.179.98:53672",
                "http://316TH4F2:O5XX9KEB@193.7.203.90:45172", "http://316TH4F2:O5XX9KEB@194.59.9.254:46014",
                "http://316TH4F2:O5XX9KEB@213.145.72.190:46394", "http://316TH4F2:O5XX9KEB@213.145.73.109:46740",
                "http://316TH4F2:O5XX9KEB@213.145.76.33:47096", "http://316TH4F2:O5XX9KEB@213.145.77.184:47906",
                "http://316TH4F2:O5XX9KEB@213.145.78.48:48142", "http://316TH4F2:O5XX9KEB@213.145.79.98:48750",
                "http://316TH4F2:O5XX9KEB@31.57.44.89:46180", "http://316TH4F2:O5XX9KEB@31.57.45.201:46910",
                "http://316TH4F2:O5XX9KEB@45.158.60.178:45852", "http://316TH4F2:O5XX9KEB@45.158.61.230:46464",
                "http://316TH4F2:O5XX9KEB@45.65.118.144:45286", "http://316TH4F2:O5XX9KEB@5.253.66.13:46088",
                "http://316TH4F2:O5XX9KEB@5.253.67.174:46918", "http://316TH4F2:O5XX9KEB@82.29.110.181:47374",
                "http://316TH4F2:O5XX9KEB@82.29.111.69:47658", "http://316TH4F2:O5XX9KEB@88.216.182.108:54470",
                "http://316TH4F2:O5XX9KEB@88.216.183.2:54914", "http://316TH4F2:O5XX9KEB@89.213.118.103:45198",
                "http://316TH4F2:O5XX9KEB@89.213.119.136:45770", "http://316TH4F2:O5XX9KEB@91.211.32.8:45240",
                "http://316TH4F2:O5XX9KEB@91.211.33.44:45562", "http://316TH4F2:O5XX9KEB@91.211.34.117:46276",
                "http://316TH4F2:O5XX9KEB@91.211.35.14:46594", "http://316TH4F2:O5XX9KEB@93.123.100.37:46580",
                "http://316TH4F2:O5XX9KEB@93.123.101.161:47396", "http://316TH4F2:O5XX9KEB@91.211.33.47:45572",
                "http://316TH4F2:O5XX9KEB@88.216.182.248:54890", "http://316TH4F2:O5XX9KEB@91.211.34.254:46490",
                "http://316TH4F2:O5XX9KEB@91.211.32.73:45066", "http://316TH4F2:O5XX9KEB@194.59.9.216:45938",
                "http://316TH4F2:O5XX9KEB@91.211.34.65:46164", "http://316TH4F2:O5XX9KEB@91.211.33.172:45840",
                "http://316TH4F2:O5XX9KEB@91.211.34.183:46340", "http://316TH4F2:O5XX9KEB@91.211.34.27:46086",
                "http://316TH4F2:O5XX9KEB@91.211.35.97:46768", "http://316TH4F2:O5XX9KEB@82.29.111.215:47950",
                "http://316TH4F2:O5XX9KEB@91.211.32.85:52505", "http://316TH4F2:O5XX9KEB@194.59.9.218:45942",
                "http://316TH4F2:O5XX9KEB@194.59.9.158:45822", "http://316TH4F2:O5XX9KEB@91.211.34.193:46436",
                "http://316TH4F2:O5XX9KEB@91.211.35.174:46930", "http://316TH4F2:O5XX9KEB@91.211.34.147:46264",
                "http://316TH4F2:O5XX9KEB@91.211.32.252:45462", "http://316TH4F2:O5XX9KEB@91.211.33.214:45926",
                "http://316TH4F2:O5XX9KEB@141.11.169.183:58505", "http://316TH4F2:O5XX9KEB@91.211.33.60:45596",
                "http://316TH4F2:O5XX9KEB@91.211.35.154:46888", "http://316TH4F2:O5XX9KEB@213.145.77.12:47562",
                "http://316TH4F2:O5XX9KEB@31.57.45.154:46816", "http://316TH4F2:O5XX9KEB@91.211.35.147:46874",
                "http://316TH4F2:O5XX9KEB@141.11.54.81:48178", "http://316TH4F2:O5XX9KEB@31.57.44.75:46152",
                "http://316TH4F2:O5XX9KEB@213.145.79.3:48560", "http://316TH4F2:O5XX9KEB@146.103.8.112:46224",
                "http://316TH4F2:O5XX9KEB@91.211.33.202:45900", "http://316TH4F2:O5XX9KEB@91.211.35.161:46902",
                "http://316TH4F2:O5XX9KEB@82.29.110.107:47226", "http://316TH4F2:O5XX9KEB@91.211.35.102:46780",
                "http://316TH4F2:O5XX9KEB@91.211.32.201:45378", "http://316TH4F2:O5XX9KEB@91.211.33.252:45994",
                "http://316TH4F2:O5XX9KEB@91.211.32.210:45368", "http://316TH4F2:O5XX9KEB@91.211.34.178:46404",
                "http://316TH4F2:O5XX9KEB@91.211.34.187:46424", "http://316TH4F2:O5XX9KEB@141.11.169.8:57980",
                "http://316TH4F2:O5XX9KEB@91.211.33.85:45650", "http://316TH4F2:O5XX9KEB@91.211.32.173:45290",
                "http://316TH4F2:O5XX9KEB@91.211.35.114:46806", "http://316TH4F2:O5XX9KEB@31.57.44.226:46454",
                "http://316TH4F2:O5XX9KEB@91.211.32.239:45434", "http://316TH4F2:O5XX9KEB@91.211.35.48:46666",
                "http://316TH4F2:O5XX9KEB@91.211.33.3:45476", "http://316TH4F2:O5XX9KEB@91.211.35.108:46718",
                "http://316TH4F2:O5XX9KEB@91.211.32.18:47552", "http://316TH4F2:O5XX9KEB@91.211.32.66:46792",
                "http://316TH4F2:O5XX9KEB@91.211.33.161:45818", "http://316TH4F2:O5XX9KEB@91.211.34.184:46342",
                "http://316TH4F2:O5XX9KEB@91.211.32.225:45406", "http://316TH4F2:O5XX9KEB@91.211.35.89:46752",
                "http://316TH4F2:O5XX9KEB@45.158.61.238:46480", "http://316TH4F2:O5XX9KEB@91.211.35.90:46754",
                "http://316TH4F2:O5XX9KEB@82.29.111.3:47526", "http://316TH4F2:O5XX9KEB@141.11.55.215:48952",
                "http://QUOA8UU5:MCH59KAQ@141.11.162.144:47296", "http://QUOA8UU5:MCH59KAQ@141.11.163.216:47946",
                "http://QUOA8UU5:MCH59KAQ@141.11.168.56:57362", "http://QUOA8UU5:MCH59KAQ@141.11.169.17:58007",
                "http://QUOA8UU5:MCH59KAQ@141.11.170.8:55694", "http://QUOA8UU5:MCH59KAQ@141.11.171.123:56801",
                "http://QUOA8UU5:MCH59KAQ@141.11.206.226:45444", "http://QUOA8UU5:MCH59KAQ@141.11.207.135:45768",
                "http://QUOA8UU5:MCH59KAQ@141.11.54.174:48364", "http://QUOA8UU5:MCH59KAQ@141.11.55.62:48646",
                "http://QUOA8UU5:MCH59KAQ@146.103.8.146:46292", "http://QUOA8UU5:MCH59KAQ@146.103.9.24:46554",
                "http://QUOA8UU5:MCH59KAQ@154.16.18.82:52100", "http://QUOA8UU5:MCH59KAQ@154.16.76.242:51818",
                "http://QUOA8UU5:MCH59KAQ@178.208.178.241:53339", "http://QUOA8UU5:MCH59KAQ@178.208.179.17:53429",
                "http://QUOA8UU5:MCH59KAQ@193.7.203.47:45086", "http://QUOA8UU5:MCH59KAQ@194.59.9.209:45924",
                "http://QUOA8UU5:MCH59KAQ@213.145.72.48:46110", "http://QUOA8UU5:MCH59KAQ@213.145.73.64:46650",
                "http://QUOA8UU5:MCH59KAQ@213.145.76.100:47230", "http://QUOA8UU5:MCH59KAQ@213.145.77.71:47680",
                "http://QUOA8UU5:MCH59KAQ@213.145.78.76:48198", "http://QUOA8UU5:MCH59KAQ@213.145.79.49:48652",
                "http://QUOA8UU5:MCH59KAQ@31.57.44.194:46390", "http://QUOA8UU5:MCH59KAQ@31.57.45.243:46994",
                "http://QUOA8UU5:MCH59KAQ@45.158.60.63:45622", "http://QUOA8UU5:MCH59KAQ@45.158.61.52:46108",
                "http://QUOA8UU5:MCH59KAQ@45.65.118.11:45020", "http://QUOA8UU5:MCH59KAQ@5.253.66.16:46094",
                "http://QUOA8UU5:MCH59KAQ@5.253.67.22:46612", "http://QUOA8UU5:MCH59KAQ@82.29.110.138:47288",
                "http://QUOA8UU5:MCH59KAQ@82.29.111.60:47640", "http://QUOA8UU5:MCH59KAQ@88.216.182.167:54647",
                "http://QUOA8UU5:MCH59KAQ@88.216.183.235:55613", "http://QUOA8UU5:MCH59KAQ@89.213.119.28:45554",
                "http://QUOA8UU5:MCH59KAQ@91.211.32.240:45436", "http://QUOA8UU5:MCH59KAQ@91.211.33.110:45708",
                "http://QUOA8UU5:MCH59KAQ@91.211.34.92:46222", "http://QUOA8UU5:MCH59KAQ@91.211.35.143:46864",
                "http://QUOA8UU5:MCH59KAQ@93.123.100.60:46626", "http://QUOA8UU5:MCH59KAQ@93.123.101.96:47266",
                "http://QUOA8UU5:MCH59KAQ@91.211.35.217:46946", "http://QUOA8UU5:MCH59KAQ@91.211.34.182:46338",
                "http://QUOA8UU5:MCH59KAQ@91.211.32.91:45082", "http://QUOA8UU5:MCH59KAQ@141.11.54.20:48056",
                "http://QUOA8UU5:MCH59KAQ@82.29.111.247:48014", "http://QUOA8UU5:MCH59KAQ@45.65.118.47:45092",
                "http://QUOA8UU5:MCH59KAQ@178.208.178.238:53330", "http://QUOA8UU5:MCH59KAQ@146.103.9.22:46550",
                "http://QUOA8UU5:MCH59KAQ@31.57.44.68:46138", "http://QUOA8UU5:MCH59KAQ@91.211.35.234:47056",
                "http://QUOA8UU5:MCH59KAQ@91.211.33.87:45654", "http://QUOA8UU5:MCH59KAQ@91.211.35.96:46766",
                "http://QUOA8UU5:MCH59KAQ@91.211.33.164:45824", "http://QUOA8UU5:MCH59KAQ@91.211.33.27:45524",
                "http://QUOA8UU5:MCH59KAQ@178.208.178.17:52667", "http://QUOA8UU5:MCH59KAQ@45.158.60.129:45754",
                "http://QUOA8UU5:MCH59KAQ@91.211.35.55:46680", "http://QUOA8UU5:MCH59KAQ@82.29.110.59:47130",
                "http://QUOA8UU5:MCH59KAQ@154.16.76.68:51296", "http://QUOA8UU5:MCH59KAQ@91.211.35.70:46712",
                "http://QUOA8UU5:MCH59KAQ@91.211.34.185:46420", "http://QUOA8UU5:MCH59KAQ@154.16.76.136:51500",
                "http://QUOA8UU5:MCH59KAQ@91.211.35.168:46916", "http://QUOA8UU5:MCH59KAQ@91.211.35.183:46950",
                "http://QUOA8UU5:MCH59KAQ@88.216.182.241:54869", "http://QUOA8UU5:MCH59KAQ@146.103.9.148:46802",
                "http://QUOA8UU5:MCH59KAQ@91.211.32.134:45204", "http://QUOA8UU5:MCH59KAQ@178.208.179.115:53723",
                "http://QUOA8UU5:MCH59KAQ@91.211.33.137:45766", "http://QUOA8UU5:MCH59KAQ@146.103.8.229:46458",
                "http://QUOA8UU5:MCH59KAQ@91.211.34.202:46454", "http://QUOA8UU5:MCH59KAQ@91.211.34.173:46392",
                "http://QUOA8UU5:MCH59KAQ@91.211.32.149:45238", "http://QUOA8UU5:MCH59KAQ@91.211.32.168:45276",
                "http://QUOA8UU5:MCH59KAQ@91.211.34.177:46402", "http://QUOA8UU5:MCH59KAQ@91.211.33.226:46032",
                "http://QUOA8UU5:MCH59KAQ@91.211.33.29:45528", "http://QUOA8UU5:MCH59KAQ@91.211.34.62:46158",
                "http://QUOA8UU5:MCH59KAQ@91.211.32.166:45274", "http://QUOA8UU5:MCH59KAQ@91.211.35.179:46940",
                "http://QUOA8UU5:MCH59KAQ@45.65.118.204:45406", "http://QUOA8UU5:MCH59KAQ@91.211.33.142:45778",
                "http://QUOA8UU5:MCH59KAQ@141.11.171.163:56921", "http://QUOA8UU5:MCH59KAQ@91.211.32.212:45372",
                "http://QUOA8UU5:MCH59KAQ@141.11.206.147:45286", "http://QUOA8UU5:MCH59KAQ@91.211.32.72:45064",
                "http://QUOA8UU5:MCH59KAQ@91.211.35.10:46586", "http://QUOA8UU5:MCH59KAQ@93.123.100.22:46550",
                "http://QUOA8UU5:MCH59KAQ@91.211.35.110:46722", "http://QUOA8UU5:MCH59KAQ@213.145.78.187:48420",
                "http://QUOA8UU5:MCH59KAQ@91.211.33.246:45978", "http://QUOA8UU5:MCH59KAQ@45.158.60.231:45958",
                "http://QUOA8UU5:MCH59KAQ@91.211.33.30:45530", "http://QUOA8UU5:MCH59KAQ@213.145.76.67:47164",
                "http://QUOA8UU5:MCH59KAQ@91.211.35.41:46652", "http://QUOA8UU5:MCH59KAQ@146.103.9.34:46574",
                "http://QUOA8UU5:MCH59KAQ@91.211.32.174:45292", "http://QUOA8UU5:MCH59KAQ@91.211.35.186:46956",
                "http://316TH4F2:O5XX9KEB@91.211.32.177:45298", "http://316TH4F2:O5XX9KEB@91.211.34.73:46182",
                "http://316TH4F2:O5XX9KEB@91.211.34.181:46410", "http://316TH4F2:O5XX9KEB@31.57.44.190:46382",
                "http://316TH4F2:O5XX9KEB@91.211.32.208:45364", "http://316TH4F2:O5XX9KEB@91.211.35.33:46634",
                "http://316TH4F2:O5XX9KEB@91.211.34.196:46442", "http://316TH4F2:O5XX9KEB@91.211.33.215:45928",
                "http://316TH4F2:O5XX9KEB@91.211.35.126:46828", "http://316TH4F2:O5XX9KEB@91.211.34.209:46468",
                "http://316TH4F2:O5XX9KEB@91.211.32.62:46698", "http://316TH4F2:O5XX9KEB@91.211.34.7:46046",
                "http://316TH4F2:O5XX9KEB@213.145.72.236:46486", "http://316TH4F2:O5XX9KEB@91.211.35.204:46992",
                "http://316TH4F2:O5XX9KEB@213.145.76.150:47330", "http://316TH4F2:O5XX9KEB@91.211.32.247:45450",
                "http://316TH4F2:O5XX9KEB@91.211.34.188:46426", "http://316TH4F2:O5XX9KEB@91.211.33.120:45728",
                "http://316TH4F2:O5XX9KEB@31.57.44.164:46330", "http://316TH4F2:O5XX9KEB@213.145.76.18:47066",
                "http://316TH4F2:O5XX9KEB@88.216.182.112:54482", "http://316TH4F2:O5XX9KEB@91.211.32.32:46008",
                "http://316TH4F2:O5XX9KEB@91.211.32.129:45196", "http://316TH4F2:O5XX9KEB@91.211.33.107:45700",
                "http://316TH4F2:O5XX9KEB@91.211.33.76:45632", "http://316TH4F2:O5XX9KEB@91.211.33.71:45622",
                "http://316TH4F2:O5XX9KEB@91.211.33.48:45574", "http://316TH4F2:O5XX9KEB@91.211.33.56:45588",
                "http://316TH4F2:O5XX9KEB@82.29.111.238:47996", "http://316TH4F2:O5XX9KEB@91.211.33.179:45860",
                "http://316TH4F2:O5XX9KEB@91.211.32.236:45428", "http://316TH4F2:O5XX9KEB@91.211.33.139:45770",
                "http://316TH4F2:O5XX9KEB@146.103.8.15:46030", "http://316TH4F2:O5XX9KEB@91.211.34.88:46214",
                "http://316TH4F2:O5XX9KEB@91.211.34.190:46430", "http://316TH4F2:O5XX9KEB@91.211.35.39:46648",
                "http://316TH4F2:O5XX9KEB@82.29.110.139:47290", "http://316TH4F2:O5XX9KEB@91.211.35.227:47042",
                "http://316TH4F2:O5XX9KEB@91.211.34.74:46110", "http://316TH4F2:O5XX9KEB@91.211.34.36:46106",
                "http://316TH4F2:O5XX9KEB@91.211.32.192:45334", "http://316TH4F2:O5XX9KEB@91.211.33.11:45492",
                "http://316TH4F2:O5XX9KEB@91.211.32.68:46868", "http://316TH4F2:O5XX9KEB@91.211.34.6:46044",
                "http://316TH4F2:O5XX9KEB@91.211.32.170:45280", "http://316TH4F2:O5XX9KEB@5.253.66.104:46270",
                "http://316TH4F2:O5XX9KEB@91.211.34.201:46452", "http://316TH4F2:O5XX9KEB@141.11.55.93:48708",
                "http://316TH4F2:O5XX9KEB@213.145.72.6:46026", "http://316TH4F2:O5XX9KEB@91.211.32.69:46926",
            ]
            
            import random
            random_proxy = random.choice(free_proxies)
            
            logger.info(f"🔄 Changing proxy for {user_id} to random...")
            
            # Використати update_profile_proxy
            success = self.update_profile_proxy(user_id, random_proxy)
            
            if success:
                logger.info(f"✓ Proxy changed successfully for {user_id}")
                return True
            else:
                logger.warning(f"✗ Failed to change proxy for {user_id}")
                return False
                
        except Exception as e:
            logger.error(f"Error changing proxy: {e}")
            return False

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

    def get_or_start_profile(self, user_id: str, open_tabs: int = 1, visible: bool = True) -> Optional[Dict[str, Any]]:
        """Return active profile data if running; otherwise start it and return start data."""
        active = self.check_profile_status(user_id)
        if active:
            return active
        return self.start_profile(user_id, open_tabs=open_tabs, visible=visible)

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

    def update_proxy(self, user_id: str, proxy_string: str) -> bool:
        """
        Update proxy for a profile.
        
        Proxy format: type://user:pass@host:port or host:port:user:pass or host:port
        Supported types: http, https, socks5
        
        Examples:
        - socks5://user:pass@1.2.3.4:1080
        - http://user:pass@proxy.com:8080
        - 1.2.3.4:8080:username:password
        - 1.2.3.4:8080
        """
        proxy_string = proxy_string.strip()
        if not proxy_string:
            # Empty = no proxy
            return self.update_profile(user_id, user_proxy_config={"proxy_soft": "no_proxy"})
        
        # Parse proxy string
        proxy_config = self._parse_proxy_string(proxy_string)
        if not proxy_config:
            logger.warning(f"Invalid proxy format: {proxy_string}")
            return False
        
        return self.update_profile(user_id, user_proxy_config=proxy_config)
    
    def _parse_proxy_string(self, proxy_string: str) -> Optional[Dict[str, Any]]:
        """
        Parse various proxy formats into AdsPower proxy config.
        
        Formats supported:
        1. protocol://user:pass@host:port (full URL)
        2. protocol://host:port (URL without auth)
        3. host:port:user:pass (simple format with auth)
        4. host:port (simple format without auth)
        """
        import re
        
        proxy_string = proxy_string.strip()
        
        # Default values
        proxy_type = "http"  # http, https, socks5
        host = ""
        port = ""
        user = ""
        password = ""
        
        # Format 1 & 2: URL format (protocol://...)
        url_match = re.match(
            r'^(https?|socks5)://(?:([^:@]+):([^@]+)@)?([^:]+):(\d+)$',
            proxy_string,
            re.IGNORECASE
        )
        if url_match:
            proxy_type = url_match.group(1).lower()
            if proxy_type == "https":
                proxy_type = "http"  # AdsPower uses "http" for both
            user = url_match.group(2) or ""
            password = url_match.group(3) or ""
            host = url_match.group(4)
            port = url_match.group(5)
        else:
            # Format 3 & 4: Simple format (host:port or host:port:user:pass)
            parts = proxy_string.split(":")
            if len(parts) == 2:
                # host:port
                host, port = parts
            elif len(parts) == 4:
                # host:port:user:pass
                host, port, user, password = parts
            elif len(parts) == 3:
                # Could be host:port:user (incomplete) - treat as invalid
                logger.warning(f"Ambiguous proxy format (3 parts): {proxy_string}")
                return None
            else:
                logger.warning(f"Cannot parse proxy: {proxy_string}")
                return None
        
        # Validate
        if not host or not port:
            return None
        
        try:
            port_int = int(port)
            if port_int < 1 or port_int > 65535:
                return None
        except ValueError:
            return None
        
        # Build AdsPower proxy config
        config: Dict[str, Any] = {
            "proxy_soft": proxy_type if proxy_type == "socks5" else "other",
            "proxy_type": proxy_type,
            "proxy_host": host,
            "proxy_port": port,
        }
        
        if user:
            config["proxy_user"] = user
        if password:
            config["proxy_password"] = password
        
        return config

    def update_profile_proxy(self, user_id: str, proxy_string: str) -> bool:
        """
        Update proxy for a single profile.
        
        Args:
            user_id: The AdsPower profile user_id
            proxy_string: Proxy string (e.g., "socks5://user:pass@ip:port") or empty to clear
        
        Returns:
            True if successful, False otherwise
        """
        try:
            if proxy_string:
                proxy_config = self._parse_proxy_string(proxy_string)
                if not proxy_config:
                    logger.warning(f"Invalid proxy format: {proxy_string}")
                    return False
            else:
                # Clear proxy - set to no_proxy
                proxy_config = {
                    "proxy_soft": "no_proxy"
                }
            
            # Update profile via AdsPower API
            payload = {
                "user_id": user_id,
                "user_proxy_config": proxy_config
            }
            
            response = requests.post(
                f"{self.api_url}/api/v1/user/update",
                json=payload,
                timeout=10
            )
            
            if response.ok:
                data = response.json()
                if data.get("code") == 0:
                    return True
                else:
                    logger.warning(f"API error updating proxy: {data.get('msg')}")
                    return False
            else:
                logger.warning(f"HTTP error updating proxy: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Error updating proxy for {user_id}: {e}")
            return False

    def bulk_update_proxies(self, profiles: List[Dict[str, Any]], proxy_list: List[str], 
                           callback=None) -> Dict[str, Any]:
        """
        Update proxies for multiple profiles.
        Profile N gets proxy from line N (0-indexed).
        
        Args:
            profiles: List of profile dicts with 'user_id' and optionally 'serial_number'
            proxy_list: List of proxy strings (one per line)
            callback: Optional callback(current, total, profile_name, success, message)
        
        Returns:
            {"success": count, "failed": count, "skipped": count, "details": [...]}
        """
        results = {
            "success": 0,
            "failed": 0,
            "skipped": 0,
            "details": []
        }
        
        total = len(profiles)
        
        for i, profile in enumerate(profiles):
            user_id = profile.get("user_id")
            name = profile.get("name", user_id)
            serial = profile.get("serial_number", i + 1)
            
            # Get proxy for this profile (by index)
            if i < len(proxy_list):
                proxy = proxy_list[i].strip()
            else:
                proxy = ""  # No proxy for this profile
            
            if callback:
                callback(i + 1, total, f"#{serial} {name}", None, f"Setting proxy...")
            
            if not proxy:
                # Skip empty proxy lines
                results["skipped"] += 1
                results["details"].append({
                    "user_id": user_id,
                    "name": name,
                    "serial": serial,
                    "status": "skipped",
                    "message": "Empty proxy line"
                })
                if callback:
                    callback(i + 1, total, f"#{serial} {name}", None, "Skipped (empty)")
                continue
            
            # Update proxy
            success = self.update_proxy(user_id, proxy)
            
            if success:
                results["success"] += 1
                results["details"].append({
                    "user_id": user_id,
                    "name": name,
                    "serial": serial,
                    "status": "success",
                    "proxy": proxy[:30] + "..." if len(proxy) > 30 else proxy
                })
                if callback:
                    callback(i + 1, total, f"#{serial} {name}", True, "✓ Proxy set")
            else:
                results["failed"] += 1
                results["details"].append({
                    "user_id": user_id,
                    "name": name,
                    "serial": serial,
                    "status": "failed",
                    "proxy": proxy[:30] + "..." if len(proxy) > 30 else proxy
                })
                if callback:
                    callback(i + 1, total, f"#{serial} {name}", False, "✗ Failed")
        
        return results
    
    def install_extension(self, user_id: str, debug_port: Optional[int] = None, retries: int = 3) -> bool:
        """
        Install our Chrome extension to browser profile via CDP
        Returns: True if successful
        """
        try:
            import json
            import asyncio
            import websockets
            
            # Don't need profile info - just try to connect with debug port
            # Try to get debug port from running profile
            if debug_port is None:
                # Try common debug port range
                for port in range(9222, 9232):
                    try:
                        import requests as req
                        response = req.get(f"http://localhost:{port}/json/list", timeout=1)
                        if response.ok:
                            debug_port = port
                            break
                    except:
                        pass
            
            if not debug_port:
                logger.debug(f"Could not find debug port for {user_id}")
                return False

            import requests as req

            async def enable_extension_once() -> bool:
                try:
                    ws_list_url = f"http://localhost:{debug_port}/json/list"
                    response = req.get(ws_list_url, timeout=5)
                    if not response.ok:
                        return False

                    pages = response.json()
                    if not pages:
                        return False

                    # Prefer a normal page target
                    target = next((p for p in pages if p.get("type") == "page"), pages[0])
                    ws_debug = target.get("webSocketDebuggerUrl")
                    if not ws_debug:
                        return False

                    async with websockets.connect(ws_debug, ping_interval=None) as ws:
                        msg_id = 1

                        # Enable Page domain and navigate to chrome://extensions to toggle via UI
                        await ws.send(json.dumps({"id": msg_id, "method": "Page.enable", "params": {}}))
                        await ws.send(json.dumps({"id": msg_id + 1, "method": "Page.navigate", "params": {"url": "chrome://extensions/"}}))
                        with suppress(asyncio.TimeoutError):
                            await asyncio.wait_for(ws.recv(), timeout=2)
                        await asyncio.sleep(1.5)

                        # Attempt to click the enable toggle via shadow DOM
                        await ws.send(json.dumps({
                            "id": msg_id + 2,
                            "method": "Runtime.evaluate",
                            "params": {
                                "expression": """
                                (() => {
                                    const wanted = ['plagin', 'plugin'];
                                    const items = document.querySelectorAll('extensions-item');
                                    let enabled = false;
                                    items.forEach(item => {
                                        const root = item.shadowRoot;
                                        if (!root) return;
                                        const nameEl = root.querySelector('#name');
                                        const name = (nameEl?.innerText || '').toLowerCase();
                                        if (!wanted.some(w => name.includes(w))) return;
                                        const toggle = root.querySelector('#enableToggle input[type="checkbox"]');
                                        if (toggle && !toggle.checked) {
                                            toggle.click();
                                            enabled = true;
                                        } else if (toggle && toggle.checked) {
                                            enabled = true;
                                        }
                                    });
                                    return enabled;
                                })();
                                """
                            }
                        }))

                        response = await asyncio.wait_for(ws.recv(), timeout=5)
                        result = json.loads(response)
                        return bool(result.get("result", {}).get("value"))
                except Exception as e:
                    logger.debug(f"Extension enable error: {e}")
                    return False

            # Run async installation with retries
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                for attempt in range(retries):
                    try:
                        success = loop.run_until_complete(asyncio.wait_for(enable_extension_once(), timeout=10))
                        if success:
                            logger.info(f"Extension enabled for profile {user_id} (attempt {attempt+1})")
                            return True
                    except asyncio.TimeoutError:
                        logger.debug(f"Extension enable timeout for {user_id} attempt {attempt+1}")
                    time.sleep(1)
                return False
            finally:
                loop.close()
        
        except Exception as e:
            logger.debug(f"Error enabling extension for {user_id}: {e}")
            return False
    
    def extract_twitter_nickname(self, user_id: str, debug_port: Optional[int] = None) -> Optional[str]:
        """
        Extract Twitter nickname from running browser profile via Chrome DevTools Protocol
        Returns: @nickname (with @) or None
        """
        try:
            # Don't need profile info - try to find debug port by scanning
            if debug_port is None:
                # Try common debug port range for running profiles
                for port in range(9222, 9232):
                    try:
                        import requests as req
                        response = req.get(f"http://localhost:{port}/json/list", timeout=1)
                        if response.ok:
                            debug_port = port
                            break
                    except:
                        pass
            
            if not debug_port:
                logger.debug(f"Could not find debug port for {user_id}")
                return None
            
            # Try to extract from localStorage or page content via CDP
            import json
            try:
                # Connect to Chrome DevTools Protocol
                ws_url = f"http://localhost:{debug_port}"
                response = requests.get(f"{ws_url}/json/list", timeout=5)
                if response.ok:
                    pages = response.json()
                    if pages and len(pages) > 0:
                        target = pages[0]
                        ws_debug = target.get("webSocketDebuggerUrl")
                        
                        if ws_debug:
                            import websockets
                            import asyncio
                            
                            async def get_twitter_handle():
                                try:
                                    async with websockets.connect(ws_debug) as ws:
                                        # Execute JavaScript to extract Twitter handle
                                        msg_id = 1
                                        await ws.send(json.dumps({
                                            "id": msg_id,
                                            "method": "Runtime.evaluate",
                                            "params": {
                                                "expression": """
                                                (function() {
                                                    // Try multiple ways to find Twitter handle
                                                    // 1. From URL
                                                    let url = window.location.pathname;
                                                    let match = url.match(/\\/([@\\w]+)(?:\\/|$)/);
                                                    if (match && match[1] && !['home', 'explore', 'i', 'messages', 'search'].includes(match[1])) {
                                                        return '@' + match[1];
                                                    }
                                                    
                                                    // 2. From page title or meta
                                                    let title = document.title;
                                                    match = title.match(/(@\\w+)/);
                                                    if (match) return match[1];
                                                    
                                                    // 3. From profile header
                                                    let profileHandle = document.querySelector('[data-testid="UserProfileHeader_Items"] a[href^="/"]');
                                                    if (profileHandle) {
                                                        let href = profileHandle.getAttribute('href');
                                                        match = href.match(/\\/([@\\w]+)/);
                                                        if (match) return '@' + match[1];
                                                    }
                                                    
                                                    return null;
                                                })()
                                                """
                                            }
                                        }))
                                        
                                        # Wait for response
                                        response = await asyncio.wait_for(ws.recv(), timeout=5)
                                        result = json.loads(response)
                                        
                                        if "result" in result and "value" in result["result"]:
                                            value = result["result"]["value"]
                                            if value:
                                                logger.info(f"Extracted Twitter handle: {value}")
                                                return value
                                except Exception as e:
                                    logger.debug(f"CDP extraction error: {e}")
                                return None
                            
                            # Run async extraction
                            loop = asyncio.new_event_loop()
                            asyncio.set_event_loop(loop)
                            try:
                                handle = loop.run_until_complete(asyncio.wait_for(get_twitter_handle(), timeout=10))
                                return handle
                            finally:
                                loop.close()
            except Exception as e:
                logger.debug(f"Failed to extract via CDP: {e}")
                return None
                
        except Exception as e:
            logger.warning(f"Error extracting Twitter nickname for {user_id}: {e}")
            return None

    def extract_twitter_nickname_selenium(self, user_id: str, start_data: Optional[Dict[str, Any]] = None, timeout: int = 15) -> Optional[str]:
        """Attach to running profile via Selenium debuggerAddress and extract @handle."""
        try:
            data = start_data or self.get_or_start_profile(user_id, open_tabs=1, visible=True)
            if not data:
                logger.warning(f"[Selenium] No active/start data for {user_id}")
                return None

            logger.info(f"[Selenium] Raw start_data keys: {list(data.keys()) if isinstance(data, dict) else type(data)}")

            # Parse webdriver path - try multiple locations
            webdriver_path = None
            for key_path in [('webdriver',), ('data', 'webdriver')]:
                obj = data
                for k in key_path:
                    obj = obj.get(k) if isinstance(obj, dict) else None
                if obj:
                    webdriver_path = obj
                    break

            # Parse selenium address - try multiple locations
            selenium_addr = None
            for key_path in [('ws', 'selenium'), ('data', 'ws', 'selenium')]:
                obj = data
                for k in key_path:
                    obj = obj.get(k) if isinstance(obj, dict) else None
                if obj:
                    selenium_addr = obj
                    break

            logger.info(f"[Selenium] webdriver_path={webdriver_path}, selenium_addr={selenium_addr}")

            if not webdriver_path or not selenium_addr:
                logger.warning(f"[Selenium] Missing webdriver or selenium endpoint for {user_id}. Data: {data}")
                return None

            # Lazy import selenium to avoid hard dependency unless used
            try:
                from selenium import webdriver
                from selenium.webdriver.chrome.options import Options
                from selenium.webdriver.chrome.service import Service
                from selenium.webdriver.common.by import By
                from selenium.webdriver.support.ui import WebDriverWait
                from selenium.webdriver.support import expected_conditions as EC
            except Exception as e:
                logger.warning(f"Selenium not available: {e}")
                return None

            options = Options()
            options.add_experimental_option("debuggerAddress", selenium_addr)
            service = Service(webdriver_path)
            driver = None
            try:
                logger.info(f"[Selenium] Connecting to browser...")
                driver = webdriver.Chrome(service=service, options=options)
                driver.implicitly_wait(3)
                logger.info(f"[Selenium] Connected! Current URL: {driver.current_url}")

                import re

                def check_internet_connection():
                    """Check if page loaded or shows error - disable proxy if no connection"""
                    try:
                        # Check for common error messages (multi-language)
                        body_text = driver.find_element(By.TAG_NAME, "body").text.lower()
                        no_internet_signs = [
                            "err_proxy", "err_connection", "err_tunnel", "err_network",
                            "err_too_many_retries", "err_timed_out", "err_name_not_resolved",
                            "proxy", "немає підключення", "нет подключения", "no internet",
                            "connection failed", "unable to connect", "check your connection",
                            "немає зв'язку", "нет связи", "не вдалося", "не удалось",
                            "тимчасово недоступн", "временно недоступн", "temporarily unavailable"
                        ]
                        for sign in no_internet_signs:
                            if sign in body_text:
                                logger.warning(f"[Selenium] No internet detected ('{sign}'), will disable proxy")
                                return False
                        return True
                    except Exception:
                        return True

                # Save original proxy config before any modifications
                original_proxy_config = None
                try:
                    profile_data = self.get_profile(user_id)
                    if profile_data and 'user_proxy_config' in profile_data:
                        original_proxy_config = profile_data['user_proxy_config'].copy()
                        logger.debug(f"[Selenium] Saved original proxy config for profile {user_id}")
                except Exception as e:
                    logger.debug(f"[Selenium] Could not save original proxy config: {e}")

                def disable_proxy_and_restart():
                    """Disable proxy via AdsPower API and restart browser - returns new start data or None"""
                    try:
                        # Update profile to disable proxy
                        self.update_profile(user_id, user_proxy_config={"proxy_soft": "no_proxy"})
                        logger.info(f"[Selenium] Disabled proxy for profile {user_id}")
                        # Stop browser
                        self.stop_profile(user_id)
                        time.sleep(3)  # Wait longer for browser to fully close
                        # Start browser with new settings
                        new_start = self.start_profile(user_id, open_tabs=1, visible=True)
                        if new_start:
                            logger.info(f"[Selenium] Profile restarted with new port")
                            return new_start
                        return None
                    except Exception as e:
                        logger.debug(f"[Selenium] Failed to disable proxy and restart: {e}")
                        return None
                
                def restore_original_proxy():
                    """Restore original proxy configuration"""
                    if original_proxy_config:
                        try:
                            self.update_profile(user_id, user_proxy_config=original_proxy_config)
                            logger.info(f"[Selenium] Restored original proxy for profile {user_id}")
                            return True
                        except Exception as e:
                            logger.warning(f"[Selenium] Failed to restore original proxy: {e}")
                    return False

                def disable_proxy_for_profile():
                    """Try to disable proxy via AdsPower API"""
                    try:
                        # Update profile to disable proxy
                        self.update_profile(user_id, user_proxy_config={"proxy_soft": "no_proxy"})
                        logger.info(f"[Selenium] Disabled proxy for profile {user_id}")
                        return True
                    except Exception as e:
                        logger.debug(f"[Selenium] Failed to disable proxy: {e}")
                        return False

                def find_handle_on_profile_page():
                    """Extract @handle from profile page using exact selector"""
                    # The exact selector for Twitter handle: span with specific classes containing @username
                    selectors = [
                        # Exact selector from user's example - span with css-1jxf684 class containing @
                        (By.CSS_SELECTOR, "span.css-1jxf684.r-bcqeeo.r-1ttztb7.r-qvutc0.r-poiln3"),
                        (By.CSS_SELECTOR, "span.css-1jxf684"),
                        # Backup: any span starting with @
                        (By.XPATH, "//span[starts-with(text(), '@') and string-length(text()) > 1 and string-length(text()) <= 16]"),
                        # Profile header username
                        (By.XPATH, "//div[@data-testid='UserName']//span[starts-with(text(), '@')]"),
                    ]
                    
                    for by, sel in selectors:
                        try:
                            elements = driver.find_elements(by, sel)
                            for el in elements:
                                text = (el.text or "").strip()
                                # Only accept valid @username format
                                if text.startswith("@") and len(text) > 1 and len(text) <= 16:
                                    # Validate it's a real username (alphanumeric + underscore only)
                                    username = text[1:]  # Remove @
                                    if re.match(r'^[A-Za-z0-9_]{1,15}$', username):
                                        logger.info(f"[Selenium] Found handle: {text}")
                                        return text
                        except Exception:
                            continue
                    return None

                # Step 1: Navigate to profile page (click on profile link or go to /home first)
                logger.info(f"[Selenium] Navigating to x.com/home first...")
                driver.get("https://x.com/home")
                time.sleep(4)

                # Check internet connection
                if not check_internet_connection():
                    logger.warning("[Selenium] No internet - disabling proxy and restarting browser...")
                    disable_proxy_for_profile()
                    # Close Selenium driver before stopping profile
                    try:
                        driver.quit()
                    except Exception:
                        pass
                    # Need to restart browser after proxy change
                    self.stop_profile(user_id)
                    time.sleep(3)  # Wait longer for browser to fully close
                    return "__PROXY_DISABLED__"  # Signal to retry

                # Check for suspended/locked account (x.com/account/access)
                current_url = driver.current_url
                if "/account/access" in current_url or "/i/flow/consent" in current_url:
                    logger.warning(f"[Selenium] Account suspended/locked! URL: {current_url}")
                    return "__SUSPENDED__"
                
                # Check if not logged in (redirected to login page)
                if "/i/flow/login" in current_url or "/login" in current_url:
                    logger.warning(f"[Selenium] Account not logged in! URL: {current_url}")
                    return "__NOT_LOGGED_IN__"

                # Step 2: Get profile URL from sidebar and navigate directly (don't click - may open ads)
                profile_url = None
                try:
                    profile_link = driver.find_element(By.CSS_SELECTOR, "a[data-testid='AppTabBar_Profile_Link']")
                    profile_url = profile_link.get_attribute("href")
                    if profile_url:
                        logger.info(f"[Selenium] Found profile URL: {profile_url}")
                        driver.get(profile_url)
                        time.sleep(3)
                        logger.info(f"[Selenium] Navigated directly to profile")
                except Exception as e:
                    logger.debug(f"[Selenium] Could not get profile URL: {e}")

                logger.info(f"[Selenium] Current URL: {driver.current_url}")
                
                # Check again for suspended/locked or wrong pages after navigation
                current_url = driver.current_url
                # List of URLs that are NOT user profile pages - don't extract handles from them
                bad_urls = ["/account/access", "/i/flow/consent", "/suspend", "/i/premium", "/i/verified", "/i/connect", "/home", "/explore", "/notifications", "/messages"]
                is_bad_url = any(bad in current_url for bad in bad_urls)
                
                if "/account/access" in current_url or "/i/flow/consent" in current_url or "/suspend" in current_url:
                    logger.warning(f"[Selenium] Account suspended/locked! URL: {current_url}")
                    return "__SUSPENDED__"
                
                # Only extract handle if we're on a real profile page (x.com/username)
                # Profile URLs look like: https://x.com/username (no /i/, /home, etc.)
                def is_profile_url(url):
                    """Check if URL is a user profile page"""
                    import re
                    # Match x.com/username where username is alphanumeric with underscores
                    match = re.search(r'x\.com/([A-Za-z0-9_]{1,15})(?:\?|$|/(?:with_replies|media|likes))', url)
                    if match:
                        username = match.group(1)
                        # Exclude known non-profile paths
                        excluded = ['home', 'explore', 'notifications', 'messages', 'settings', 'i', 'search', 'compose']
                        return username.lower() not in excluded
                    return False

                # Step 3: Try to extract handle from current page (only if on profile)
                handle = None
                if is_profile_url(current_url):
                    handle = find_handle_on_profile_page()
                    if handle:
                        return handle
                else:
                    logger.info(f"[Selenium] Not a profile URL, skipping handle extraction: {current_url}")
                    # Try to extract from URL directly for profile URLs
                    import re
                    url_match = re.search(r'x\.com/([A-Za-z0-9_]{1,15})(?:\?|$)', current_url)
                    if url_match:
                        username = url_match.group(1)
                        excluded = ['home', 'explore', 'notifications', 'messages', 'settings', 'i', 'search', 'compose', 'login', 'flow']
                        if username.lower() not in excluded:
                            return f"@{username}"

                # Step 4: Fallback - go to settings/profile page
                logger.info("[Selenium] Trying settings/profile page...")
                driver.get("https://x.com/settings/profile")
                time.sleep(4)
                
                # Check internet connection again after navigation
                if not check_internet_connection():
                    logger.warning("[Selenium] No internet on settings page - disabling proxy...")
                    disable_proxy_for_profile()
                    self.stop_profile(user_id)
                    time.sleep(2)
                    return "__PROXY_DISABLED__"  # Signal to retry
                
                handle = find_handle_on_profile_page()
                if handle:
                    return handle

                # Step 5: Last resort - check input field for username
                try:
                    username_input = driver.find_element(By.CSS_SELECTOR, "input[name='username']")
                    val = username_input.get_attribute("value")
                    if val and len(val) > 0 and len(val) <= 15:
                        handle = f"@{val}"
                        logger.info(f"[Selenium] Found handle from input: {handle}")
                        return handle
                except Exception:
                    pass

                # Debug: log page text for analysis
                try:
                    page_text = driver.find_element(By.TAG_NAME, "body").text[:1000]
                    # Check for connection errors in final page
                    if any(err in page_text.lower() for err in ["err_", "немає зв'язку", "нет связи", "connection", "недоступн"]):
                        logger.warning(f"[Selenium] Connection error detected on final page - disabling proxy...")
                        disable_proxy_for_profile()
                        # Close Selenium driver before stopping profile
                        try:
                            driver.quit()
                        except Exception:
                            pass
                        self.stop_profile(user_id)
                        time.sleep(3)  # Wait longer for browser to fully close
                        # Note: NOT restoring proxy here because proxy was bad
                        return "__PROXY_DISABLED__"
                    logger.warning(f"[Selenium] Could not find @handle. Page text: {page_text[:500]}")
                except Exception:
                    pass

                logger.warning(f"[Selenium] Could not find @handle on page")
                return None
            except Exception as driver_err:
                logger.warning(f"[Selenium] Driver error: {driver_err}")
                return None
            finally:
                # Restore original proxy before leaving (if function succeeded)
                # This ensures proxy is back for next run
                try:
                    restore_original_proxy()
                except Exception as restore_err:
                    logger.debug(f"[Selenium] Could not restore proxy in finally: {restore_err}")
        except Exception as e:
            import traceback
            logger.warning(f"[Selenium] Extraction error for {user_id}: {e}")
            logger.debug(f"[Selenium] Traceback: {traceback.format_exc()}")
            return None

    def open_url(self, url: str, debug_port: Optional[int] = None) -> bool:
        """Navigate the running profile to a URL via CDP. Returns True on success."""
        try:
            if debug_port is None:
                for port in range(9222, 9232):
                    try:
                        import requests as req
                        response = req.get(f"http://localhost:{port}/json/list", timeout=1)
                        if response.ok:
                            debug_port = port
                            break
                    except:
                        pass

            if not debug_port:
                return False

            import json
            import asyncio
            import websockets
            import requests as req

            ws_list_url = f"http://localhost:{debug_port}/json/list"
            response = req.get(ws_list_url, timeout=5)
            if not response.ok:
                return False

            pages = response.json()
            if not pages:
                return False

            target = pages[0]
            ws_debug = target.get("webSocketDebuggerUrl")
            if not ws_debug:
                return False

            async def navigate():
                async with websockets.connect(ws_debug, ping_interval=None) as ws:
                    msg_id = 1
                    await ws.send(json.dumps({"id": msg_id, "method": "Page.enable", "params": {}}))
                    await ws.send(json.dumps({
                        "id": msg_id + 1,
                        "method": "Page.navigate",
                        "params": {"url": url}
                    }))
                    # Best-effort small wait by reading one message
                    with suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(ws.recv(), timeout=3)
                    return True

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                return loop.run_until_complete(asyncio.wait_for(navigate(), timeout=8))
            finally:
                loop.close()
        except Exception as e:
            logger.debug(f"Failed to open URL via CDP: {e}")
            return False

