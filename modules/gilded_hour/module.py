#!/usr/bin/env python3

# The Gilded Hour - OpenLumara module.
# Copyright (C) 2026 Apollo (FridayAndCo)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""module.py - The Gilded Hour as an OpenLumara module.

The game itself (gilded_hour/ package, data/, static/) lives in a
GildedHour repo and is vendored into <this module>/game via sync_game.py.
This module is a pure adapter:

  * the WEB UI: the game's own static/index.html is served from the
    vendored copy via an asset mount (/ext-assets/gilded_hour/www/...) and
    its /api/... calls are answered by the @webui.route handlers below
    (/api/ext/gilded_hour/...). The frontend carries a tiny fetch adapter
    that rewrites + unwraps only in module mode, so the same index.html
    works standalone and in the harness. All ~40 standalone routes funnel
    through one 'call' route dispatching to api.dispatch(); the raw-bytes
    card import has its own route.

  * LLM DIALOGUE: the game's llm_config.json is written from the module
    settings (llm_api_url / llm_model / llm_api_key), falling back to the
    HARNESS's own OpenAI-compatible endpoint (core.config api.url /
    model.name) when the settings are blank - the same proven endpoint
    Luminaria uses.

  * IMAGES: the harness's own Stable Diffusion module is the single
    source - its _generate_image_internal (bytes, err) / (filename, err)
    is called through a duck-typed SDClient standing in for imagegen's
    ImageClient, so api.generate_image's md5(prompt) cache and variant
    bookkeeping are untouched. When the SD module is absent or image_mode
    is 'off', images are off and the UI keeps its gradient placeholders.
    No A1111 fallback: the SD module owns every backend.

