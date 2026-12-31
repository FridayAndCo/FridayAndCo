"""Image generation client: pluggable backends, stdlib only. (Ported from Velvet Empire Hotel.)

Default backend speaks the stable-diffusion-webui API shape
(/sdapi/v1/txt2img). A custom endpoint can be configured for anything that
accepts {prompt, negative_prompt, width, height, steps, cfg_scale, seed}
and returns either {"images": [b64,...]} or an OpenAI-style
{"data": [{"b64_json": ...}]}. The engine treats generation as best-effort:
any failure leaves the portrait missing and the UI falls back to initials.
"""
import base64
import json
import os
import urllib.request

DEFAULT_CONFIG = {
    "image": {
        "enabled": True,
        "backend": "sd_webui",
        "base_url": "http://127.0.0.1:7860",
        "api_key": "",
        "timeout": 180,
        "width": 768,
        "height": 1024,
        "steps": 28,
        "cfg_scale": 5.5,
        "seed": -1,
        "item_width": 512,
        "item_height": 512,
    }
}

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "image_config.json")


class ImageError(Exception):
    pass


def load_config(path=None):
    """Like llm.load_config: a malformed config file is recorded on
    cfg["_config_error"] instead of being swallowed into silent defaults."""
    path = path or CONFIG_PATH
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["_config_error"] = ""
    try:
        with open(path) as fh:
            user = json.load(fh)
        for section, values in user.items():
            if isinstance(values, dict) and isinstance(cfg.get(section), dict):
                cfg[section].update(values)
            else:
                cfg[section] = values
    except OSError:
        pass  # no config file: defaults are fine
    except json.JSONDecodeError as ex:
        cfg["_config_error"] = ("image_config.json is not valid JSON (%s) - "
                                "using defaults" % ex)
    return cfg


class ImageClient:
    def __init__(self, cfg=None, fetch=None):
        cfg = (cfg or load_config()).get("image", {})
        self.enabled = bool(cfg.get("enabled", True))
        self.backend = cfg.get("backend", "sd_webui")
        self.base_url = (cfg.get("base_url") or "http://local").rstrip("/")
        self.api_key = cfg.get("api_key", "")
        self.timeout = float(cfg.get("timeout", 180))
        self.width = int(cfg.get("width", 768))
        self.height = int(cfg.get("height", 1024))
        self.steps = int(cfg.get("steps", 28))
        self.cfg_scale = float(cfg.get("cfg_scale", 5.5))
        self.seed = int(cfg.get("seed", -1))
        self.item_width = int(cfg.get("item_width", 512))
        self.item_height = int(cfg.get("item_height", 512))
        self._fetch = fetch

    def generate(self, prompt, negative_prompt="", seed=None,
                 width=None, height=None):
        """Generate one image. Returns PNG bytes or raises ImageError.

        width/height override the configured portrait size - the boutique
        asks for square icons, characters stay portrait."""
        if not self.enabled:
            raise ImageError("image generation disabled")
        payload = {
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": width or self.width,
            "height": height or self.height,
            "steps": self.steps,
            "cfg_scale": self.cfg_scale,
            "seed": self.seed if seed is None else seed,
        }
        req = urllib.request.Request(
            self.base_url + "/sdapi/v1/txt2img",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        if self.api_key:
            req.add_header("Authorization", "Bearer " + self.api_key)
        try:
            if self._fetch is not None:
                body = self._fetch(req)
            else:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    body = r.read()
            data = json.loads(body.decode("utf-8"))
        except ImageError:
            raise
        except Exception as exc:
            raise ImageError("%s: %s" % (type(exc).__name__, exc))
        b64 = None
        if isinstance(data.get("images"), list) and data["images"]:
            b64 = data["images"][0]
        elif isinstance(data.get("data"), list) and data["data"]:
            b64 = data["data"][0].get("b64_json")
        if not b64:
            raise ImageError("no image in response")
        try:
            return base64.b64decode(b64)
        except Exception as exc:
            raise ImageError("bad image payload: %s" % exc)
