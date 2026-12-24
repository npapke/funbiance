from PySide6.QtCore import Slot, QObject
import rgbxy
import socket
import requests
import urllib3
from hue_entertainment_pykit import create_bridge, Entertainment, Streaming, Bridge
import cv2
import numpy as np
import logging

from .config_values import ConfigValues

logger = logging.getLogger(__name__)

class AmbianceHue(QObject):
    
    HUE_MIN_BRIGHTNESS = 1
    HUE_MAX_BRIGHTNESS = 254
    NON_MODIFIABLE_STATES = ['colormode', 'reachable', 'mode']
    
    # https://en.wikipedia.org/wiki/Relative_luminance
    LUMINANCE_MULTIPLIERS = (0.2126, 0.7152, 0.0722)

    # hue-entertainment-pykit hardcodes TLS-PSK-WITH-AES-256-GCM-SHA384, which
    # newer Hue bridge firmware rejects during the DTLS handshake with a fatal
    # alert. Offer AES-128 first (what current firmware expects) while keeping
    # AES-256 for older bridges.
    DTLS_CIPHERS = [
        "TLS-PSK-WITH-AES-128-GCM-SHA256",
        "TLS-PSK-WITH-AES-256-GCM-SHA384",
    ]
    
    def __init__(self, config_values: ConfigValues) -> None:
        super().__init__()
        self.streaming = None
        self._color_converter = rgbxy.Converter(rgbxy.GamutC)
        self._config = config_values
        
        bridge_params = self.make_bridge_params(config_values.hue_bridge_address, config_values.hue_bridge_username, config_values.hue_bridge_clientkey)
        self.bridge: Bridge = create_bridge(**bridge_params)

        # Set up the Entertainment API service
        entertainment_service = Entertainment(self.bridge)

        # Fetch all Entertainment Configurations on the Hue bridge
        entertainment_configs = entertainment_service.get_entertainment_configs()
        for id in entertainment_configs:
            logger.info(f"Entertainment configurations: {id} = {entertainment_configs[id].name}")
            for channel in entertainment_configs[id].channels:
                logger.info(f"\tchannel: {channel.channel_id} position={channel.position}")

        # TODO: Add some Entertainment Area selection logic
        self.entertainment_config = list(entertainment_configs.values())[self._config.hue_entertainment_area]

        # Set up the Streaming service
        self.streaming = Streaming(
            self.bridge, self.entertainment_config, entertainment_service.get_ent_conf_repo()
        )

        # Override the cipher suite selected by hue-entertainment-pykit.
        self.streaming._dtls_service._ciphers = self.DTLS_CIPHERS

        # Start streaming messages to the bridge
        self.streaming.start_stream()

        # Set the color space to xyb or rgb
        self.streaming.set_color_space("xyb")


    def stop(self) -> None:
        """Stop the Hue stream if it is running."""
        streaming = getattr(self, "streaming", None)
        if streaming is None:
            return

        self.streaming = None
        try:
            streaming.stop_stream()
        except Exception as e:  # pylint: disable=broad-except
            logger.warning("Error stopping Hue streaming: %s", e)

    def __del__(self):
        self.stop()
        try:
            super().__del__()
        except AttributeError:
            pass
    

    def make_bridge_params(self, bridge_address: str, bridge_username: str, bridge_clientkey: str) -> dict[str, str]:
        if not bridge_username or not bridge_clientkey:
            # TODO Bridge enrollment
            raise Exception("Missing bridge username or clientkey")
        
        bridge_params: dict[str, str] = {
            "username": bridge_username,
            "clientkey": bridge_clientkey
        }

        # hue_entertainment_pykit wants an IP address not a hostname
        try:
            bridge_params["ip_address"] = socket.gethostbyname(bridge_address)
        except:
            # Perhaps we already have an IP address?
            bridge_params["ip_address"] = bridge_address

        # Define the URL and headers
        headers: dict[str, str] = {
            "hue-application-key": bridge_username
        }

        # Hue Bridges have self-signed certs
        urllib3.disable_warnings()
        
        # The "bridge" resource has some of the necessary information.
        response: requests.Response = requests.get(f"https://{bridge_address}/clip/v2/resource/bridge", headers=headers, verify=False)

        # Check if request was successful
        if response.status_code == 200:
            # Parse JSON response
            data = response.json()
            # print(data)
            
            bridge_params["identification"] = data["data"][0]["id"]
            bridge_params["rid"] = data["data"][0]["owner"]["rid"]
            
        else:
            print(f"Request failed with status code: {response.status_code}")
            print(response.text)
            
        response: requests.Response = requests.get(f"https://{bridge_address}/api/config", headers=headers, verify=False)

        # Check if request was successful
        if response.status_code == 200:
            # Parse JSON response
            data = response.json()
            # print(data)
            
            bridge_params["swversion"] = int(data["swversion"])
            bridge_params["name"] = data["name"]
            
        else:
            logger.warning(f"Request failed with status code: {response.status_code}")
            logger.warning(response.text)
            
            
        response: requests.Response = requests.get(f"https://{bridge_address}/auth/v1", headers=headers, verify=False)

        # Check if request was successful
        if response.status_code == 200:
            # print(response.headers)
            bridge_params["hue_app_id"] = response.headers["hue-application-id"]
            
        else:
            logger.warning(f"Request failed with status code: {response.status_code}")
            logger.warning(response.text)
            
        # print("Bridge params:", json.dumps(bridge_params, indent=4))
        return bridge_params

    @Slot(int, int, int)
    def set_color(self, r: int, g: int, b: int) -> None:
        if self.streaming is None:
            return

        h, s, v = cv_rgb_to_hsv(r, g, b)
        r, g, b = cv_hsv_to_rgb(h, min(int(s * self._config.hue_saturation), 255), v)

        color = (r, g, b)
        xy = self.rgb_to_xy(color)
        
        min_brightness = max(self.HUE_MIN_BRIGHTNESS, self._config.hue_min_brightness) / 255.0
        max_brightness = min(self.HUE_MAX_BRIGHTNESS, self._config.hue_max_brightness) / 255.0
        bri = min(max(self.get_luminance(color), min_brightness), max_brightness)

        for channel in range(len(self.entertainment_config.channels)):
            input = (*xy, bri, channel)
            self.streaming.set_input(input)

    def rgb_to_xy(self, color):
        # Prevent DivisionByZero exception in rgbxy library:
        # https://github.com/benknight/hue-python-rgb-converter/issues/6
        color = tuple(max(component, 10 ** -3) for component in color)
        return self._color_converter.rgb_to_xy(*color)

    def get_luminance(self, color):
        return sum(x * y for x, y in zip(color, self.LUMINANCE_MULTIPLIERS)) / 255.0
    
    
# Convert RGB to HSV using OpenCV
def cv_rgb_to_hsv(r, g, b):
    rgb_color = np.uint8([[[r, g, b]]])
    hsv_color = cv2.cvtColor(rgb_color, cv2.COLOR_RGB2HSV)
    return tuple(hsv_color[0][0])

# Convert HSV to RGB using OpenCV
def cv_hsv_to_rgb(h, s, v):
    hsv_color = np.uint8([[[h, s, v]]])
    rgb_color = cv2.cvtColor(hsv_color, cv2.COLOR_HSV2RGB)
    return tuple(rgb_color[0][0])