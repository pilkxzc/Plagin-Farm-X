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

    def start_profile(self, user_id: str, open_tabs: int = 0, visible: bool = True) -> Optional[Dict[str, Any]]:
        """
        Open browser profile
        Returns: {"ws": {"selenium": "...", "puppeteer": "..."}, "debug_port": "...", "webdriver": "..."}
        """
        data = self._request("GET", "/api/v1/browser/start", params={
            "user_id": user_id,
            "open_tabs": open_tabs,  # 0 = no tabs
            "headless": 0 if visible else 1  # 0 = show window, 1 = headless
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
    
    def install_extension(self, user_id: str, debug_port: Optional[int] = None) -> bool:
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
            
            async def enable_extension():
                try:
                    # Get list of open pages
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
                    
                    async with websockets.connect(ws_debug, ping_interval=None) as ws:
                        # Send command to find and enable our extension
                        msg_id = 1
                        await ws.send(json.dumps({
                            "id": msg_id,
                            "method": "Runtime.evaluate",
                            "params": {
                                "expression": """
                                (async function() {
                                    return new Promise((resolve) => {
                                        chrome.management.getAll(function(extensions) {
                                            extensions.forEach(ext => {
                                                if (ext.name.includes('Plagin Farm') || ext.name.includes('Plugin Farm')) {
                                                    chrome.management.setEnabled(ext.id, true);
                                                }
                                            });
                                            resolve(true);
                                        });
                                    });
                                })()
                                """
                            }
                        }))
                        
                        # Wait for response
                        response = await asyncio.wait_for(ws.recv(), timeout=5)
                        result = json.loads(response)
                        
                        return result.get("result", {}).get("value", False)
                
                except Exception as e:
                    logger.debug(f"Extension enable error: {e}")
                    return False
            
            # Run async installation
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                success = loop.run_until_complete(asyncio.wait_for(enable_extension(), timeout=10))
                if success:
                    logger.info(f"Extension enabled for profile {user_id}")
                return success
            except asyncio.TimeoutError:
                logger.debug(f"Extension enable timeout for {user_id}")
                return False
            except Exception as e:
                logger.debug(f"Extension enable failed for {user_id}: {e}")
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

