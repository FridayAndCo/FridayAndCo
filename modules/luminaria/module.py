#!/usr/bin/env python3

# Luminaria SUD - OpenLumara module.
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
"""module.py - Luminaria SUD as an OpenLumara module.

The game itself (engine.py, luminaria.py, ...) lives in a LuminariaSUD
repo and is loaded from there at startup - this module is a pure adapter:

  * the WEB UI: the game's own static/index.html is served from the repo
    via an asset mount (/ext-assets/luminaria/www/index.html) and its
    /api/... calls are answered by the @webui.route handlers below
    (/api/ext/luminaria/...). The frontend carries a tiny fetch adapter
    that rewrites + unwraps only in module mode, so the same index.html
    works standalone and in the harness. Multiplayer is NOT part of the
    module: the launch screen's /api/mode call always resolves to single.

  * the TERMINAL: the AI plays through the luminaria_* tools, which wrap
    the engine's own tool dispatch (tools.py) - the engine rolls every
    die and stays authoritative.

  * IMAGES: a three-tier chain - the Stable Diffusion module (if present)
    first, then a plain A1111-compatible server (module setting), then
    silent no-images mode (the game is built to degrade without images).
    Generated images land in the game repo's state/images and are served
    from there, so the standalone server and the module share one cache.

The game runs as a single actor (same model as api.py): one worker thread
drives Game.process_command while route handlers poll a QueueIO sink, so
blocking sub-loops (combat prompts, conversations) never stall the web UI.
"""

import core
import channels.webui.api as webui

import asyncio
import hashlib
import importlib.util
import json
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path

MODULE_VERSION = "0.1.0"

# The game's modules, in dependency order. The game code does flat imports
# (import engine as E, import tools as T, ...), so each one must be
# registered in sys.modules under its canonical name before the next loads.
_GAME_MODULES = ("io_layer", "ui", "llm", "tools", "quests_gen", "engine", "image_gen", "minimap", "luminaria")