State lives in <this module>/game/state (save.json, images/, sessions/),
shared with nothing else - the standalone server uses the repo's state/.
"""

import core
import channels.webui.api as webui

import asyncio
import importlib
import json
import os
import sys
import threading
from pathlib import Path

MODULE_VERSION = "0.1.0"


class SDClient:
    """Duck-type for imagegen.ImageClient, backed by the harness SD module.

    generate(prompt, negative_prompt, seed, width, height) -> PNG bytes,
    raising ImageError on any failure - the exact contract api.py relies on.
    The SD module's _generate_image_internal is async and returns
    (bytes, err) for modules/stable_diffusion or (filename, err) for
    user_modules/stable_diffusion_module; both are normalised here.
    """

    def __init__(self, sd_module):
        self._sd = sd_module
        self.enabled = True

    def generate(self, prompt, negative_prompt="", seed=None, width=None, height=None):
        from gilded_hour.imagegen import ImageError  # package already loaded
        try:
            out = asyncio.run(self._sd._generate_image_internal(
                prompt, negative_prompt,
                steps=self._sd_steps(), width=int(width or 512),
                height=int(height or 768), cfg_scale=self._sd_cfg(),
                sampler_name="", seed=-1 if seed is None else int(seed)))
        except Exception as exc:
            raise ImageError("SD module: %s" % exc)
        data, err = out if isinstance(out, tuple) else (None, str(out))
        if err:
            raise ImageError("SD module: %s" % err)
        if isinstance(data, (bytes, bytearray)):
            return bytes(data)
        out_dir = getattr(self._sd, "output_dir", "") or ""
        fpath = os.path.join(out_dir, str(data))
        if not os.path.isfile(fpath):
            raise ImageError("SD module returned a filename that is not on disk")
        with open(fpath, "rb") as fh:
            return fh.read()

    def _sd_steps(self):
        try:
            return int(self._sd.config.get("steps") or 28)
        except Exception:
            return 28

    def _sd_cfg(self):
        try:
            return float(self._sd.config.get("cfg_scale") or 5.5)
        except Exception:
            return 5.5


class GildedHourModule(core.module.Module):
    """The Gilded Hour - a brothel management game.

    Play it in the browser: the Gilded Hour sidebar tab opens the game's
    own web UI (served from the vendored game/ via the module's asset
    mount). The engine rolls every die and stays authoritative; the LLM
    only voices her, the SD module only paints."""

    category = "games"

    settings = {
        "llm_api_url": {
            "type": "text",
            "description": "OpenAI-compatible LLM endpoint for her dialogue "
                           "(e.g. http://127.0.0.1:8080/v1). Leave blank to use "
                           "the harness's own api.url endpoint.",
            "default": "",
        },
        "llm_model": {
            "type": "text",
            "description": "LLM model name. Leave blank to use the harness's model.name.",
            "default": "",
        },
        "llm_api_key": {
            "type": "text",
            "description": "LLM API key (leave 'none' for local servers).",
            "default": "none",
        },
        "image_mode": {
            "type": "select",
            "description": "Where images come from: the harness Stable Diffusion "
                           "module (its backend - sdcpp, a1111, openai, thenoise - "
                           "is configured there), or 'off' for gradient placeholders.",
            "options": {
                "sd_module": "Stable Diffusion module",
                "off": "No image generation",
            },
            "default": "sd_module",
        },
        "narrate": {
            "type": "bool",
            "description": "Let the LLM voice her dialogue (job feedback, date moments, "
                           "conversations, sessions). House-written text when off.",
            "default": True,
        },
    }

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    async def on_ready(self):
        self._house = None
        self._api = None
        self._sd = None
        self._load_error = None
        self._game_path = None
        try:
            self._load_game()
        except Exception as e:
            self._load_error = core.detail_error(e)
            self.channel.log(self.name, f"game failed to load: {self._load_error}")
        self.channel.log(self.name,
                         f"v{MODULE_VERSION} ready - game: "
                         f"{'ok (' + str(self._game_path) + ')' if self._house else 'FAILED: ' + str(self._load_error)}, "
                         f"images: {'sd_module' if self._sd else 'off'}")

    async def on_shutdown(self):
        pass

    # ------------------------------------------------------------------
    # game loading (package import dance)
    # ------------------------------------------------------------------

    def _find_game_path(self):
        # OpenLumara modules must be SELF-CONTAINED: the game lives in
        # <module>/game (vendored from the repo via sync_game.py). We do NOT
        # fall back to an external repo - user content may only load from
        # inside user_modules/.
        here = os.path.dirname(os.path.abspath(__file__))
        vendored = os.path.join(here, "game")
        if (os.path.isfile(os.path.join(vendored, "gilded_hour", "api.py"))
                and os.path.isdir(os.path.join(vendored, "data"))):
            return vendored
        raise FileNotFoundError(
            "vendored game not found at " + vendored +
            " - run sync_game.py from the GildedHour repo to populate it")

    def _load_game(self):
        base = self._find_game_path()
        self._game_path = base
        if base not in sys.path:
            sys.path.insert(0, base)
        existing = sys.modules.get("gilded_hour")
        if existing is not None:
            existing_file = os.path.abspath(getattr(existing, "__file__", "") or "")
            if not existing_file.startswith(os.path.abspath(base)):
                raise RuntimeError(
                    f"'gilded_hour' is already imported from another location "
                    f"({existing_file}); refusing to hijack it")
        import gilded_hour.api as api
        self._api = api
        self._sd = self._find_sd_module()
        state_dir = os.path.join(base, "state")
        os.makedirs(state_dir, exist_ok=True)
        self._house = api.HouseState(state_dir=state_dir)
        api.HOUSE = self._house  # snapshot() reads the global
        self._apply_settings()

    def _find_sd_module(self):
        if (self.config.get("image_mode") or "sd_module").lower() == "off":
            return None
        mods = getattr(self.manager, "modules", None) or {}
        for key in ("stable_diffusion", "stable_diffusion_module"):
            m = mods.get(key)
            if m is not None and hasattr(m, "_generate_image_internal"):
                return m
        for m in mods.values():
            if hasattr(m, "_generate_image_internal") and hasattr(m, "config"):
                return m
        return None

    def _apply_settings(self):
        """Write the game's llm_config.json / image_config.json from the
        module settings (LLM falls back to the harness endpoint; images
        come only from the SD module). HouseState reads them once at
        construction, so re-apply and re-read after writing."""
        game_dir = os.path.join(self._game_path, "gilded_hour")
        # --- LLM: settings, else harness core.config api.url / model.name ---
        url = (self.config.get("llm_api_url") or "").strip()
        model = (self.config.get("llm_model") or "").strip()
        key = (self.config.get("llm_api_key") or "").strip() or "none"
        if not url:
            try:
                api_cfg = core.config.get("api", {}) or {}
                url = (api_cfg.get("url") or "").strip()
                if url and "xxx" not in url.lower():
                    if not url.rstrip("/").endswith("/v1"):
                        url = url.rstrip("/") + "/v1"
                    key = (api_cfg.get("key") or "none")
                    self.channel.log(self.name,
                                     f"LLM: using harness endpoint {url}")
            except Exception:
                pass
        if not model:
            try:
                model = (core.config.get("model", {}) or {}).get("name", "") or "local-model"
            except Exception:
                model = "local-model"
        narrate = bool(self.config.get("narrate", True))
        try:
            with open(os.path.join(game_dir, "llm_config.json"), "w") as fh:
                json.dump({"llm": {"enabled": bool(url) and narrate,
                                   "base_url": url or "http://127.0.0.1:8080/v1",
                                   "model": model, "api_key": key,
                                   "timeout": 300, "temperature": 0.8,
                                   "max_tokens": 4096, "num_ctx": 8192}}, fh, indent=1)
        except Exception as e:
            self.channel.log(self.name, f"could not write llm_config.json: {e}")
        # --- images: SD module only (or off). Keep image_config honest so
        # image_enabled() reports truth and style_suffix still applies. ---
        try:
            with open(os.path.join(game_dir, "image_config.json"), "w") as fh:
                json.dump({"image": {"enabled": self._sd is not None,
                                     "backend": "sd_module",
                                     "base_url": "http://127.0.0.1:7860",
                                     "api_key": "", "timeout": 300,
                                     "width": 512, "height": 768, "steps": 28,
                                     "cfg_scale": 5.5, "seed": -1,
                                     "house_width": 768, "house_height": 512,
                                     "style_suffix": ""}}, fh, indent=1)
        except Exception as e:
            self.channel.log(self.name, f"could not write image_config.json: {e}")
        # re-read both configs (HouseState loaded them at construction)
        try:
            self._house.llm_config = self._api.load_llm_config()
            self._house.image_config = self._api.load_image_config()
            self._house._apply_style_suffix()
        except Exception as e:
            self.channel.log(self.name, f"could not reload configs: {e}")
        # swap in the SD-backed client for every generate_image call site
        if self._sd is not None:
            self._api.ImageClient = lambda cfg=None: SDClient(self._sd)

    # ------------------------------------------------------------------
    # assets
    # ------------------------------------------------------------------

    @property
    def asset_mounts(self):
        """Serve the game's web UI and its image cache from the vendored
        copy: /ext-assets/gilded_hour/www/index.html and
        /ext-assets/gilded_hour/images/<file>."""
        mounts = {}
        base = getattr(self, "_game_path", None)
        if base:
            static_dir = os.path.join(base, "static")
            img_dir = os.path.join(base, "state", "images")
            if os.path.isdir(static_dir):
                mounts["www"] = static_dir
            if os.path.isdir(img_dir):
                mounts["images"] = img_dir
        return mounts

    # ------------------------------------------------------------------
    # webui routes (the /api/ext/gilded_hour/... surface)
    # ------------------------------------------------------------------

    @webui.route("state")
    async def _route_state(self, body=None, query=None):
        if not self._house:
            return self.result({"error": self._load_error or "The Gilded Hour is still loading."})
        return self.result(self._house.snapshot())

    @webui.route("call", method="POST")
    async def _route_call(self, body=None, query=None):
        """Single entry for every standalone /api/... route.

        The frontend sends {path: '/api/hire', body: {...}}; dispatch()
        returns (code, payload) exactly as Handler.do_POST did. The harness
        wraps the payload in its {data, success} envelope, so the frontend
        unwraps once (data.data)."""
        if not self._house:
            return self.result({"ok": False, "error": self._load_error or "The Gilded Hour is still loading."})
        body = body or {}
        path = body.get("path") or ""
        inner = body.get("body") or {}
        if not isinstance(inner, dict):
            inner = {}
        code, payload = await asyncio.to_thread(self._api.dispatch, self._house, path, inner)
        return self.result(payload)

    @webui.route("import", method="POST")
    async def _route_import(self, body=None, query=None):
        """Raw-bytes card import. The harness JSON-decodes the request body
        first, so the frontend posts the file bytes as a JSON string:
        {name, data_b64}. dispatch_import() returns (code, payload)."""
        import base64
        if not self._house:
            return self.result({"ok": False, "error": self._load_error or "The Gilded Hour is still loading."})
        body = body or {}
        name = body.get("name") or "card.png"
        try:
            data = base64.b64decode(body.get("data_b64") or "")
        except Exception:
            data = b""
        code, payload = await asyncio.to_thread(self._api.dispatch_import, self._house, name, data)
        return self.result(payload)

    @webui.route("version")
    async def _route_version(self, body=None, query=None):
        return self.result({"version": MODULE_VERSION, "ready": bool(self._house),
                            "error": self._load_error,
                            "images": "sd_module" if self._sd else "off"})
