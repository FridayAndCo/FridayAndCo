"""HTTP layer for the wrapped-web frontend. Stdlib only.

Serves the static frontend and a small JSON API over the authoritative
engine. Every mechanical outcome comes from the engine; the frontend only
renders what the API returns.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import hashlib

from .engine import (GameEngine, STANCE_LABEL, TALK_OPTIONS,
                     CONCEPT_BRIEF)
from . import prompts
from .voices import voice_block
from .imagegen import ImageClient, ImageError, load_config as load_image_config
from .llm import LLMClient, LLMError, load_config as load_llm_config

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
DEFAULT_STATE_DIR = Path(__file__).resolve().parent.parent / "state"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
}


def _parse_moment(text):
    """Parse the strict SCENE:/1./2./3. format the moment prompt demands;
    tolerant of a model that forgets the SCENE label but keeps the numbers.
    Returns (scene_or_None, [options]). Anything unparseable falls back to
    the house text - the engine never depends on the machine."""
    scene = None
    options = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith("SCENE:"):
            scene = line.split(":", 1)[1].strip()
        elif len(line) > 1 and line[0] in "123" and line[1] in ".)":
            options.append(line[2:].strip())
        elif scene is None and not options and not line[0].isdigit():
            scene = line
    return scene, [o for o in options if o]


class HouseState:
    def __init__(self, seed=None, state_dir=None):
        self.lock = threading.RLock()
        root = state_dir or str(DEFAULT_STATE_DIR)
        if (Path(root) / "save.json").exists():
            self.engine = GameEngine.load(root)   # continue the save (migrated if old)
        else:
            self.engine = GameEngine(state_dir=root)
            self.engine.new_game(seed=seed)
        self.images_dir = Path(self.engine.root) / "images"
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self._manifest_path = self.images_dir / "manifest.json"
        self._image_manifest = self._load_manifest()
        self.image_config = load_image_config()
        self._apply_style_suffix()
        self.llm_config = load_llm_config()
        self.sessions_dir = Path(self.engine.root) / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def snapshot(self):
        with self.lock:
            e = self.engine
            st = e.state
            return {
                "status": {
                    "day": st["day"], "cash": st["cash"], "rep": st["rep"],
                    "prestige": st["prestige"], "max_prestige": e.MAX_PRESTIGE,
                    "won": st["won"], "staff_cap": e.staff_cap(),
                    "rooms": st.get("rooms", 0), "room_cost": e.room_cost(),
                    "talks_left": e.TALKS_PER_EVENING - st["talks_used"],
                    "hot": st["hot"], "events": st["events"][:12],
                    "bills_tonight": e.bill_nights_left() == 0,
                    "bill_nights_left": e.bill_nights_left(),
                    # committed-night phase: false = planning (prep freely),
                    # true = the night has begun (no prep, nav locked)
                    "night_open": st.get("night_open", False),
                    "upkeep": e.upkeep_breakdown(),
                    "talk_options": [{"id": k, "label": v["label"], "desc": v["desc"]}
                                     for k, v in TALK_OPTIONS.items()],
                    "stages": e.STAGES,
                    "wages_owed": sum(g["wages_owed"] for g in st["staff"]),
                    "quit_spirit": e.SPIRIT_QUIT, "warn_spirit": e.SPIRIT_WARN,
                    "salon_cost": e.SALON_COST,
                    # mirrored into status so the frontend can read them off
                    # S.status like the rest of the per-evening numbers (these
                    # were top-level only, so S.status.X came back undefined -
                    # image gen always showed "off", Date showed Sundefined)
                    "image_enabled": HOUSE.image_enabled() if HOUSE else False,
                    "llm_enabled": HOUSE.llm_enabled() if HOUSE else False,
                    "config_errors": self._config_errors(),
                    "vocab": {"hair": e.data["appearance"]["hair"],
                              "chest": e.data["appearance"]["chest"],
                              "face": e.data["appearance"]["face"],
                              "body": e.data["appearance"]["body"],
                              "height": e.data["appearance"].get("height", []),
                              "height": e.data["appearance"].get("height", []),
                              "heritage": e.data["appearance"]["heritage"],
                              "traits": e.data["personas"]["traits"],
                              "gifts": e.data["personas"]["gifts"]},
                    "date_cost": e.DATE_COST,
                    # House-screen fields, mirrored into status so the frontend
                    # can read them off S.status like everything else. These were
                    # top-level only, so viewHouse() threw on owned_improvements
                    # and the HOUSE button looked dead.
                    "improvements": e.data["improvements"]["improvements"],
                    "owned_improvements": st["improvements"],
                    "profit_multiplier": round(e.profit_multiplier(), 2),
                    "house_file": HOUSE.house_image_file(),
                },
                "staff": [self._girl_view(g) for g in st["staff"]],
                "market": [self._girl_view(g, fee=e.hire_fee(g)) for g in st["market"]],
                "clients": [self._client_view(c) for c in st["clients"]],
                # the regulars registry: named faces with their own
                # satisfaction bar (the Dressing Room renders it)
                "regulars": self._regular_view_files(e._regular_view()),
                # BLIND NIGHT VIEW: once the night begins the player no longer
                # sees client budgets, tastes, or type - only that someone is
                # in the building, plus the tags that hint at what they want.
                # Girls keep their name/portrait/traits but lose Spirit, wages,
                # and rapport, so booking is a read on temperament, not a
                # spreadsheet. The full numbers return at dawn.
                "night_clients": (self._blind_clients() if st.get("night_open")
                                  else []),
                "night_staff": (self._blind_staff() if st.get("night_open")
                                else []),
                "bookings": st["bookings"],
                "conversation": st.get("conversation"),
                "services": e.data["services"]["services"],
                "tag_vocab": e.data["services"]["tags"],
                "stance_labels": STANCE_LABEL,
                # controlled vocabularies for the editable library review sheet
                "vocab": {"hair": e.data["appearance"]["hair"],
                          "chest": e.data["appearance"]["chest"],
                          "face": e.data["appearance"]["face"],
                          "body": e.data["appearance"]["body"],
                          "heritage": e.data["appearance"]["heritage"],
                          "traits": e.data["personas"]["traits"],
                          "gifts": e.data["personas"]["gifts"]},
                "store": [{**it, "image_file": self.item_image_file(it)} for it in st["store"]],
                "inventory": st["inventory"],
                "inventory_max": e.MAX_INVENTORY,
                "hair_options": e.data["appearance"]["hair"],
                "hair_style_options": e.data["appearance"].get("hair_style", []),
                "venues": e.data["venues"]["venues"],
                "improvements": e.data["improvements"]["improvements"],
                "owned_improvements": st["improvements"],
                "profit_multiplier": round(e.profit_multiplier(), 2),
                "image_enabled": HOUSE.image_enabled() if HOUSE else False,
                "llm_enabled": HOUSE.llm_enabled() if HOUSE else False,
                "config_errors": self._config_errors(),
                "date_cost": e.DATE_COST,
                # starting-girl rerolls are legal only on night 1 before any
                # booking is made (the engine enforces this too)
                "can_reroll_starting": e.can_reroll_starting(),
                "date_stage": e.DATE_STAGE,
                "session_stage": e.SESSION_STAGE,
                "house_file": HOUSE.house_image_file(),
                "library": [{**g, "lora_tag": g.get("lora_tag") or "",
                             "portrait_file": self._girl_image_file(g),
                             "hire_fee": e.hire_fee(g)} for g in e.library()],
            }

    def _regular_view_files(self, view):
        """Attach the rendered scenario image to each regular registry
        entry (None when nothing has been rendered yet). The manifest
        remembers the latest variant per subject, so the viewer always
        shows the newest render."""
        for entry in view:
            entry["scenario_file"] = None
            # the SAME key shape the generator stamps (_subject_key prepends
            # "girl:") - a mismatch here made developed scenes never display
            v = self._image_manifest.get("subjects", {}).get(
                self._subject_key("regular:%s" % entry["id"]))
            if v is None:
                continue
            defn = next((d for d in self.engine.regular_defs()
                         if d["id"] == entry["id"]), None)
            if defn is None:
                continue
            girl = None
            if entry.get("favourite_girl"):
                try:
                    girl = self._find_girl(entry["favourite_girl"])
                except ValueError:
                    girl = None
            prompt = prompts.regular_scenario_prompt(defn, girl, variant=v,
                                                     lora_tag=(girl or {}).get("lora_tag"))
            key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
            f = self.images_dir / (key + ".png")
            if f.is_file():
                entry["scenario_file"] = f.name
        return view

    def _client_view(self, c):
        """A client for the planning view: his own record plus, when he has a
        stated mood, the first names of the girls who fit it RIGHT NOW - the
        player should not have to cross-reference appearances by hand."""
        v = dict(c)
        req = c.get("request")
        v["request_matches"] = (
            [g["first"] for g in self.engine.state["staff"]
             if self.engine.request_satisfied(g, req)] if req else [])
        return v

    def _blind_clients(self):
        """What the floor sees once the doors open: a name and the tags they
        give away. No budget, no taste, no type tier - those are the things
        you are supposed to have studied before the night began."""
        out = []
        for c in self.engine.state["clients"]:
            # budget is visible on the floor - you need to know what he can
            # pay to choose a service. Taste and type stay hidden.
            req = c.get("request")
            out.append({"id": c["id"], "name": c["name"], "tags": list(c["tags"]),
                        "budget": c["budget"],
                        "group": c.get("group"),
                        "group_label": c.get("group_label"),
                        # a stated mood is something he says out loud - it is
                        # known on the floor, and so is who fits it
                        "request": req,
                        "request_matches": (
                            [g["first"] for g in self.engine.state["staff"]
                             if self.engine.request_satisfied(g, req)]
                            if req else []),
                        # a regular is always a regular - the face and the
                        # bar are known quantities, even on the floor
                        "regular": c.get("regular"),
                        "regular_satisfaction": c.get("regular_satisfaction"),
                        "regular_blurb": c.get("regular_blurb", ""),
                        "regular_scenario": c.get("regular_scenario")})
        return out

    def _blind_staff(self):
        """The girls as seen on the floor: who they are and how they carry
        themselves (traits, appearance), but not their Spirit, wages, or
        rapport - the numbers you tracked while planning."""
        out = []
        for g in self.engine.state["staff"]:
            # tags she flat-out refuses (stance == -2) - the player can see
            # she won't do them, just not WHY (the stance value is hidden)
            refuses = [t for t, v in g.get("stances", {}).items() if v == -2]
            out.append({
                "first": g["first"], "name": g["name"],
                "traits": list(g.get("traits", [])),
                "appearance": g.get("appearance", {}),
                "portrait_file": self._girl_image_file(g),
                "lora_tag": g.get("lora_tag") or "",
                "refuses": refuses,
            })
        return out

    def _girl_view(self, g, fee=None):
        v = dict(g)
        # HIDDEN: the wish is not shown to the player - it is a conversational
        # cue to be discovered through talking, not a UI badge.
        v.pop("wish", None)
        tol = g.get("tolerance", 4)
        v["temperament"] = ("reserved" if tol <= 2 else "moderate" if tol <= 5
                            else "adventurous" if tol <= 7 else "bold")
        if fee is not None:
            v["hire_fee"] = fee
        e = self.engine
        v["date_venues"] = [{"id": ven["id"], "why": e.venue_why(ven, g)} for ven in e.data["venues"]["venues"]]
        v["date_ready"] = e._date_ready(g) is None
        v["date_why"] = e._date_ready(g) or ""
        v["session_ready"] = e.session_ready(g) is None
        v["session_why"] = e.session_ready(g) or ""
        v["lora_tag"] = g.get("lora_tag") or ""
        v["portrait_file"] = self._girl_image_file(g)
        ot = g.get("outfit_today")
        gifted = g.get("gifted", [])
        v["outfit"] = gifted[ot]["name"] if ot is not None and ot < len(gifted) else None
        v["wearing"] = self._outfit_names(g) + self._makeup_names(g)
        v["keepsakes"] = self._keepsake_view(g)
        v["pictorials"] = self._pictorial_view(g)
        v["shoots"] = self._shoot_view(g)
        v["sets"] = self._sets_view(g)
        # dressing-room wardrobe: every gifted outfit piece with the
        # spirit preview, so the player sees the cost before paying it
        v["dress_wardrobe"] = [
            {"idx": i, "name": it["name"], "category": it.get("category"),
             "revealing": it.get("revealing", 0), "favor": it.get("favor", 0),
             "worn": i == g.get("outfit_today")}
            for i, it in enumerate(g.get("gifted", []))
            if it.get("category") not in e.OUTFIT_EXCLUDED]
        v["room_pieces"] = e.worn_pieces(g)
        v["room_log"] = [{"day": r.get("day"), "file": r.get("file"),
                          "direction": r.get("direction", ""),
                          "nude": bool(r.get("nude"))}
                         for r in g.get("room_log", [])]
        return v

    def _sets_view(self, g):
        """Set-bonus progress for the Dressing Room: every set, what she is
        missing, whether it is complete."""
        owned = {it.get("category") for it in g.get("gifted", [])}
        done = set(g.get("sets_complete", []))
        labels = self.engine.data["store"]["categories"]
        out = []
        for s in self.engine.data["sets"]["sets"]:
            missing = [labels[p]["label"] for p in s["parts"] if p not in owned]
            out.append({"id": s["id"], "name": s["name"], "blurb": s["blurb"],
                        "spirit": s["spirit"], "missing": missing,
                        "complete": s["id"] in done or not missing})
        return out

    def _pictorial_view(self, g):
        """The engine's pictorial view plus, for each unlocked entry, the
        file of every beat that has already been developed (resolved from
        the image manifest by prompt hash - the same mechanism portraits
        use, so the filmstrip survives refreshes and restarts)."""
        view = self.engine.pictorial_view(g)
        # resolve frames for anything shot (album exists) OR currently
        # unlocked (can start developing) - a developed album never goes
        # dark just because a gate regressed
        if not any(e["unlocked"] or e.get("shot") for e in view):
            return view
        keepsake_wear = self._keepsake_wear(g)
        for entry in view:
            if not (entry["unlocked"] or entry.get("shot")):
                continue
            defn = next(d for d in self.engine.pictorial_defs()
                        if d["id"] == entry["id"])
            reveal = defn.get("requires_set")
            files = []
            for b, beat in enumerate(defn["beats"]):
                # each frame resolves through ITS OWN manifest variant (the
                # newest re-generate of that frame), falling back to the
                # base variant when it was never re-generated
                # banked first (v0.7.41): a developed frame keeps its file
                # no matter what the wardrobe does tomorrow
                banked = ((g.get("pictorial_files") or {})
                          .get(entry["id"], {}).get(str(b)))
                if banked and (self.images_dir / banked).is_file():
                    files.append(banked)
                    continue
                var = self._current_variant("pic:%s:beat:%d" % (entry["id"], b),
                                            g["first"])
                # look reveals layer the set frame by frame; everything else
                # wears tonight's keepsake wardrobe
                if reveal:
                    outfits, makeup = self.engine.look_reveal_wear(
                        g, defn, b) or keepsake_wear
                else:
                    outfits, makeup = keepsake_wear
                prompt = prompts.pictorial_prompt(defn, g, beat,
                                                  outfits=outfits, makeup=makeup,
                                                  variant=var,
                                                  lora_tag=g.get("lora_tag"))
                key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
                f = self.images_dir / (key + ".png")
                files.append(f.name if f.is_file() else None)
            entry["files"] = files
        return view

    def _shoot_view(self, g):
        """The engine's shoot view plus, for every album that exists, the
        file of each frame already developed (banked first, then resolved
        through the manifest variant - the same mechanism pictorials use,
        so a shoot album survives refreshes and restarts)."""
        view = self.engine.shoot_view(g)
        if not any(e.get("shot") for e in view):
            return view
        for entry in view:
            if not entry.get("shot"):
                continue
            defn = next(d for d in self.engine.shoot_defs()
                        if d["id"] == entry["id"])
            outfits, makeup = self.engine.shoot_wear(g, defn)
            files = []
            for b in range(len(defn["beats"])):
                banked = ((g.get("shoot_files") or {})
                          .get(entry["id"], {}).get(str(b)))
                if banked and (self.images_dir / banked).is_file():
                    files.append(banked)
                    continue
                var = self._current_variant("shoot:%s:beat:%d" % (entry["id"], b),
                                            g["first"])
                prompt = prompts.shoot_prompt(defn, g, defn["beats"][b],
                                              outfits=outfits, makeup=makeup,
                                              variant=var,
                                              lora_tag=g.get("lora_tag"))
                key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
                f = self.images_dir / (key + ".png")
                files.append(f.name if f.is_file() else None)
            entry["files"] = files
        return view

    @staticmethod
    def _ks_reads(ks):
        """How many moments a memory banks (v0.7.51: one read, one
        photograph). New entries carry it directly; legacy entries (tier
        only) map through the old promise: tier 2 -> 3, tier 1 -> 2, so a
        closer beat promised under the old rule stays promised."""
        r = ks.get("reads")
        if r is not None:
            return int(r)
        return 3 if ks.get("tier", 1) >= 2 else 2

    def _keepsake_view(self, g):
        """The dressing-room list for one woman: every dated moment she has,
        with its rendered file when one exists. Legacy keepsakes (banked
        before file tracking) resolve through their variant-0 cache key and
        are lazily backfilled onto the entry."""
        out = []
        for ks in g.get("keepsakes", []):
            f = ks.get("file")
            if not f and ks.get("pov"):
                outfits, makeup = self._keepsake_wear(g)
                prompt = prompts.venue_descriptor({"pov": ks["pov"]}, g, variant=0,
                                               lora_tag=g.get("lora_tag"),
                                               outfits=outfits, makeup=makeup)
                cand = self.images_dir / (
                    hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12] + ".png")
                if cand.is_file():
                    f = cand.name
                    ks["file"] = f
            out.append({"day": ks.get("day"), "venue": ks.get("venue"),
                        "name": ks.get("name"), "file": f,
                        "tier": ks.get("tier", 1),
                        "reads": self._ks_reads(ks),
                        "beat_files": ks.get("beat_files", {})})
        return out

    # ---- image manifest: tracks the CURRENT variant per subject so the UI
    # always shows the latest generated image, and re-generate always lands on
    # a fresh variant (no cache collision). ----
    def _load_manifest(self):
        try:
            return json.loads(self._manifest_path.read_text())
        except Exception:
            return {"counter": 0, "subjects": {}}

    def _save_manifest(self):
        try:
            self._manifest_path.write_text(json.dumps(self._image_manifest))
        except Exception:
            pass

    @staticmethod
    def _subject_key(kind, first=None, item_id=None):
        if kind == "house":
            return "house"
        if kind == "item":
            return "item:%s" % item_id
        return "girl:%s:%s" % (kind, (first or "").lower())

    def _next_variant(self, kind, first=None, item_id=None):
        """Bump the global counter and return it as a guaranteed-unique variant
        for this subject. Every re-generate gets a new number -> new prompt ->
        new cache key -> new file, so the old image is never redisplayed."""
        self._image_manifest["counter"] = int(self._image_manifest.get("counter", 0)) + 1
        v = self._image_manifest["counter"]
        self._image_manifest.setdefault("subjects", {})[
            self._subject_key(kind, first, item_id)] = v
        self._save_manifest()
        return v

    def _current_variant(self, kind, first=None, item_id=None):
        return self._image_manifest.get("subjects", {}).get(
            self._subject_key(kind, first, item_id), 0)

    def _outfit_names(self, g):
        """Outfit + accessories for image prompts (engine is the source of
        truth; accessories ride along, perfume never appears)."""
        return self.engine.worn_outfit_names(g)

    def _makeup_names(self, g):
        """Makeup phrases for image prompts (engine is the source of truth;
        one item per category, most recently gifted wins)."""
        return [it["name"] for it in self.engine.worn_makeup(g)]

    def _keepsake_wear(self, g):
        """(outfit_names, makeup_names) for keepsake prompts - tonight's
        wardrobe with footwear omitted (engine.worn_keepsake)."""
        return self.engine.worn_keepsake(g)

    def _girl_image_file(self, g):
        """The current portrait for her, per the manifest (the variant most
        recently generated). Falls back to variant 0 if nothing recorded."""
        try:
            outfits = self._outfit_names(g)
            var = self._current_variant("portrait", g["first"])
            for v in dict.fromkeys((var, 0)):  # recorded variant first, then the base
                prompt = prompts.girl_prompt(g, "portrait", outfits,
                                             makeup=self._makeup_names(g),
                                             lora_tag=g.get("lora_tag"), variant=v)
                key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
                f = self.images_dir / (key + ".png")
                if f.is_file():
                    return f.name
            return None
        except Exception:
            return None

    def _apply_style_suffix(self):
        prompts.STYLE_SUFFIX = self.image_config.get("image", {}).get("style_suffix", "")

    def image_enabled(self):
        return bool(self.image_config.get("image", {}).get("enabled", False))

    def _config_errors(self):
        """Any malformed live config files, so the UI can say so instead of
        silently running on defaults (the '.75' incident)."""
        errs = []
        if self.llm_config.get("_config_error"):
            errs.append(self.llm_config["_config_error"])
        if self.image_config.get("_config_error"):
            errs.append(self.image_config["_config_error"])
        return errs

    def llm_enabled(self):
        return bool(self.llm_config.get("llm", {}).get("enabled", False))

    def job_feedback(self):
        """One booked girl weighs in on tonight's assignment before the doors
        close: one or two sentences, LLM-voiced when the machine can reach
        one, house-written when it can't. Pure flavor - the engine already
        decided every mechanical outcome when the booking was made."""
        e = self.engine
        fb = e.pick_job_feedback()
        girl = e._find_staff(fb["girl"])
        text, via = None, "house"
        if self.llm_enabled():
            try:
                text = self._feedback_llm(girl, fb)
            except (LLMError, OSError, ValueError):
                text = None
            if text:
                via = "llm"
        if not text:
            text = e.job_feedback_line(fb)
        return {"first": girl["first"], "name": girl["name"],
                "service": fb["service"], "client": fb["client"],
                "text": text, "via": via}

    def _feedback_llm(self, girl, fb):
        """Short, capped LLM call for the feedback line. The timeout is
        trimmed hard: this is garnish on the close button, never a traffic
        jam in front of the night's results."""
        cfg = json.loads(json.dumps(self.llm_config))
        llm = cfg.setdefault("llm", {})
        try:
            timeout = float(llm.get("timeout", 120) or 120)
        except (TypeError, ValueError):
            timeout = 120.0
        llm["timeout"] = min(timeout, 60.0)
        client = LLMClient(cfg)
        spirit = fb["spirit"]
        band = ("running low - tired or troubled, not cold" if spirit < 30
                else "glowing" if spirit >= 80 else "steady")
        enjoys = [t.replace("_", " ") for t in fb["service_tags"]
                  if girl["stances"].get(t, 0) == 2]
        dislikes = [t.replace("_", " ") for t in fb["service_tags"]
                    if girl["stances"].get(t, 0) == -1]
        client_desc = fb["client"]
        if fb.get("regular"):
            client_desc += " (a regular - he notices everything)"
        lines = [
            "You are %s, a woman of %d working at an exclusive house." % (
                girl["name"], girl["appearance"]["age"]),
            "You have just been told tonight's assignment: %s, for %s."
            % (fb["service"], client_desc),
            "The client is a MAN - everyone who books this house is male; "
            "refer to him with he/him words.",
            "Her Spirit tonight is %d/100 - %s." % (spirit, band),
        ]
        if enjoys:
            lines.append("This work includes things she enjoys: %s."
                         % ", ".join(enjoys))
        if dislikes:
            lines.append("This work brushes against things she dislikes: %s."
                         % ", ".join(dislikes))
        lines += voice_block(girl["traits"], self.engine.data["archetypes"]["archetypes"], girl.get("archetype"))
        lines += [
            "",
            "YOUR JOB: say ONE OR TWO SENTENCES, in first person, to the man "
            "who runs the house - how she feels about TONIGHT'S ASSIGNMENT. "
            "Calibrate to her personality, her Spirit, and whether this is "
            "work she enjoys. Gameplay feedback only: the night has NOT "
            "happened yet, so no outcomes, no promises, no narration of what "
            "comes next, no game-mastering. Plain casual words, 8th-grade "
            "reading level. Return ONLY her one or two sentences - no "
            "quotation marks, no stage directions.",
        ]
        reply = client.chat(
            [{"role": "system", "content": "\n".join(lines)},
             {"role": "user",
              "content": "(She turns from her mirror as you step closer.)"}],
            max_tokens=512, thinking=False)
        reply = " ".join(str(reply).split())
        return reply[:400] or None

    def date_moment_reply(self, girl_first):
        """One decision point of an open date, dressed in the player's own
        register when the machine can reach one. The engine owns the shape
        (three tones per moment, seeded order) and the scoring; the LLM only
        writes the scene line and the three player-side options - it never
        learns which one lands, and it never writes to her transcript."""
        e = self.engine
        m = e.date_moment(girl_first)
        conv = e.state.get("conversation") or {}
        venue = next((v for v in e.data["venues"]["venues"]
                      if v["id"] == conv.get("venue")), None)
        payload = {"n": m["n"], "total": m["total"], "theme": m["theme"],
                   "tell": m.get("tell", ""), "concepts": m["concepts"],
                   "options": m["options"], "scene": None, "via": "house"}
        if not self.llm_enabled():
            return payload
        try:
            girl = e._find_staff(conv.get("girl", ""))
            text = self._moment_llm(girl, venue, m)
        except (LLMError, OSError, ValueError):
            return payload
        scene, options = _parse_moment(text)
        if options and len(options) == 3:
            payload["scene"] = scene
            payload["options"] = options
            payload["via"] = "llm"
        return payload

    def _moment_llm(self, girl, venue, m):
        """The moment-crafting prompt: who she is, the scene, the three tones
        in the engine's order, and the player's own recent lines so the
        options sound like HIM. Timeout trimmed hard, same as the feedback
        beat - this is garnish on a button, never a traffic jam."""
        cfg = json.loads(json.dumps(self.llm_config))
        llm = cfg.setdefault("llm", {})
        try:
            timeout = float(llm.get("timeout", 120) or 120)
        except (TypeError, ValueError):
            timeout = 120.0
        llm["timeout"] = min(timeout, 60.0)
        client = LLMClient(cfg)
        spirit = girl["spirit"]
        band = ("stretched thin - she showed up, but she is running low"
                if spirit < 70 else
                "glowing - she is in fine form" if spirit >= 85 else "steady")
        lines = [
            "You are writing dialogue choices for a romance scene in a game.",
            "",
            "THE WOMAN: %s, %d. Traits: %s. Her Spirit tonight: %d/100 (%s)."
            " Your relationship stage: %s."
            % (girl["name"], girl["appearance"]["age"],
               ", ".join(girl["traits"]) or "plain",
               spirit, band, girl["stage"]),
            "THE SCENE: %s. %s"
            % ((venue or {}).get("name", "An evening out"),
               (venue or {}).get("pov", "")),
            "This is moment %d of %d: %s."
            % (m["n"], m["total"], m["theme"]),
            "The tell (write it into the scene line, do not name it): %s"
            % m.get("tell", ""),
            "",
            "Write ONE scene line (1-2 sentences, present tense, second person"
            " 'you' for the player), then THREE things the PLAYER could say or"
            " do, in EXACTLY this order, one sentence each, in the player's"
            " voice:",
            "  1. %s" % CONCEPT_BRIEF[m["concepts"][0]],
            "  2. %s" % CONCEPT_BRIEF[m["concepts"][1]],
            "  3. %s" % CONCEPT_BRIEF[m["concepts"][2]],
            "",
        ]
        lines += voice_block(girl["traits"], self.engine.data["archetypes"]["archetypes"], girl.get("archetype"))
        samples = self._player_voice_samples(girl["first"])
        if samples:
            lines.append("Examples of how the player actually talks (match his"
                         " register, do not copy):")
            lines += ["  - " + s for s in samples]
        else:
            lines.append("The player speaks plainly and warmly; keep the"
                         " options natural, first person, conversational.")
        lines += [
            "",
            "Do NOT reveal which option lands best - the game decides that."
            " Keep it PG-13: suggestive at most, never explicit.",
            "",
            "FORMAT - follow exactly:",
            "SCENE: <the scene line>",
            "1. <option one>",
            "2. <option two>",
            "3. <option three>",
        ]
        reply = client.chat(
            [{"role": "system", "content": "\n".join(lines)},
             {"role": "user", "content": "(The evening is under way.)"}],
            max_tokens=768, thinking=False)
        return str(reply)

    def _player_voice_samples(self, girl_first, limit=6):
        """The player's own recent lines from her saved sessions, so the
        moment options sound like him. Read-only: moments never write to her
        transcript - that file is her voice, not his."""
        path = self.sessions_dir / (
            girl_first.lower().replace(" ", "_") + ".json")
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return []
        out = []
        for msg in reversed(data.get("messages", [])):
            if msg.get("role") == "user" and msg.get("content"):
                out.append(str(msg["content"])[:200])
            if len(out) >= limit:
                break
        return list(reversed(out))

    def session_reply(self, girl_first, scene, messages):
        """One turn of the in-app session chat. The LLM voices her; nothing
        leaves the machine. Transcripts persist under state_dir/sessions/."""
        e = self.engine
        system = e.session_system(girl_first, scene=scene)  # gates + raises
        msgs = [{"role": "system", "content": system}]
        for m in messages[-40:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                msgs.append({"role": m["role"], "content": str(m["content"])[:4000]})
        client = LLMClient(self.llm_config)
        reply = client.chat(msgs, thinking=False)
        path = self.sessions_dir / (
            girl_first.lower().replace(" ", "_") + ".json")
        path.write_text(json.dumps({"girl": girl_first, "scene": scene,
                                    "messages": msgs[1:]}, indent=1))
        return reply

    def conversation_reply(self, girl_first, messages):
        """One turn of a talk conversation (v0.6 VN). The LLM voices her; the
        engine spends the move and seals the night when the budget runs out."""
        e = self.engine
        conv = e.state.get("conversation")
        if not conv or conv["girl"].lower() != girl_first.lower():
            raise ValueError("No conversation open with %s" % girl_first)
        if not conv.get("option") and conv.get("kind") not in ("room", "date"):
            raise ValueError("Pick a topic first")
        if conv.get("kind") == "room":
            scene = "session"
        elif conv.get("kind") == "date":
            scene = "date"
        else:
            scene = "talk"
        system = e.session_system(girl_first, scene=scene, moves_left=conv["moves_left"])
        msgs = [{"role": "system", "content": system}]
        for m in messages[-20:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                msgs.append({"role": m["role"], "content": str(m["content"])[:4000]})
        client = LLMClient(self.llm_config)
        reply = client.chat(msgs, thinking=False)
        path = self.sessions_dir / (
            girl_first.lower().replace(" ", "_") + ".json")
        path.write_text(json.dumps({"girl": girl_first, "scene": scene,
                                    "messages": msgs[1:]}, indent=1))
        moves_left = e.conversation_turn(girl_first)
        out = {"reply": reply, "moves_left": moves_left}
        if moves_left == 0:
            out["closed"] = e.close_conversation(girl_first, completed=True)
        return out

    def room_idea(self, girl_first, messages):
        """Draft one image-prompt line from the room chat so far - the
        zero-writing path through the composer. The LLM sees the last few
        exchanges and returns a single evocative line; the player edits it
        or captures it as-is. Nothing leaves the machine."""
        e = self.engine
        girl = self._find_girl(girl_first)
        if not self.llm_config.get("llm", {}).get("enabled", False):
            raise ValueError("Her eye for the moment needs an LLM - "
                             "set enabled:true in gilded_hour/llm_config.json")
        transcript = []
        for m in (messages or [])[-10:]:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                transcript.append("%s: %s" % (
                    "You" if m["role"] == "user" else girl["first"],
                    str(m["content"])[:600]))
        if not transcript:
            raise ValueError("Nothing to draw from yet - share a moment first")
        system = ("You write one line for an image generator. Based on the "
                  "exchange below between the player and %s, describe the "
                  "single most evocative moment of it: her pose, her "
                  "expression, the mood of the dim private room. One line, "
                  "under 40 words, no names, no quotation marks. Return "
                  "ONLY the line." % girl["first"])
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": "\n".join(transcript)}]
        client = LLMClient(self.llm_config)
        try:
            reply = client.chat(msgs, thinking=False)
        except LLMError as ex:
            raise ValueError("Her eye drifted - %s" % ex)
        return {"idea": prompts.clean_direction(reply)[:240]}

    def session_transcript(self, girl_first):
        for f in self.sessions_dir.glob("*.json"):
            try:
                data = json.loads(f.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            if data.get("girl", "").lower() == girl_first.lower():
                return data
        return None

    def house_image_file(self):
        try:
            e = self.engine
            if e.state is None:
                return None
            var = self._current_variant("house")
            for v in dict.fromkeys((var, 0)):  # recorded variant first, then the base
                prompt = prompts.house_prompt(e.improvement_names(), e.state["prestige"],
                                              variant=v)
                key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
                f = self.images_dir / (key + ".png")
                if f.is_file():
                    return f.name
            return None
        except Exception:
            return None

    def _find_girl(self, first):
        """Find a woman by first name on staff, in the current market, or in
        the library (so Apollo can preview an imported card's portrait BEFORE
        hiring). Raises if she is nowhere."""
        e = self.engine
        for g in e.state["staff"]:
            if g["first"].lower() == first.lower():
                return g
        for g in e.state["market"]:
            if g["first"].lower() == first.lower():
                return g
        for g in e.library():
            if g["first"].lower() == first.lower():
                return g
        raise ValueError("%s is not on staff, in the market, or in the library" % first)

    def _item_detail(self, item):
        """The item name minus its trailing category label - the descriptive
        color/material/style words that make two same-category pieces differ."""
        e = self.engine
        label = e.data["store"]["categories"][item["category"]]["label"].lower()
        name = item["name"]
        if name.endswith(label):
            name = name[: -len(label)].strip()
        return name or None

    def _store_item(self, item_id):
        """Look up a store item by its id (girl_first param carries the id)."""
        e = self.engine
        try:
            iid = int(item_id)
        except (TypeError, ValueError):
            raise ValueError("Bad item id")
        for it in e.state["store"]:
            if it["id"] == iid:
                return it
        raise ValueError("No such store item")

    def item_image_file(self, item):
        """Cached image filename for a store item, or None. Uses the manifest's
        current variant so a re-generated item shows the NEW image."""
        try:
            var = self._current_variant("item", item_id=item["id"])
            for v in dict.fromkeys((var, 0)):  # recorded variant first, then the base
                prompt = prompts.item_prompt(item["category"], self._item_detail(item),
                                             variant=v,
                                             revealing=item.get("revealing"))
                key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
                f = self.images_dir / (key + ".png")
                if f.is_file():
                    return f.name
            return None
        except Exception:
            return None

    def generate_image(self, kind, girl_first=None, regen=False, item_id=None,
                       ks_index=None, pic_id=None, beat=None, regular_id=None,
                       direction=None, keep=None, nude=False):
        """Generate one image, cached by md5(prompt)[:12] under state/images/.

        The SERVER owns the variant number, not the client. On a re-generate
        (regen=True) we pull a fresh number from a monotonic counter AND force
        a fresh generation: the cache is bypassed entirely, so even an identical
        prompt produces a new image (the old variant file stays on disk as a
        record but is never returned again). On a first generate (regen=False)
        we use variant 0 and the cache applies as normal. Best-effort: the UI
        keeps its gradient placeholder on failure.
        """
        e = self.engine
        wide = square = False
        # decide the variant: server-assigned on regen, base on first generate
        if regen:
            variant = self._next_variant(kind, girl_first, item_id)
        else:
            variant = 0
        if kind == "keepsake":
            girl = self._find_girl(girl_first)
            ks = girl.get("keepsakes", [])
            if not ks:
                raise ValueError("No keepsakes yet - take her on a date first")
            # which memory: an explicit index from the dressing room, else the
            # newest one (the date chat always renders the latest)
            if ks_index is None:
                entry = ks[-1]
            else:
                try:
                    idx = int(ks_index)
                except (TypeError, ValueError):
                    raise ValueError("No such memory")
                if idx < 0 or idx >= len(ks):
                    raise ValueError("No such memory")
                entry = ks[idx]
            # tier beats (v0.7.47): one read opens the closer, three open
            # the scandal beat - the venue data carries their POV lines
            beat = beat if beat in ("closer", "scandal") else None
            if beat:
                # v0.7.51: the unlock IS the read count - the closer beat
                # takes two moments read, the scandal a perfect three.
                # Enforced here, not merely hidden in the UI.
                got = self._ks_reads(entry)
                need = 2 if beat == "closer" else 3
                if got < need:
                    raise ValueError("That beat is still sealed - it takes "
                                     "%d of %d moments read, and she gave "
                                     "you %d" % (need, e.DATE_MOMENTS, got))
                vdef = next((v for v in e.data["venues"]["venues"]
                             if v["id"] == entry.get("venue")), None)
                bpoV = ((vdef or {}).get("beats") or {}).get(beat)
                if not bpoV:
                    raise ValueError("No such beat for this memory")
                pov = bpoV
            else:
                pov = entry["pov"]
            venue = {"pov": pov}
            outfits, makeup = self._keepsake_wear(girl)
            prompt = prompts.venue_descriptor(venue, girl, variant=variant,
                                              lora_tag=girl.get("lora_tag"),
                                              outfits=outfits, makeup=makeup)
            key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
            path = self.images_dir / (key + ".png")
            if regen and path.exists():
                path.unlink()  # keepsake re-generate forces a fresh render too
            if not path.exists():
                client = ImageClient(self.image_config)
                png = client.generate(prompt, negative_prompt=prompts.NEGATIVE)
                path.write_bytes(png)
            # record the render ON the memory itself - the dressing room
            # browses individual memories, so the file list must survive
            if beat:
                entry.setdefault("beat_files", {})[beat] = path.name
            else:
                entry["file"] = path.name
            e.save()
            self._image_manifest.setdefault("subjects", {})[
                self._subject_key(kind, girl_first)] = variant
            self._save_manifest()
            return {"file": path.name, "prompt": prompt, "variant": variant}
        elif kind == "regular_scenario":
            rec = e.state.get("regulars", {}).get(regular_id)
            if rec is None:
                raise ValueError("No such regular")
            defn = rec["def"]
            girl = None
            if girl_first:
                girl = self._find_girl(girl_first)
            prompt = prompts.regular_scenario_prompt(defn, girl, variant=variant,
                                                     lora_tag=(girl or {}).get("lora_tag"))
            key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
            path = self.images_dir / (key + ".png")
            if regen and path.exists():
                path.unlink()
            if not path.exists():
                client = ImageClient(self.image_config)
                png = client.generate(prompt, negative_prompt=prompts.NEGATIVE)
                path.write_bytes(png)
            self._image_manifest.setdefault("subjects", {})[
                self._subject_key("regular:%s" % regular_id)] = variant
            self._save_manifest()
            return {"file": path.name, "prompt": prompt, "variant": variant}
        elif kind == "pictorial":
            girl = self._find_girl(girl_first)
            defn = next((d for d in e.pictorial_defs() if d["id"] == pic_id), None)
            if defn is None:
                raise ValueError("No such pictorial")
            if beat is None or beat < 0 or beat >= len(defn["beats"]):
                raise ValueError("No such beat")
            if defn.get("requires_set"):
                outfits, makeup = self.engine.look_reveal_wear(
                    girl, defn, beat) or self._keepsake_wear(girl)
            else:
                outfits, makeup = self._keepsake_wear(girl)
            prompt = prompts.pictorial_prompt(defn, girl, defn["beats"][beat],
                                              outfits=outfits, makeup=makeup,
                                              variant=variant,
                                              lora_tag=girl.get("lora_tag"))
            key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
            path = self.images_dir / (key + ".png")
            if regen and path.exists():
                path.unlink()  # re-generate forces a fresh render too
            if not path.exists():
                client = ImageClient(self.image_config)
                png = client.generate(prompt, negative_prompt=prompts.NEGATIVE)
                path.write_bytes(png)
            # the beat is part of the subject key: every frame of a set has
            # its own variant slot, so re-generating frame 2 never disturbs
            # frame 1 (playtest bug: one slot for the whole set)
            self._image_manifest.setdefault("subjects", {})[
                self._subject_key("pic:%s:beat:%d" % (defn["id"], beat),
                                  girl_first)] = variant
            self._save_manifest()
            # banked on the woman (v0.7.41): the file is recorded when the
            # frame is developed, so the album survives new nights, new
            # outfit draws and wardrobe changes - it no longer depends on
            # re-deriving the prompt from tonight's state
            girl.setdefault("pictorial_files", {}).setdefault(
                defn["id"], {})[str(beat)] = path.name
            e.save()
            return {"file": path.name, "prompt": prompt, "variant": variant,
                    "beat": beat, "beats": len(defn["beats"])}
        elif kind == "shoot":
            girl = self._find_girl(girl_first)
            defn = next((d for d in e.shoot_defs() if d["id"] == pic_id), None)
            if defn is None:
                raise ValueError("No such photoshoot")
            if beat is None or beat < 0 or beat >= len(defn["beats"]):
                raise ValueError("No such frame")
            outfits, makeup = self.engine.shoot_wear(girl, defn)
            prompt = prompts.shoot_prompt(defn, girl, defn["beats"][beat],
                                          outfits=outfits, makeup=makeup,
                                          variant=variant,
                                          lora_tag=girl.get("lora_tag"))
            key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
            path = self.images_dir / (key + ".png")
            if regen and path.exists():
                path.unlink()  # re-generate forces a fresh render too
            if not path.exists():
                client = ImageClient(self.image_config)
                png = client.generate(prompt, negative_prompt=prompts.NEGATIVE)
                path.write_bytes(png)
            # each frame has its own variant slot, same as pictorial beats
            self._image_manifest.setdefault("subjects", {})[
                self._subject_key("shoot:%s:beat:%d" % (defn["id"], beat),
                                  girl_first)] = variant
            self._save_manifest()
            # banked on the woman: the album survives wardrobe changes
            girl.setdefault("shoot_files", {}).setdefault(
                defn["id"], {})[str(beat)] = path.name
            e.save()
            return {"file": path.name, "prompt": prompt, "variant": variant,
                    "beat": beat, "beats": len(defn["beats"])}
        elif kind == "house":
            prompt = prompts.house_prompt(e.improvement_names(), e.state["prestige"],
                                          variant=variant)
            wide = True
        elif kind == "item":
            item = self._store_item(item_id if item_id is not None else girl_first)
            prompt = prompts.item_prompt(item["category"], self._item_detail(item),
                                         variant=variant,
                                         revealing=item.get("revealing"))
            square = True
        elif kind == "room":
            # the room-night composer: player direction + wardrobe checkboxes
            # over the engine-built identity block. Gated to an OPEN room
            # night - this is the relationship payoff, not a free canvas.
            girl = self._find_girl(girl_first)
            conv = e.state.get("conversation") or {}
            if (conv.get("kind") != "room"
                    or conv.get("girl", "").lower() != (girl_first or "").lower()):
                raise ValueError("The composer works during a room night")
            keep = e.room_keep_for(girl, keep, bool(nude))
            prompt = prompts.room_prompt(girl, direction=direction, keep=keep,
                                         nude=bool(nude),
                                         makeup=self._makeup_names(girl),
                                         variant=variant,
                                         lora_tag=girl.get("lora_tag"))
        elif girl_first is None:
            raise ValueError("Unknown image request")
        else:
            girl = self._find_girl(girl_first)
            scene = ("session" if kind == "session" else "date" if kind == "date"
                     else "conversation" if kind == "conversation" else "portrait")
            if scene != "portrait" and girl_first.lower() not in [
                    x["first"].lower() for x in e.state["staff"] + e.state["market"]]:
                raise ValueError("Date and session images need her on staff")
            outfits = self._outfit_names(girl)
            prompt = prompts.girl_prompt(girl, scene, outfits,
                                         makeup=self._makeup_names(girl),
                                         lora_tag=girl.get("lora_tag"),
                                         variant=variant)
            wide = False
        key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
        path = self.images_dir / (key + ".png")
        if regen and path.exists():
            # re-generate never reuses a cached image: same prompt must still
            # produce a new picture, so delete and force a fresh generation
            path.unlink()
        if not path.exists():
            client = ImageClient(self.image_config)
            cfg = self.image_config.get("image", {})
            if wide:
                w = cfg.get("house_width")
                h = cfg.get("house_height")
            elif square:
                w = cfg.get("item_width", 512)
                h = cfg.get("item_height", 512)
            else:
                w = h = None
            png = client.generate(prompt, negative_prompt=prompts.NEGATIVE, width=w, height=h)
            path.write_bytes(png)
        # record which variant is now current for this subject (first generate
        # records 0, re-generate records the fresh counter value)
        self._image_manifest.setdefault("subjects", {})[
            self._subject_key(kind, girl_first if kind != "item" else None, item_id)] = variant
        self._save_manifest()
        return {"file": path.name, "prompt": prompt, "variant": variant}

    def clear_image(self, girl_first=None):
        """Delete her cached portrait(s) (or the house background when girl
        is None), so the next Generate starts fresh."""
        e = self.engine
        removed = 0
        if girl_first is None:
            targets = []
            for v in range(8):
                targets.append(prompts.house_prompt(e.improvement_names(),
                                                    e.state["prestige"], variant=v))
        else:
            girl = self._find_girl(girl_first)
            # enumerate the CURRENT prompt shape (outfit + accessories, no
            # perfume) so accessory-inclusive images are cleared too
            outfits = self._outfit_names(girl)
            makeup = self._makeup_names(girl)
            targets = [prompts.girl_prompt(girl, scene, outfits, makeup=makeup,
                                           lora_tag=girl.get("lora_tag"), variant=v)
                       for scene in ("portrait", "date", "session") for v in range(4)]
        for prompt in targets:
            key = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]
            f = self.images_dir / (key + ".png")
            if f.is_file():
                f.unlink()
                removed += 1
        # reset the manifest entries for this subject so a cleared subject
        # starts completely fresh (orphaned variant files are never referenced
        # again and get ignored)
        self._image_manifest.setdefault("subjects", {})
        if girl_first is None:
            self._image_manifest["subjects"].pop("house", None)
        else:
            prefix = "girl:%s:" % girl_first.lower()
            for k in list(self._image_manifest["subjects"]):
                if k.startswith(prefix):
                    self._image_manifest["subjects"].pop(k, None)
        self._save_manifest()
        return {"removed": removed}


HOUSE = None


def init_house(seed=None, state_dir=None):
    global HOUSE
    HOUSE = HouseState(seed=seed, state_dir=state_dir)
    return HOUSE


def _int_top(body, key):
    """Int field from a JSON body; None/missing/garbage -> -1 (a sentinel
    the engine rejects with a clean ValueError, not a 500 traceback).
    body.get(key, default) does NOT protect against an explicit null -
    that's how 'Give gift' from the roster crashed the server."""
    try:
        return int(body.get(key))
    except (TypeError, ValueError):
        return -1


def _act_top(house, fn):
    try:
        with house.lock:
            result = fn()
        house.engine.save()
        return 200, {"ok": True, "result": result}
    except ValueError as ex:
        return 400, {"ok": False, "error": str(ex)}


def _open_night(e):
    """Begin the night: locks prep (store/market/house/talks) until the
    evening resolves. Bookings and the evening itself stay open."""
    st = e.state
    if st.get("night_open"):
        raise ValueError("The night has already begun")
    st["night_open"] = True
    e._event("The night begins. The house lights dim.")
    return True


def _close_night(e):
    """Close the house: resolves the evening (advance_evening already
    clears bookings) and re-opens planning for the next day."""
    st = e.state
    if not st.get("night_open"):
        raise ValueError("The night has not begun")
    st["night_open"] = False
    results = e.advance_evening()
    return {"results": results, "digest": e.state.get("last_digest")}


def dispatch(house, path, body):
    """Transport-free version of do_POST: returns (code, payload).

    The OpenLumara module calls this directly behind a single 'call'
    route; the standalone server wraps it in Handler.do_POST.
    body is the decoded JSON dict ({} when the client sent none).
    """
    e = house.engine
    def _act(fn):
        return _act_top(house, fn)
    def _int(b, k):
        return _int_top(b, k)
    if path == "/api/new":

        def _reset():
            e.new_game(seed=body.get("seed"))
            # a reset is a clean slate: drop saved session transcripts too
            if body.get("wipe_sessions", True):
                for f in house.sessions_dir.glob("*.json"):
                    try:
                        f.unlink()
                    except OSError:
                        pass
            return {"day": e.state["day"], "cash": e.state["cash"]}
        return _act(_reset)
    elif path == "/api/reroll":
        return _act(lambda: e.reroll_starting(_int(body, "slot")))
    elif path == "/api/build_room":
        return _act(lambda: e.build_room())
    elif path == "/api/hire":
        return _act(lambda: e.hire(_int(body, "idx")))
    elif path == "/api/open_night":
        return _act(lambda: _open_night(e))
    elif path == "/api/close_night":
        return _act(lambda: _close_night(e))
    elif path == "/api/job_feedback":
        return _act(lambda: house.job_feedback())
    elif path == "/api/book":
        return _act(lambda: e.book(body.get("girl", ""), body.get("service", ""),
                                 _int(body, "client")))
    elif path == "/api/unbook":
        return _act(lambda: e.unbook(_int(body, "idx")))
    elif path == "/api/talk":
        return _act(lambda: e.talk(body.get("girl", ""), body.get("option", "small_talk")))
    elif path == "/api/conversation_open":
        return _act(lambda: e.open_conversation(body.get("girl", "")))
    elif path == "/api/date_open":
        return _act(lambda: house.engine.open_date(body.get("girl", ""), body.get("venue")))
    elif path == "/api/date_moment":
        return _act(lambda: house.date_moment_reply(body.get("girl", "")))
    elif path == "/api/date_choose":
        return _act(lambda: house.engine.date_choose(body.get("girl", ""), _int(body, "idx")))
    elif path == "/api/room_open":
        return _act(lambda: house.engine.open_room(body.get("girl", "")))
    elif path == "/api/conversation_choose":
        return _act(lambda: e.choose_topic(body.get("girl", ""), body.get("option", "")))
    elif path == "/api/conversation_close":
        return _act(lambda: e.close_conversation(body.get("girl", "")))
    elif path == "/api/conversation_send":
        return _act(lambda: house.conversation_reply(
            body.get("girl", ""), body.get("messages") or []))
    elif path == "/api/advance":
        def _advance():
            results = e.advance_evening()
            return {"results": results, "digest": e.state.get("last_digest")}
        return _act(_advance)
    elif path == "/api/buy":
        return _act(lambda: e.buy_item(_int(body, "idx")))
    elif path == "/api/gift":
        return _act(lambda: e.give_gift(body.get("girl", ""), _int(body, "idx")))
    elif path == "/api/salon":
        return _act(lambda: e.salon(body.get("girl", ""), body.get("hair"), body.get("style")))
    elif path == "/api/dismiss":
        return _act(lambda: e.dismiss(body.get("girl", "")))
    elif path == "/api/shoot":
        return _act(lambda: e.book_shoot(body.get("girl", ""), body.get("id", "")))
    elif path == "/api/shoot_press":
        return _act(lambda: e.press_shoot())
    elif path == "/api/shoot_drop":
        return _act(lambda: e.drop_shoot())
    elif path == "/api/library_update":
        return _act(lambda: e.update_library(
            body.get("first", ""), body.get("stances"),
            appearance=body.get("appearance"), traits=body.get("traits"),
            tolerance=body.get("tolerance"), gift_taste=body.get("gift_taste")))
    elif path == "/api/library_delete":
        first = body.get("first", "")

        def _del():
            lib = e.library()
            lib = [g for g in lib if g["first"].lower() != first.lower()]
            e._save_library(lib)
            return True
        return _act(_del)
    elif path == "/api/library_clear":
        return _act(lambda: e.clear_library())
    elif path == "/api/dress":
        return _act(lambda: e.dress_outfit(body.get("girl", ""),
                                           _int_top(body, "idx")))
    elif path == "/api/buy_improvement":
        return _act(lambda: e.buy_improvement(body.get("id", "")))
    elif path == "/api/date":
        return _act(lambda: e.date(body.get("girl", "")))
    elif path == "/api/packet":
        scene = body.get("scene", "session")
        try:
            with house.lock:
                text = e.prompt_packet(body.get("girl", ""), scene=scene)
            return 200, {"ok": True, "result": text}
        except ValueError as ex:
            return 400, {"ok": False, "error": str(ex)}
    elif path == "/api/lora":
        try:
            with house.lock:
                if body.get("library"):
                    e.set_library_lora(body.get("girl", ""), body.get("tag"))
                else:
                    e.set_lora_tag(body.get("girl", ""), body.get("tag"))
            return 200, {"ok": True, "result": True}
        except ValueError as ex:
            return 400, {"ok": False, "error": str(ex)}
    elif path == "/api/session":
        try:
            with house.lock:
                reply = house.session_reply(body.get("girl", ""),
                                            body.get("scene", "session"),
                                            body.get("messages", []))
            return 200, {"ok": True, "result": {"reply": reply}}
        except (ValueError, LLMError) as ex:
            return 400, {"ok": False, "error": str(ex)}
    elif path == "/api/session_load":
        try:
            with house.lock:
                t = house.session_transcript(body.get("girl", ""))
            return 200, {"ok": True, "result": t or {"messages": []}}
        except ValueError as ex:
            return 400, {"ok": False, "error": str(ex)}
    elif path == "/api/image":
        try:
            with house.lock:
                result = house.generate_image(body.get("kind", "portrait"),
                                              body.get("girl"),
                                              regen=bool(body.get("regen")),
                                              item_id=body.get("item_id"),
                                              ks_index=body.get("ks_index"),
                                              pic_id=body.get("pic_id"),
                                              beat=body.get("beat"),
                                              regular_id=body.get("regular_id"),
                                              direction=body.get("direction"),
                                              keep=body.get("keep"),
                                              nude=bool(body.get("nude")))
            return 200, {"ok": True, "result": result}
        except (ValueError, ImageError) as ex:
            return 400, {"ok": False, "error": str(ex)}
    elif path == "/api/room_keep":
        return _act(lambda: house.engine.bank_room_image(
            body.get("girl"), body.get("file", ""),
            direction=body.get("direction"), nude=bool(body.get("nude"))))
    elif path == "/api/room_idea":
        return _act(lambda: house.room_idea(body.get("girl"),
                                          body.get("messages") or []))
    elif path == "/api/pictorial":
        try:
            with house.lock:
                result = house.engine.shoot_pictorial(body.get("girl"),
                                                      body.get("id"))
            return 200, {"ok": True, "result": result}
        except ValueError as ex:
            return 400, {"ok": False, "error": str(ex)}
    elif path == "/api/image_clear":
        try:
            with house.lock:
                result = house.clear_image(body.get("girl"))
            return 200, {"ok": True, "result": result}
        except ValueError as ex:
            return 400, {"ok": False, "error": str(ex)}
    else:
        return 404, {"ok": False, "error": "unknown endpoint"}


def dispatch_import(house, name, data):
    """Raw-bytes card import: returns (code, payload)."""
    e = house.engine
    try:
        with house.lock:
            client = None
            if house.llm_enabled():
                try:
                    client = LLMClient(house.llm_config)
                except Exception:
                    client = None
            sheet = e.llm_import_sheet(data, source_name=name,
                                       llm_client=client)
            # tell the player which brain read the card - silent LLM
            # failures used to look like "the import route didn't work"
            how = "llm" if client is not None and sheet.get("llm_assisted") else (
                "llm-failed" if client is not None else "keywords")
            cfg_err = house.llm_config.get("_config_error", "")
            llm_err = sheet.get("llm_error", "")
        return 200, {"ok": True,
                    "result": {"name": sheet["name"], "read_by": how,
                               "config_error": cfg_err,
                               "llm_error": llm_err}}
    except ValueError as ex:
        return 400, {"ok": False, "error": str(ex)}
    except Exception as ex:
        return 400, {"ok": False, "error": "import failed: %s" % ex}



class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, "application/json", json.dumps(obj).encode("utf-8"))

    def _static(self, path):
        if path == "/":
            path = "/index.html"
        full = (STATIC_DIR / path.lstrip("/")).resolve()
        if not str(full).startswith(str(STATIC_DIR.resolve())) or not full.is_file():
            self._send(404, "text/plain", b"not found")
            return
        ctype = CONTENT_TYPES.get(full.suffix, "application/octet-stream")
        self._send(200, ctype, full.read_bytes())

    def _int(self, body, key):
        return _int_top(body, key)

    def _body_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/state":
            self._json(HOUSE.snapshot())
        elif path.startswith("/images/"):
            name = Path(path[len("/images/"):]).name  # basename only, no traversal
            full = HOUSE.images_dir / name
            if name.endswith(".png") and full.is_file():
                self._send(200, "image/png", full.read_bytes())
            else:
                self._send(404, "text/plain", b"not found")
        else:
            self._static(path)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/import":
            qs = parse_qs(urlparse(self.path).query)
            name = qs.get("name", ["card.png"])[0]
            length = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(length)
            code, payload = dispatch_import(HOUSE, name, data)
            self._json(payload, code)
            return
        code, payload = dispatch(HOUSE, path, self._body_json())
        self._json(payload, code)

def serve(port=8341, seed=None, state_dir=None):
    init_house(seed=seed, state_dir=state_dir)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8341)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--state-dir", default=None)
    args = ap.parse_args()
    serve(port=args.port, seed=args.seed, state_dir=args.state_dir)
    print("The Gilded Hour serving on http://127.0.0.1:%d" % args.port)
    threading.Event().wait()