class LuminariaModule(core.module.Module):
    """Luminaria SUD - a deterministic dungeon crawler with LLM narration.

    Play it in the browser: the Luminaria sidebar tab opens the game's own
    web UI (Ultima-style panels, combat, shops, quests, image generation).
    Or play it in the terminal: the AI drives the engine through the
    luminaria_scene / luminaria_move / luminaria_act tools and voices the
    outcomes. The engine is always authoritative - it rolls every die."""

    category = "games"

    settings = {
        "game_path": {
            "type": "text",
            "description": "(Advanced / maintainer) The module is self-contained - the game ships in "
                           "<this module>/game. Leave this empty unless you are deliberately pointing at "
                           "an external LuminariaSUD checkout.",
            "default": "",
        },
        "image_mode": {
            "type": "select",
            "description": "Where images come from. 'auto' = the Stable Diffusion module when present, "
                           "else the A1111-compatible server below. 'off' = no images (the game plays fine without).",
            "options": {
                "auto": "SD module first, A1111 fallback",
                "sd_module": "Stable Diffusion module only",
                "a1111": "A1111-compatible server only",
                "off": "No image generation",
            },
            "default": "auto",
        },
        "image_api_url": {
            "type": "text",
            "description": "A1111-compatible server URL for the fallback tier (e.g. http://127.0.0.1:7860). "
                           "Used only when image_mode allows it and the SD module is absent.",
            "default": "",
        },
        "llm_api_url": {
            "type": "text",
            "description": "Optional OpenAI-compatible endpoint for the game's OWN narration. Leave empty to "
                           "use your OpenLumara instance's own endpoint (the one the AI uses). Set this only to "
                           "give the narrator a different model.",
            "default": "",
        },
        "llm_model": {
            "type": "text",
            "description": "Model name for the narration endpoint above.",
            "default": "",
        },
        "llm_api_key": {
            "type": "text",
            "description": "API key for the narration endpoint above.",
            "default": "none",
        },
        "narrate": {
            "description": "LLM narration for the game's own event prose (the engine resolves everything either way).",
            "default": True,
        },
    }

    # ------------------------------------------------------------------
    #   lifecycle
    # ------------------------------------------------------------------

    async def on_ready(self):
        self._lock = threading.RLock()       # guards GAME mutation + snapshot reads
        self._gate = threading.Lock()        # guards the busy flag only
        self._busy = False
        self._jobs = queue.Queue()
        self._qio = None
        self._game = None
        self._mods = {}
        self._game_path = None
        self._load_error = None
        self._last_snapshot = None
        self._img_cfg = None
        self._sd = None
        self._image_tier = "off"
        self._stop = False

        try:
            self._load_game()
        except Exception as e:
            self._load_error = core.detail_error(e)
            self.channel.log(self.name, f"game failed to load: {self._load_error}")

        if self._game is not None:
            threading.Thread(target=self._worker_loop, daemon=True,
                             name="luminaria-worker").start()
            try:
                notice = self._game.narration_notice()
                if notice:
                    self._qio.emit("warn", notice)
            except Exception:
                pass

        self._resolve_image_tier()
        self.channel.log(self.name,
                         f"v{MODULE_VERSION} ready - game: "
                         f"{'ok (' + str(self._game_path) + ')' if self._game else 'FAILED: ' + str(self._load_error)}, "
                         f"images: {self._image_tier}")

    async def on_shutdown(self):
        self._stop = True
        try:
            self._jobs.put(None)   # release the worker thread
        except Exception:
            pass

    # ------------------------------------------------------------------
    #   game loading (the flat-name import dance)
    # ------------------------------------------------------------------

    def _find_game_path(self):
        # OpenLumara modules must be SELF-CONTAINED: the game lives in
        # <module>/game (vendored from the repo via sync_game.py). We do NOT
        # fall back to an external repo - user content may only load from
        # inside user_modules/.
        here = os.path.dirname(os.path.abspath(__file__))
        vendored = os.path.join(here, "game")
        if (os.path.isfile(os.path.join(vendored, "engine.py"))
                and os.path.isdir(os.path.join(vendored, "data"))):
            return vendored
        raise FileNotFoundError(
            "vendored game not found at " + vendored +
            " - run sync_game.py from the LuminariaSUD repo to populate it")

    def _load_game(self):
        base = self._find_game_path()
        self._game_path = base

        # Load the game's modules under their canonical flat names, in
        # dependency order. The game code does flat imports, so each module
        # must sit in sys.modules before the next one loads.
        for name in _GAME_MODULES:
            if name in sys.modules:
                existing = os.path.abspath(
                    getattr(sys.modules[name], "__file__", "") or "")
                if not existing.startswith(os.path.abspath(base)):
                    raise RuntimeError(
                        f"'{name}' is already imported from another location "
                        f"({existing}); refusing to hijack it")
                continue
            path = os.path.join(base, name + ".py")
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            try:
                spec.loader.exec_module(mod)
            except Exception:
                del sys.modules[name]
                raise
            self._mods[name] = mod

        ig = self._mods["image_gen"]
        ui = self._mods["ui"]
        L = self._mods["luminaria"]

        # image_gen.py resolves its paths against the CWD; the harness CWD
        # is the harness root, not the game repo. Re-point: the art config
        # comes from the repo's data/, the cache lives in the repo's
        # state/images (shared with the standalone server), and the
        # A1111 plumbing config is module-owned (written from settings).
        ig.CACHE_DIR = Path(base) / "state" / "images"
        ig.BG_INDEX_FILE = ig.CACHE_DIR / "bg_index.json"
        ig.CONFIG_FILE = Path(os.path.dirname(os.path.abspath(__file__))) / "image_gen_config.json"
        os.makedirs(ig.CACHE_DIR, exist_ok=True)

        try:
            self._img_cfg = json.loads(
                (Path(base) / "data" / "image_gen_config.json").read_text())
        except Exception:
            self._img_cfg = None

        # config: the repo's config.json, overridden by module settings.
        # If no explicit llm_api_url is set, fall back to the HARNESS's own
        # OpenAI-compatible endpoint (core.config api.url) - it is already
        # proven reachable and is the natural narrator for a module running
        # inside OpenLumara. Without this, the game's config.json placeholder
        # (xxx) leaves llm_ready False and narration silently off; worse, the
        # conversation path calls llm.chat() unconditionally and would block on
        # a dead endpoint.
        cfg = L.load_cfg()
        url = (self.config.get("llm_api_url") or "").strip()
        if not url:
            try:
                import core
                api = core.config.get("api", {}) or {}
                url = (api.get("url") or "").strip()
                if url and "xxx" not in url.lower():
                    # ensure an OpenAI-compatible /v1 base
                    if not url.rstrip("/").endswith("/v1"):
                        url = url.rstrip("/") + "/v1"
                    cfg["api_url"] = url
                    cfg["model"] = (self.config.get("llm_model") or "").strip() \
                        or (core.config.get("model", {}) or {}).get("name", "") \
                        or cfg.get("model", "")
                    cfg["api_key"] = (api.get("key") or "none")
                    self.channel.log(self.name,
                                     f"LLM: using harness endpoint {url} "
                                     f"(model {cfg['model']})")
            except Exception:
                pass
        if url and (self.config.get("llm_api_url") or "").strip():
            cfg["api_url"] = url
            cfg["model"] = (self.config.get("llm_model") or "").strip() or cfg.get("model", "")
            cfg["api_key"] = (self.config.get("llm_api_key") or "").strip() or "none"
        cfg["narrate"] = bool(self.config.get("narrate", True))

        # the actor model (same as api.py): one QueueIO sink, one worker
        self._qio = self._mods["io_layer"].QueueIO()
        ui.set_sink(self._qio)
        self._game = L.Game(cfg)
        self._qio.pre_prompt_hook = self._publish_snapshot

    def _resolve_image_tier(self):
        """Decide where images come from, and keep the module-owned A1111
        config in sync with the settings."""
        mode = (self.config.get("image_mode") or "auto").lower()
        url = (self.config.get("image_api_url") or "").strip()

        # keep image_gen's plumbing config honest (load_config() returns
        # None when disabled, which is exactly the 'off' behaviour)
        try:
            with open(self._mods["image_gen"].CONFIG_FILE, "w") as f:
                json.dump({"enabled": bool(url) and mode in ("auto", "a1111"),
                           "api_url": url or "http://127.0.0.1:7860"}, f, indent=1)
        except Exception as e:
            self.channel.log(self.name, f"could not write image_gen config: {e}")

        self._sd = None
        if mode in ("auto", "sd_module"):
            self._sd = self._find_sd_module()
        if self._sd is not None:
            self._image_tier = "sd_module"
        elif mode in ("auto", "a1111") and url:
            self._image_tier = "a1111"
        else:
            self._image_tier = "off"

    def _find_sd_module(self):
        mods = getattr(self.manager, "modules", None) or {}
        for key in ("stable_diffusion", "stable_diffusion_module"):
            m = mods.get(key)
            if m is not None and hasattr(m, "_generate_image_internal"):
                return m
        # any module exposing the internal generator will do
        for m in mods.values():
            if hasattr(m, "_generate_image_internal") and hasattr(m, "config"):
                return m
        return None

    @property
    def asset_mounts(self):
        """Serve the game's web UI and its image cache straight out of the
        repo: /ext-assets/luminaria/www/index.html and
        /ext-assets/luminaria/images/<file>. No copies, no drift - editing
        the repo is editing the module.

        The 'static' mount mirrors 'www' so the game's own <script src="/static/...">
        tags (music.js, sfx.js) resolve under the harness too: the page can rewrite
        /static/ -> /ext-assets/luminaria/static/ in module mode."""
        mounts = {}
        base = getattr(self, "_game_path", None)
        if base:
            static_dir = os.path.join(base, "static")
            img_dir = os.path.join(base, "state", "images")
            if os.path.isdir(static_dir):
                mounts["www"] = static_dir
                mounts["static"] = static_dir
            if os.path.isdir(img_dir):
                mounts["images"] = img_dir
        return mounts

    # ------------------------------------------------------------------
    #   the actor (worker thread + snapshot, ported from api.py)
    # ------------------------------------------------------------------

    def _worker_loop(self):
        while True:
            text = self._jobs.get()
            if text is None or self._stop:
                return
            self._busy = True
            try:
                with self._lock:
                    self._game.process_command(text)
            except Exception as e:   # never let the actor die on a bad command
                try:
                    self._qio.emit("bad", f"(module error: {e})")
                except Exception:
                    pass
            finally:
                self._busy = False
            self._jobs.task_done()

    def _publish_snapshot(self):
        try:
            self._last_snapshot = self._game.snapshot()
        except Exception:
            pass

    def _snapshot_safe(self):
        if self._lock.acquire(blocking=False):
            try:
                self._last_snapshot = self._game.snapshot()
            except Exception as e:
                try:
                    self._qio.emit("bad", f"(snapshot error: {e})")
                except Exception:
                    pass
            finally:
                self._lock.release()
        return self._last_snapshot

    def _tool_guard(self):
        """Non-blocking entry check for the terminal tools + /command:
        the engine is single-threaded, so a tool must NEVER block the event
        loop waiting on the worker."""
        if self._game is None:
            return False, self._load_error or "Luminaria is not running."
        if self._busy or (self._qio is not None and self._qio.awaiting_prompt):
            return False, ("The game is mid-command (the web UI may be driving "
                           "it). Try again in a moment.")
        if not self._lock.acquire(blocking=False):
            return False, "The game is busy. Try again in a moment."
        return True, None

    # ------------------------------------------------------------------
    #   webui routes (the /api/ext/luminaria/... surface)
    # ------------------------------------------------------------------

    @webui.route("state")
    async def _route_state(self, body=None, query=None):
        if not self._game:
            return self.result({"error": self._load_error or "Luminaria is still loading.",
                                "snapshot": None, "busy": False, "awaiting_prompt": False,
                                "prompt": None, "mode": "single", "party_size": 1,
                                "image_gen_enabled": False})
        return self.result({
            "snapshot": self._snapshot_safe(),
            "busy": self._busy,
            "awaiting_prompt": self._qio.awaiting_prompt,
            "prompt": self._qio._prompt_text if self._qio.awaiting_prompt else None,
            "mode": "single",
            "party_size": 1,
            "image_gen_enabled": self._image_tier != "off",
        })

    @webui.route("ping")
    async def _route_ping(self, body=None, query=None):
        """diagnostic probe: confirms the module is registered and the ext
        route is reachable, and reports the module's live state."""
        import time
        return self.result({
            "pong": True,
            "module_version": MODULE_VERSION,
            "game_loaded": self._game is not None,
            "load_error": self._load_error,
            "image_tier": self._image_tier,
            "busy": self._busy,
            "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        })

    @webui.route("events")
    async def _route_events(self, body=None, query=None):
        if not self._game:
            return self.result({"events": [], "cursor": 0, "busy": False,
                                "awaiting_prompt": False, "prompt": None,
                                "mode": "single", "party_size": 1,
                                "image_gen_enabled": False, "snapshot": None})
        try:
            cursor = int((query or {}).get("cursor", 0))
        except (TypeError, ValueError):
            cursor = 0
        evs, new_cursor = self._qio.poll(cursor)
        return self.result({
            "events": evs,
            "cursor": new_cursor,
            "busy": self._busy,
            "awaiting_prompt": self._qio.awaiting_prompt,
            "prompt": self._qio._prompt_text if self._qio.awaiting_prompt else None,
            "mode": "single",
            "party_size": 1,
            "image_gen_enabled": self._image_tier != "off",
            "snapshot": self._snapshot_safe(),
        })

    @webui.route("command", method="POST")
    async def _route_command(self, body=None, query=None):
        text = ((body or {}).get("text") or "").strip()
        if not text:
            return self.result({"error": "empty command"}, success=False)
        if not self._game:
            return self.result({"error": self._load_error or "not loaded"}, success=False)
        with self._gate:
            if self._busy:
                # the frontend fetch adapter maps this back to a 409
                return self.result({"busy": True})
            self._busy = True
        self._jobs.put(text)
        return self.result({"started": True, "text": text})

    @webui.route("answer", method="POST")
    async def _route_answer(self, body=None, query=None):
        if not self._qio or not self._qio.awaiting_prompt:
            return self.result({"error": "no prompt is waiting"}, success=False)
        self._qio.answer_prompt(((body or {}).get("text") or "").strip())
        return self.result({"answered": True})

    @webui.route("reset", method="POST")
    async def _route_reset(self, body=None, query=None):
        if not self._game:
            return self.result({"error": "not loaded"}, success=False)
        with self._gate:
            if self._busy:
                return self.result({"busy": True}, success=False)
            self._busy = True
        try:
            with self._lock:
                game = self._game
                game.eng.reset_game()
                game.insight = game.insight_max
                game.last_narration = None
                self._qio.emit("say", "The world dissolves and reknits itself at the Temple of Radiance.")
                snap = game.snapshot()
        finally:
            self._busy = False
        return self.result({"reset": True, "snapshot": snap})

    @webui.route("mode", method="POST")
    async def _route_mode(self, body=None, query=None):
        """The launch screen POSTs here even for single-player. Multiplayer
        is not part of the module - this always resolves to single."""
        if not self._game:
            return self.result({"error": "not loaded"}, success=False)
        with self._gate:
            if self._busy:
                return self.result({"busy": True}, success=False)
        snap = self._snapshot_safe()
        if snap is None:
            try:
                with self._lock:
                    snap = self._game.snapshot()
            except Exception:
                snap = None
        return self.result({"mode": "single", "party_size": 1, "snapshot": snap})

    @webui.route("setup/status")
    async def _route_setup_status(self, body=None, query=None):
        # In module mode the harness settings panel IS the config surface -
        # the first-run wizard is a standalone-only concern.
        return self.result({"needs_setup": False})

    @webui.route("setup/test", method="POST")
    async def _route_setup_test(self, body=None, query=None):
        return self.result({"ok": True,
                            "message": "Narration settings live in the module's settings panel."})

    @webui.route("setup/save", method="POST")
    async def _route_setup_save(self, body=None, query=None):
        return self.result({"saved": True})

    def _game_version(self):
        """The game's version, parsed from the repo's own index.html header
        marker (the same marker api.py's FastAPI version tracks) - derived,
        never hardcoded here (the v0.7.25 lesson)."""
        try:
            text = (Path(self._game_path) / "static" / "index.html").read_text(encoding="utf-8")
            m = re.search(r'<span class="sub">v([\d.]+)</span>', text)
            if m:
                return m.group(1)
        except Exception:
            pass
        return "unknown"

    @webui.route("version")
    async def _route_version(self, body=None, query=None):
        return self.result({"version": self._game_version(),
                            "module_version": MODULE_VERSION,
                            "game_path": getattr(self, "_game_path", "")})

    # ---- images ----

    def _npc_visual(self, name):
        """(description, traits) for an NPC by name: npcs.json first, then
        the world's Provider roster, then the Caller's hirelings (the same
        fallback chain as api.py's _find_npc_visual)."""
        target = (name or "").lower().strip()
        if not target:
            return "", ""
        try:
            npcs = json.loads((Path(self._game_path) / "data" / "npcs.json").read_text())
        except Exception:
            npcs = {}
        for npc in (npcs or {}).values():
            if (npc.get("name") or "").lower().strip() == target:
                traits = npc.get("traits") or []
                return npc.get("description", ""), (", ".join(traits) if traits else "")
        eng = getattr(self._game, "eng", None)
        world = getattr(eng, "world", None)
        for prov in (getattr(world, "providers", None) or []):
            if (prov.get("name") or "").lower().strip() == target:
                traits = prov.get("traits") or []
                return prov.get("description", ""), (", ".join(traits) if traits else "")
        player = getattr(eng, "player", None)
        if player is not None:
            for h in (player.data.get("hirelings") or []):
                if (h.get("name") or "").lower().strip() == target:
                    role = h.get("role", "")
                    return h.get("appearance", ""), (role or "")
        # v0.8.19: procedural peasants live in world.town_rooms[*]._npc_keys
        # as dicts - nowhere in npcs.json, providers, or hirelings.
        if world is not None:
            for _rid, _room in (getattr(world, "town_rooms", None) or {}).items():
                for _npc in (_room.get("_npc_keys") or {}).values():
                    if isinstance(_npc, dict):
                        npc_nm = (_npc.get("name") or "").lower().strip()
                    else:
                        npc_nm = (getattr(_npc, "name", "") or "").lower().strip()
                    if npc_nm == target:
                        if isinstance(_npc, dict):
                            desc = _npc.get("description", "") or ""
                            traits = _npc.get("traits", None) or []
                        else:
                            desc = getattr(_npc, "description", "") or ""
                            traits = getattr(_npc, "traits", None) or []
                        traits_str = ", ".join(traits) if isinstance(traits, (list, tuple)) else str(traits)
                        return desc, traits_str
        return "", ""

    def _build_image_prompt(self, body):
        """(prompt, negative, resolution, error). Deterministic in module
        mode: the repo's default prompts + NPC data carry the art direction
        (no LLM prompt-engineering round-trip)."""
        cfg = self._img_cfg or {}
        prompts = cfg.get("default_prompts") or {}
        negatives = cfg.get("negative_prompts") or {}
        resolutions = cfg.get("resolution") or {}
        itype = (body.get("type") or "").strip()
        req_prompt = (body.get("prompt") or "").strip()

        if itype == "background":
            prompt = req_prompt or prompts.get(
                "background", "A medieval dark fantasy environment, atmospheric lighting, "
                              "detailed architecture, no characters or monsters, painterly style.")
            if not req_prompt:
                ctx = (body.get("room_context") or "").strip()
                if ctx:
                    prompt = ctx[:200].rstrip(".") + ". " + prompt
            return prompt, negatives.get("background", ""), resolutions.get("background", [1024, 576]), None
        if itype == "npc":
            name = (body.get("npc_name") or "").strip()
            desc, _traits = self._npc_visual(name)
            if req_prompt:
                prompt = req_prompt
            elif desc:
                prompt = f"{desc}. {name}. Dark fantasy portrait, painterly style."
            else:
                prompt = prompts.get("npc_portrait",
                                     "A detailed character portrait in fantasy style, vertical composition.")
            return prompt, negatives.get("all", ""), resolutions.get("npc_portrait", [512, 768]), None
        if itype == "monster":
            name = (body.get("monster_name") or "").strip()
            if req_prompt:
                prompt = req_prompt
            elif name:
                prompt = f"A detailed depiction of a {name}. Dark fantasy monster portrait, painterly style."
            else:
                prompt = prompts.get("monster_portrait", "A menacing monster portrait, dark fantasy style.")
            return prompt, negatives.get("all", ""), resolutions.get("monster_portrait", [512, 768]), None
        if itype == "player":
            return (req_prompt or prompts.get("player_portrait",
                                              "A detailed character portrait in fantasy style.")), \
                   negatives.get("all", ""), resolutions.get("player_portrait", [768, 768]), None
        if itype == "item":
            item = (body.get("item_name") or req_prompt or "").strip()
            if not item:
                return None, None, None, "No item name given."
            template = prompts.get(
                "item_icon",
                "A single {item}, centered, painted fantasy illustration, "
                "dark fantasy item art, hand painted, clean dark background.")
            prompt = template.replace("{item}", item)
            seed = body.get("seed")
            if isinstance(seed, int) and seed >= 0:
                prompt += f" [variant {seed}]"
            return prompt, negatives.get("item", negatives.get("all", "")), \
                   resolutions.get("item_icon", [384, 384]), None
        return None, None, None, f"Unknown image type: {itype}"

    def _save_image(self, prompt, img_bytes):
        """Write generated bytes under the prompt's md5 cache name (the same
        scheme image_gen.py uses, so standalone + module share one cache)."""
        h = hashlib.md5(prompt.encode()).hexdigest()[:12]
        img_dir = os.path.join(self._game_path, "state", "images")
        os.makedirs(img_dir, exist_ok=True)
        path = os.path.join(img_dir, f"{h}.png")
        with open(path, "wb") as f:
            f.write(img_bytes)
        return path

    async def _generate_bytes(self, prompt, negative, resolution, steps, cfg_scale):
        """The fallback chain. Returns (image_path, error)."""
        if self._image_tier == "sd_module" and self._sd is not None:
            w, h = (resolution or [512, 512])[:2]
            out = await self._sd._generate_image_internal(
                prompt, negative, steps=steps, width=int(w), height=int(h),
                cfg_scale=cfg_scale, sampler_name="", seed=-1)
            # tolerate both module variants: (bytes, err) and (filename, err)
            data, err = out if isinstance(out, tuple) else (None, str(out))
            if err:
                return None, f"SD module: {err}"
            if isinstance(data, (bytes, bytearray)):
                return self._save_image(prompt, bytes(data)), None
            fn = str(data)
            out_dir = getattr(self._sd, "output_dir", "") or ""
            fpath = os.path.join(out_dir, fn)
            if not os.path.isfile(fpath):
                return None, "SD module returned a filename that isn't on disk"
            with open(fpath, "rb") as f:
                return self._save_image(prompt, f.read()), None
        if self._image_tier == "a1111":
            # image_gen.generate_image is synchronous urllib - keep the
            # event loop free while it runs.
            res = await asyncio.to_thread(
                self._mods["image_gen"].generate_image,
                prompt, negative, resolution, steps, cfg_scale)
            if res.get("success"):
                return res.get("image_path"), None
            return None, res.get("error", "A1111 generation failed")
        return None, "image generation is off"

    @webui.route("image/generate", method="POST")
    async def _route_image_generate(self, body=None, query=None):
        body = body or {}
        if not self._game:
            return self.result({"success": False, "error": "game not loaded"})
        if self._image_tier == "off":
            return self.result({"success": False,
                                "error": "Image generation is off (module settings: image_mode / image_api_url)."})
        prompt, neg, res, err = self._build_image_prompt(body)
        if err:
            return self.result({"success": False, "error": err})
        cfg = self._img_cfg or {}
        steps = cfg.get("steps", 8)
        cfg_scale = cfg.get("cfg_scale", 1.0)

        itype = (body.get("type") or "").strip()
        bg_key = (body.get("bg_key") or "").strip()
        ig = self._mods["image_gen"]
        if itype == "background" and bg_key:
            cached = ig.get_cached_background(bg_key)
            if cached:
                fname = os.path.basename(cached)
                return self.result({"success": True, "image_path": cached,
                                    "image_url": f"/ext-assets/luminaria/images/{fname}?t={int(time.time())}",
                                    "cached": True})

        path, err = await self._generate_bytes(prompt, neg, res, steps, cfg_scale)
        if err or not path:
            return self.result({"success": False, "error": err or "generation failed"})
        out = {"success": True, "image_path": path,
               "image_url": f"/ext-assets/luminaria/images/{os.path.basename(path)}?t={int(time.time())}"}
        if itype == "background" and bg_key:
            try:
                stored = ig.set_cached_background(bg_key, path)
                out["image_url"] = f"/ext-assets/luminaria/images/{os.path.basename(stored)}?t={int(time.time())}"
            except Exception as e:
                self.channel.log(self.name, f"could not cache background under {bg_key}: {e}")
        if itype == "player":
            # a successful player portrait doubles as a self-description
            try:
                self._game.eng.player.data["appearance"] = prompt.strip()
                self._game.eng.player.save()
            except Exception:
                pass
        return self.result(out)

    @webui.route("image/cached")
    async def _route_image_cached(self, body=None, query=None):
        prompt = (query or {}).get("prompt", "")
        path = self._mods["image_gen"].get_cached_image(prompt)
        return self.result({"cached": path is not None, "path": path})

    @webui.route("image/clear", method="POST")
    async def _route_image_clear(self, body=None, query=None):
        self._mods["image_gen"].clear_cache()
        return self.result({"success": True})

    @webui.route("image/clear_bg", method="POST")
    async def _route_image_clear_bg(self, body=None, query=None):
        key = ((body or {}).get("bg_key") or "").strip()
        if not key:
            return self.result({"success": False, "error": "no bg_key"})
        self._mods["image_gen"].clear_background(key)
        return self.result({"success": True})

    # ------------------------------------------------------------------
    #   terminal play (the AI drives the engine through these)
    # ------------------------------------------------------------------

    @core.module.tool
    async def luminaria_scene(self):
        """Look around in Luminaria SUD. Returns the current room (name, description, exits), who and what is present, the room's contents and weather. Call this first, and again after every move."""
        ok, err = self._tool_guard()
        if not ok:
            return self.result(err, success=False)
        try:
            ctx = self._game.eng.get_scene_context()
            ctx.pop("lore_grounding", None)
            return self.result(ctx)
        except Exception as e:
            return self.result(f"Engine error: {e}", success=False)
        finally:
            self._lock.release()

    @core.module.tool
    async def luminaria_move(self, direction: str):
        """Move in Luminaria SUD. direction is one of: north, south, east, west, up, down. The engine is authoritative - it decides what you find, what ambushes you, and what the move costs. Returns the move outcome plus the new scene."""
        ok, err = self._tool_guard()
        if not ok:
            return self.result(err, success=False)
        try:
            res = self._game.eng.move_player((direction or "").strip().title())
            ctx = self._game.eng.get_scene_context()
            ctx.pop("lore_grounding", None)
            return self.result({"move": res, "scene": ctx})
        except Exception as e:
            return self.result(f"Engine error: {e}", success=False)
        finally:
            self._lock.release()

    @core.module.tool
    async def luminaria_act(self, action: str, args: str = "{}"):
        """Perform an engine action in Luminaria SUD. The engine rolls every die and is authoritative - you voice the outcome, you never decide it.

        Args:
            action: one of: talk_to_npc, search_traps, disarm_trap, interact_environment, clear_obstacle, seal_entrance, open_container, search_corpse, discard_item, scan_magic, browse_shop, buy_item, sell_item, roll_dice, quest_status, accept_quest, decline_quest, abandon_quest, resolve_choice, lore_answer, apply_virtue_event, resolve_parley
            args: a JSON object of arguments for the action (e.g. '{"item": "Torch", "quantity": 2}'); pass '{}' for actions that take none. resolve_parley takes '{"approach": "...", "gold_offered": 0}' and ends a fight without a blow - call it exactly once."""
        ok, err = self._tool_guard()
        if not ok:
            return self.result(err, success=False)
        try:
            if isinstance(args, dict):
                parsed = args
            else:
                parsed = json.loads(args or "{}")
            run = self._mods["tools"].dispatch(self._game.eng)
            return self.result(run(action, parsed))
        except Exception as e:
            return self.result(f"Engine error: {e}", success=False)
        finally:
            self._lock.release()

    async def on_system_prompt(self):
        if self._game is None:
            return None
        status = ""
        ok, _err = self._tool_guard()
        if ok:
            try:
                p = self._game.eng.player.data
                ctx = self._game.eng.get_scene_context()
                status = (f" Current state: {ctx.get('room_name', '?')} | "
                          f"HP {p.get('hp')}/{p.get('max_hp')} | "
                          f"gold {p.get('gold', 0)} | virtue {p.get('virtue', 0)}.")
            except Exception:
                status = ""
            finally:
                self._lock.release()
        return (
            "LUMINARIA SUD is running as a module and the user can ask you to play it.\n"
            "- luminaria_scene(): look around (call it first, and after every move).\n"
            "- luminaria_move(direction): north/south/east/west/up/down.\n"
            "- luminaria_act(action, args): engine actions (talk_to_npc, open_container, "
            "browse_shop, buy_item, quest_status, resolve_parley, ... - see the tool docs).\n"
            "The ENGINE is authoritative: it rolls every die and decides every outcome. "
            "You voice the world - narrate outcomes vividly in a dark-fantasy register, but "
            "never invent mechanical results the engine did not produce. Full combat and "
            "the complete command set are best played in the browser (the Luminaria sidebar "
            "tab opens the game); your tools cover exploration, social and shop/quest play."
            + status
        )

    # ------------------------------------------------------------------
    #   user command
    # ------------------------------------------------------------------

    @core.module.command("luminaria", help={
        "": "Luminaria SUD status (room, HP, gold, virtue)",
        "reset": "abandon the run and start over at the Temple of Radiance",
    })
    async def luminaria_command(self, args: list):
        if self._game is None:
            return "Luminaria is not running: " + str(self._load_error or "unknown error")
        sub = (args[0].lower() if args else "")
        if sub == "reset":
            with self._gate:
                if self._busy:
                    return "The game is mid-command - try again in a moment."
                self._busy = True
            try:
                with self._lock:
                    self._game.eng.reset_game()
                    self._game.insight = self._game.insight_max
                    self._game.last_narration = None
                    self._qio.emit("say", "The world dissolves and reknits itself at the Temple of Radiance.")
            finally:
                self._busy = False
            return "The world dissolves and reknits itself at the Temple of Radiance."
        ok, err = self._tool_guard()
        if not ok:
            return err
        try:
            p = self._game.eng.player.data
            ctx = self._game.eng.get_scene_context()
            return (f"Luminaria SUD | {ctx.get('room_name', '?')} | "
                    f"HP {p.get('hp')}/{p.get('max_hp')} | "
                    f"gold {p.get('gold', 0)} | virtue {p.get('virtue', 0)} | "
                    f"images: {self._image_tier}")
        except Exception as e:
            return f"Engine error: {e}"
        finally:
            self._lock.release()
