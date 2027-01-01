"""The Gilded Hour - game engine (M1).

All outcomes are deterministic engine math. No LLM, no images: the LLM and
image layers attach in later milestones and only ever add VOICE, never rolls.

M1 mechanics: Spirit (unifying score), salon wishes, the store + gift
economy with per-girl reception, quitting, and demand pricing derived from
the live client pool (the weekly hot list only seeds client tastes).
"""
import json
import random
from pathlib import Path

from .voices import voice_block, archetype_for_traits

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

STANCE_LABEL = {-2: "REFUSES", -1: "DISLIKES", 0: "TOLERATES", 1: "OK", 2: "ENJOYS"}
DEMAND_DIMS = ("hair", "chest", "heritage", "face")
HOTS_PER_WEEK = 3
CLIENT_TASTE_HOT_CHANCE = 0.55   # share of clients whose taste tracks the hot list

# CLIENT REQUESTS: some share of strangers arrives with a stated mood -
# a look, a hair color, a build. Booking a girl who fits pays a bonus on
# top of the night. Requests are opportunities, never gates: a night with
# an unmet request plays out on the normal MATCH/WORKABLE/MISS terms.
REQUEST_CHANCE = 0.35
REQUEST_BONUS_PCT = 0.15          # share of gross paid over for a fulfilled request
REQUEST_BONUS_CAP = 120
# body values are matched against the girl's body LIST (she may carry several
# words); the phrasings keep the ask colloquial the way a man would say it
# Body requests match the ONE body word on her sheet. Chest requests match
# the chest word. Phrasings stay colloquial, the way a man would say it.
REQUEST_BODY = {
    "very skinny": "a very skinny girl",
    "skinny": "a skinny girl",
    "slender": "a slender girl",
    "average": "a girl of average build",
    "chubby": "a chubby girl",
    "very fat": "a very fat girl",
}
REQUEST_CHEST = {
    "very small": "a girl with a very small chest",
    "small": "a girl with a small chest",
    "large": "a well-endowed girl",
    "very large": "a very full-chested girl",
}
REQUEST_MATERIALS = ("lace", "silk", "leather", "velvet", "fishnet",
                     "mesh", "satin")

# Trait modifiers to a girl's gift tolerance (how revealing a gift she accepts
# before it stings). Locked design: the store is a read-her-personality check.
TOLERANCE_MODS = {
    "flirtatious": 2, "vivacious": 2, "romantic": 1, "adventurous": 1,
    "rebellious": 1, "vain": 1, "playful": 1,
    "icy": -2, "stern": -2, "guarded": -1, "shy": -1, "anxious": -1,
    "maternal": -1, "cynical": 0,
}

# Keyword -> stance deltas for chara-card import derivation. Conservative:
# only strong signals move a stance; everything else stays TOLERATES (0).
IMPORT_STANCE_KEYWORDS = {
    "submissive": {"submission": 2, "dominance": -1},
    "dominant": {"dominance": 2, "submission": -1},
    "dominatrix": {"dominance": 2, "bds_m": 1},
    "masochist": {"bds_m": 2, "submission": 1},
    "sadist": {"bds_m": 2, "dominance": 1},
    "voyeur": {"voyeur": 2},
    "exhibitionist": {"exhibitionism": 2},
    "modest": {"exhibitionism": -2, "nudity": -1},
    "shy": {"exhibitionism": -1},
    "romantic": {"romance": 2},
    "vanilla": {"romance": 1},
    "feet": {"feet": 2},
    "anal": {"anal": 2},
    "rough": {"rough": 2},
    "gentle": {"gentle": 2},
    "soothing": {"soothing": 2},
    "aftercare": {"soothing": 2},
    "group": {"group": 2},
    "lingerie": {"lingerie": 2},
    "nude": {"nudity": 1},
}


TALK_OPTIONS = {
    "small_talk": {"label": "Small talk", "desc": "Easy conversation. Always works.", "base": 2},
    "compliment": {"label": "Compliment", "desc": "Tell her she looks good.", "base": 3},
    "listen":     {"label": "Listen to her day", "desc": "Let her vent. Extra comfort when she is low.", "base": 4},
    "house_talk": {"label": "House business", "desc": "Her input on the House. Loyal and bossy women like it.", "base": 2},
    "flirt":      {"label": "Flirt", "desc": "Risky - depends entirely on the woman.", "base": 1},
    "gossip":     {"label": "Gossip", "desc": "Street talk and House drama. Light, funny, nobody gets hurt.", "base": 2},
    "goof":       {"label": "Goof around", "desc": "Jokes, games, ridiculous what-ifs. She might actually laugh.", "base": 1},
    "deep_talk":  {"label": "Deep talk", "desc": "A real conversation. Awkward until trust is real.", "base": 0},
}

TALK_MODS = {
    "flirt": {"flirtatious": 3, "vivacious": 3, "romantic": 3, "icy": -3, "stern": -3,
              "guarded": -3, "shy": -1},
    "compliment": {"vain": 2},
    "listen": {"nurturing": 1, "anxious": 1, "maternal": 1},
    "house_talk": {"loyal": 2, "bossy": 2, "cynical": -1},
    "gossip": {"vivacious": 2, "bubbly": 2, "flirtatious": 1, "cynical": 1,
               "icy": -1, "stern": -1, "guarded": -1},
    "goof": {"vivacious": 2, "adventurous": 2, "playful": 2, "bubbly": 2,
             "flirtatious": 1, "anxious": 1, "icy": -2, "stern": -1,
             "guarded": -1},
    "deep_talk": {},
    "small_talk": {},
}


def _stance_roll(rng):
    r = rng.random()
    if r < 0.10:
        return -2
    if r < 0.25:
        return -1
    if r < 0.65:
        return 0
    if r < 0.85:
        return 1
    return 2


# LLM-returned heritage aliases -> canonical appearance.json vocab. The old
# prompt suggested 'Latina'/'White'/'Nordic' which are NOT vocab words, so
# imported girls carried heritage strings the rest of the game (demand dims,
# portrait prompts, filters) did not recognize.
HERITAGE_ALIASES = {
    "white": "Northern European", "caucasian": "Northern European",
    "nordic": "Northern European", "scandinavian": "Northern European",
    "european": "Northern European", "slavic": "Northern European",
    "russian": "Northern European", "eastern european": "Northern European",
    "latina": "Latin American", "latino": "Latin American",
    "hispanic": "Latin American", "latine": "Latin American",
    "black": "Sub-Saharan African", "african american": "Sub-Saharan African",
    "afro": "Sub-Saharan African", "nigerian": "Sub-Saharan African",
    "ethiopian": "Sub-Saharan African", "african": "Sub-Saharan African",
    "north african": "North African", "moroccan": "North African",
    "egyptian": "North African", "maghrebi": "North African",
    "asian": "East Asian", "east asian": "East Asian",
    "japanese": "East Asian", "korean": "East Asian", "chinese": "East Asian",
    "southeast asian": "Southeast Asian", "indian": "South Asian",
    "south asian": "South Asian", "desi": "South Asian",
    "middle eastern": "Middle Eastern", "persian": "Middle Eastern",
    "arab": "Middle Eastern", "mediterranean": "Mediterranean",
    "italian": "Mediterranean", "greek": "Mediterranean",
    "indigenous": "Indigenous American",
    "native american": "Indigenous American",
    "pacific islander": "Pacific Islander", "polynesian": "Pacific Islander",
    "mixed": "Mixed heritage",
}


def _canon_heritage(value, data):
    """Map an LLM-supplied heritage string onto the canonical vocab."""
    v = value.strip()
    if not v:
        return value
    vocab = (data.get("appearance") or {}).get("heritage") or []
    if v in vocab:
        return v
    low = v.lower()
    if low in HERITAGE_ALIASES:
        return HERITAGE_ALIASES[low]
    # case-insensitive vocab match
    for word in vocab:
        if word.lower() == low:
            return word
    return v  # unknown: keep as-is, review sheet lets Apollo fix it


# The nightly "word from the floor": when the LLM cannot be reached (or is
# off), the house writes the feedback line itself. Two slots - how she feels
# about tonight's booking (calibrated to her stances on its tags) and an
# optional aside from her Spirit band. Short, gameplay-focused, in her voice.
FEEDBACK_LOVED = [
    "I saw what was on the board and I'll be honest - I'm looking forward to this one.",
    "That's right up my street. Consider me in a very good mood about it.",
    "Finally, a booking I actually wanted. Don't let the others hear me say it.",
]
FEEDBACK_FINE = [
    "It's work. Not my favorite card in the deck, but I'll play it well.",
    "Sure. I've had worse nights, and I'll make this one count.",
    "It's a booking, not a romance - but I take every booking seriously.",
]
FEEDBACK_GRUDGING = [
    "I'll admit, that's not my first choice. But you sign the checks.",
    "That one comes with a face I'd rather not entertain. I'll still make it look easy.",
    "Not what I'd pick. But I don't pick - I deliver.",
]
FEEDBACK_TIRED = [
    "Fair warning - I'm running on fumes tonight, so keep it gentle.",
    "I'm tired, but I'll be good to them. That's all anyone can ask.",
]
FEEDBACK_BRIGHT = [
    "I'm in a good mood tonight - I have a feeling this will go well.",
    "Whatever happens, I'm walking into this one smiling.",
]


# The evening out, v0.7.47: a date is three moments, and in each one the
# player picks from the same three tones - sincere, playful, bold - in a
# seeded order. The engine owns the shape and the scoring; the API may dress
# the options in the player's own voice, but the concepts stay here. Every read
# banks one more photograph (v0.7.51): one the memory, two the memory and the
# closer, three all three; zero reads cost Spirit (the date gate is 60, so
# a bad night can drop her below the gate - real consequence, paced by the
# week-long cooldown).
DATE_THEMES = [
    "the first quiet lull, when the evening settles and it is just the two of you",
    "the middle hour, where a conversation either deepens or dies",
    "the last stretch, when it is almost time to go home",
]
DATE_OPTION_TEXT = {
    "sincere": [
        "You tell her the truth: this was the evening you were hoping for.",
        "You mean it when you say you are glad it is her across from you.",
        "You put the games down. Whatever is true, you say it straight.",
    ],
    "playful": [
        "You tease her about something small, just to watch her react.",
        "You make her laugh - the real one, the one she tries to hide.",
        "You turn the lull into a game and deal her in.",
    ],
    "bold": [
        "You let the distance between you close, and you do not apologize for it.",
        "You say the thing you have been circling all evening, plainly.",
        "You reach for her hand like it was always going to happen.",
    ],
}
CONCEPT_BRIEF = {
    "sincere": "honest, warm, straight from the heart - no games",
    "playful": "light, teasing, a little fun - making her laugh",
    "bold": "direct and confident, a little risky - closing the distance",
}
CONCEPT_GOOD = {
    "sincere": {"guarded", "shy", "anxious", "loyal", "maternal",
                "nurturing", "calm", "sweet", "warm", "elegant"},
    "playful": {"vivacious", "playful", "bubbly", "flirtatious",
                "adventurous", "romantic", "dry humor", "sardonic", "cynical"},
    "bold": {"flirtatious", "rebellious", "adventurous", "vain", "bossy"},
}
CONCEPT_BAD = {
    "sincere": {"flirtatious", "vivacious", "playful", "bubbly", "vain",
                "rebellious"},
    "playful": {"stern", "icy", "guarded", "anxious", "maternal", "calm"},
    "bold": {"shy", "sweet", "calm", "maternal", "nurturing", "anxious"},
}


# Old body words -> the plain scale. Several old words map to the same new
# word; the FIRST hit in BODY_MIGRATION order wins, so e.g. a girl who was
# both "curvy" and "slender" becomes "chubby" (weight first, not shape).
BODY_MIGRATION = [
    ("very skinny", "very skinny"), ("slim", "skinny"), ("skinny", "skinny"),
    ("average", "average"), ("curvy", "chubby"), ("chubby", "chubby"),
    ("plus-size", "very fat"), ("overweight", "chubby"),
    ("very fat", "very fat"), ("very obese", "very fat"),
    ("obese", "very fat"),
    ("slender", "slender"), ("athletic", "slender"), ("petite", "slender"),
]
CHEST_MIGRATION = {
    "flat": "very small", "very small": "very small", "small": "small",
    "average": "average", "large": "large", "huge": "very large",
    "very large": "very large",
}


def _migrate_appearance(girl, app):
    """Fold an old girl's appearance onto the plain vocab: one body word,
    height inside appearance, chest on the five-step scale. Idempotent."""
    a = girl.get("appearance")
    if not isinstance(a, dict):
        return
    if a.get("chest") in CHEST_MIGRATION:
        a["chest"] = CHEST_MIGRATION[a["chest"]]
    body = a.get("body")
    if isinstance(body, list) and body:
        words = [str(b).lower() for b in body]
        a["body"] = [new for old, new in BODY_MIGRATION if old in words][:1] or ["average"]
    elif isinstance(body, str) and body:
        a["body"] = [new for old, new in BODY_MIGRATION if old == body.lower()][:1] or ["average"]
    else:
        a["body"] = ["average"]
    # height used to live top-level as a list (imported girls only)
    if "height" not in a:
        old_h = girl.get("height")
        if isinstance(old_h, list) and old_h:
            a["height"] = "short" if ("short" in old_h or "petite" in old_h) else (
                "tall" if "tall" in old_h else "average")
        elif isinstance(old_h, str) and old_h in ("short", "tall"):
            a["height"] = old_h
        else:
            a["height"] = "average"
    if a.get("height") not in ("short", "average", "tall"):
        a["height"] = "average"
    if not isinstance(a.get("marks"), list):
        a["marks"] = []
    girl.pop("height", None)


class GameEngine:
    STARTING_CASH = 1200
    UPKEEP_PRESTIGE = 300      # weekly upkeep scales with the house, transparently:
    UPKEEP_STAFF = 80          #   prestige tier + headcount + improvements
    UPKEEP_IMPROVEMENT = 100
    START_REP = 30
    MAX_PRESTIGE = 5
    TALKS_PER_EVENING = 1
    TALK_TURNS = 3             # exchanges in a talk conversation (v0.7.42: was 4 - pace)
    ROOM_MOVES = 12            # base player moves in a room night (v0.6)
    ROOM_BONUS_CAP = 4         # most extra moves bonuses can add
    ROOM_SPIRIT_COST = 10      # a completed night costs her Spirit
    ROOM_RAPPORT_GAIN = 2      # ...and buys closeness
    DATE_MOVES = 5             # exchanges on a date night (v0.6)
    CLIENT_BASE = 2            # clients on night 1
    CLIENT_CAP = 6             # the street only sends so many
    MARKET_IMPORT_SLOTS = 2    # imported women in the market at once
    PRESTIGE_DROP_REP = 10     # bill day below this and the House slips
    BASE_BEDS = 2              # the two rooms that come with the House
    ROOM_COSTS = [1000, 2000]  # 3rd and 4th room; every room after is $5000
    ROOM_COST_AFTER = 5000
    MAX_BEDS = 6
    GIRL_CUT = 0.40            # girl keeps 40% of gross; house keeps 60%
    HIRE_FEE_BASE = 150
    MARKET_SIZE = 3
    STORE_SIZE = 8             # items on the shelves each day
    MAX_INVENTORY = 10         # gifts the player can hold
    SALON_COST = 100
    DATE_COST = 120
    DATE_COOLDOWN = 7          # one date per woman per week
    DATE_MOMENTS = 3           # decision points per evening (v0.7.47)
    DATE_FAIL_SPIRIT = -5      # a date where nothing landed (legacy fallback)
    DATE_MISS_RAPPORT = -1     # a missed moment on an edgy venue costs rapport too
    DATE_STREAK_PHOTO = 2      # two reads in a row banks the streak photograph
    DATE_STAGE = "confidante"  # rapport stage required for a date
    DATE_SPIRIT = 60
    SESSION_STAGE = "intimate"
    SESSION_SPIRIT = 70
    STAGES = ["stranger", "acquaintance", "friend", "confidante", "intimate", "devoted"]
    STAGE_AT = [0, 3, 8, 15, 25, 40]   # rapport needed per stage
    SPIRIT_QUIT = 10           # at or below this overnight -> she quits
    # The house has a reputation: the girls watch how you treat each
    # other. Dismissal costs the rest of the roster a little Spirit.
    DISMISS_SPIRIT_HIT = 10
    SPIRIT_WARN = 25           # at or below this -> a warning event
    # Work and Spirit (Apollo: 'the game is far too easy'). Sex work takes a
    # toll unless she is genuinely into the act: only acts whose tags she
    # actively enjoys (avg stance >= +1.5) give the small +5 bonus; anything
    # else drains her. Lighter acts (talking, teasing) chip her a little;
    # penetrative/intense acts chip her hard. A MISS stings on top of the
    # toll (and costs reputation). This is the money/burnout tension made
    # real: the lucrative jobs are the expensive ones emotionally.
    SPIRIT_WORK_BONUS = 5      # loved work (avg stance >= 1.5)
    SPIRIT_LIGHT_TOLL = 2      # greet/flirt/lingerie/strip/feet
    SPIRIT_INTENSE_TOLL = 4    # everything else (hand/jaw/anal/rough/group)
    SPIRIT_MISS_PENALTY = 3    # added when the booking went badly
    # VIP GROUP BOOKINGS: high-budget clients who "brought a friend" or a
    # partner expect a specific multi-person act. Failing to deliver it costs
    # double reputation (two people left unsatisfied) and doubles the Spirit
    # toll on the girl. A bold girl still caps at the usual work bonus.
    VIP_GROUP_REP_PENALTY = 4  # rep loss when a group client is dissatisfied
    VIP_GROUP_SPIRIT_MULT = 2  # Spirit toll multiplier for group bookings
    RECOVERY_GAIN = 10         # a girl with NO client booking recovers this much
    RECOVERY_CAP = 50          # ...but recovery only lifts her up TO 50, never past
    FORECLOSE_CASH = 600
    WISH_CHANCE = 0.30         # share of girls carrying a stated wish

    def __init__(self, seed=None, state_dir=None):
        if state_dir is None:
            raise ValueError("GameEngine requires an explicit state_dir (tests must isolate)")
        self.root = Path(state_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.library_path = self.root / "library.json"
        self.data = {}
        for name in ("names", "appearance", "personas", "services", "store", "pictorials", "regulars",
                     "improvements", "venues", "sets", "shoots", "archetypes", "moments"):
            self.data[name] = json.loads((DATA_DIR / (name + ".json")).read_text())
        self.services = {s["id"]: s for s in self.data["services"]["services"]}
        self.improvement_defs = {i["id"]: i for i in self.data["improvements"]["improvements"]}
        self.state = None

    # ---------------------------------------------------------------- setup

    def new_game(self, seed=None):
        if seed is None:
            seed = random.randrange(1, 10 ** 9)
        self.state = {
            "seed": seed, "day": 1, "cash": self.STARTING_CASH,
            "rep": self.START_REP, "prestige": 1, "won": False, "rooms": 0,
            "staff": [], "market": [], "clients": [], "bookings": [],
            "job_feedback": None,
            "talks_used": 0, "talked_today": [], "taken_first_names": [],
            "hot": [], "history": [], "events": [], "weeks_billed": 0,
            "rerolls": 0, "store": [], "inventory": [], "improvements": [],
            "regulars": {},
        }
        rng = random.Random(seed)
        self._refresh_hot_list(rng)
        for _ in range(2):
            self.state["staff"].append(self._gen_girl(rng))
        self._refresh_market()
        self._gen_store()
        self._new_clients()
        self.save()
        return self.state

    @classmethod
    def load(cls, state_dir):
        eng = cls(state_dir=state_dir)
        p = Path(state_dir) / "save.json"
        if not p.exists():
            raise FileNotFoundError("no save in " + str(state_dir))
        eng.state = json.loads(p.read_text())
        eng._migrate()
        return eng

    def _migrate(self):
        st = self.state
        st.setdefault("events", [])
        st.setdefault("improvements", [])
        st.setdefault("inventory", [])
        st.setdefault("store", [])
        st.setdefault("last_digest", None)
        st.setdefault("conversation", None)
        conv = st.get("conversation")
        if conv and conv.get("kind") == "date" and "moment_idx" not in conv:
            st["conversation"] = None  # an old date chat cannot resume
        st.setdefault("job_feedback", None)
        st.setdefault("loved_gift_tonight", [])
        st.setdefault("night_ledger", [])
        st.setdefault("rooms", 0)
        st.setdefault("night_open", False)
        for g in st.get("staff", []):
            g.setdefault("keepsakes", [])
            g.setdefault("pictorial_files", {})
        for g in st.get("staff", []):
            g.setdefault("outfit_today", None)
        for g in st.get("staff", []) + st.get("market", []):
            _migrate_appearance(g, self.data.get("appearance", {}))
        for g in st.get("staff", []) + st.get("market", []):
            if not g.get("archetype"):
                g["archetype"] = archetype_for_traits(self.data["archetypes"]["archetypes"], g.get("traits", []))
            if "mood" in g:
                g["spirit"] = g.pop("mood")
            g.setdefault("gifted", [])
            g.setdefault("tolerance", self._base_tolerance())
            g.setdefault("wish", None)
        st.setdefault("regulars", {})

    # ------------------------------------------------------------- regulars

    REGULAR_MIN_PRESTIGE = 2     # the town has to know the House first
    REGULAR_MAX_ACTIVE = 2       # a few close faces beat a room full of them
    REGULAR_SPAWN_CHANCE = 0.25  # per weekly refresh, per open slot
    REGULAR_MIN_SATISFACTION = 35  # below this he stops coming (and is gone)
    REGULAR_MISS_REP_PENALTY = 5   # a regular who leaves unhappy takes the
                                   # whole town's word with him (strangers: 2)
    REGULAR_GOOD_REP = {"MATCH": 4, "WORKABLE": 2}  # a night he talks about
    REGULAR_GOOD_CASH = {"MATCH": 0.25, "WORKABLE": 0.10}  # his tip jar
    REGULAR_BONUS_CAP = 200        # no matter how rich the night gets

    def regular_defs(self):
        return self.data["regulars"]["regulars"]

    def _spawn_regular(self, rng):
        """One new regular walks in at the weekly refresh: prestige gate, a
        hard cap on active faces, and a name no one else in the story wears.
        The record carries its own satisfaction - the bar IS the mechanic."""
        st = self.state
        if st["prestige"] < self.REGULAR_MIN_PRESTIGE:
            return None
        active = st.setdefault("regulars", {})
        if sum(1 for r in active.values() if r.get("satisfaction", 0) > 0) >= self.REGULAR_MAX_ACTIVE:
            return None
        taken = {n.lower() for n in st.get("taken_first_names", [])}
        taken |= {g["first"].lower() for g in st["staff"] + st["market"]}
        taken |= {r["def"]["first"].lower() for r in active.values() if "def" in r}
        pool = [d for d in self.regular_defs()
                if d["first"].lower() not in taken
                and d["id"] not in active]
        if not pool:
            return None
        defn = rng.choice(pool)
        active[defn["id"]] = {
            "def": defn, "satisfaction": 70, "visits": 0,
            "last_visit": None, "favourite_girl": None,
            "scenario_uses": 0,
        }
        st["new_regular"] = True  # the digest cue: play the arrival chime
        self._event("%s is a regular now - he hears the House has a new name in town." % defn["name"])
        return defn

    # Regular client ids live in their own band, far above any stranger id
    # (CLIENT_CAP is 6; 1000+ can never collide). This matters: _resolve_booking
    # and book() look clients up BY ID, and a collision books the wrong man.
    REGULAR_ID_BASE = 1000

    def _regular_clients(self, rng):
        """Regulars in tonight's client list. A regular with an EMPTY bar
        does not appear - the absence is the message. The record's day
        stamps travel with the client entry so resolution can update the
        right record without a second lookup."""
        st = self.state
        out = []
        for rid, rec in st.get("regulars", {}).items():
            sat = rec.get("satisfaction", 0)
            if sat <= 0:
                continue  # he stopped coming - and he is not coming back
            d = rec["def"]
            client = {
                "id": self.REGULAR_ID_BASE + len(out),
                "name": d["name"], "budget": d["budget"],
                "tags": list(d["tags"]),
                "taste_dim": d["taste_dim"], "taste_value": d["taste_value"],
                "type": "regular",
                "regular": rid,
                "regular_satisfaction": sat,
                "regular_blurb": d.get("blurb", ""),
                "regular_scenario": d.get("scenario"),
            }
            out.append(client)
        return out

    def _regular_view(self):
        """The regulars registry for the snapshot: definition, bar, and the
        story beats (visits, last visit, favourite girl, scenario uses)."""
        st = self.state
        out = []
        for rid, rec in st.get("regulars", {}).items():
            d = rec.get("def", {})
            out.append({
                "id": rid, "name": d.get("name", rid), "first": d.get("first", ""),
                "blurb": d.get("blurb", ""),
                "tags": list(d.get("tags", [])),
                "budget": d.get("budget", 0),
                "taste_dim": d.get("taste_dim"), "taste_value": d.get("taste_value"),
                "favourite_service": d.get("favourite_service"),
                "scenario": d.get("scenario"),
                "satisfaction": rec.get("satisfaction", 0),
                "visits": rec.get("visits", 0),
                "last_visit": rec.get("last_visit"),
                "favourite_girl": rec.get("favourite_girl"),
                "scenario_uses": rec.get("scenario_uses", 0),
            })
        return out

    def _regular_serve(self, client, outcome, girl):
        """The satisfaction math, applied when a regular is served. He came
        for HER (the girl he booked most recently wins the slot - the player
        chooses who his night belongs to). MATCH is a night he talks about
        for a month; WORKABLE keeps him coming; a MISS is the kind of night
        he does not come back from easily. The scenario spend is the image
        hook: serving him spends one of his stored moments (see
        scenario_uses) - the Dressing Room renders them when he is around."""
        st = self.state
        rec = st.get("regulars", {}).get(client.get("regular"))
        if rec is None:
            return None
        delta = {"MATCH": +15, "WORKABLE": +8, "MISS": -25}[outcome]
        rec["satisfaction"] = max(0, min(100, rec.get("satisfaction", 0) + delta))
        rec["visits"] = rec.get("visits", 0) + 1
        rec["last_visit"] = st["day"]
        if rec["satisfaction"] <= 0:
            self._event("%s has stopped coming. The chair stays empty." % rec["def"]["name"])
        else:
            self._event("%s leaves %s - satisfaction %d." % (
                rec["def"]["name"],
                {"MATCH": "glowing", "WORKABLE": "pleased", "MISS": "quiet"}[outcome],
                rec["satisfaction"]))
        # the favourite-girl slot: whoever served him most recently owns the
        # next visit's scenario (the player steers it by booking choices)
        if outcome != "MISS":
            rec["favourite_girl"] = girl["first"]
        return rec

    def _regular_night_end(self):
        """What the empty chair does overnight. A regular who was NOT served
        tonight does not lose satisfaction - life happens, he was never
        promised - but the bar never refills on its own either: a regular
        who is not being WORTHY of his visits slowly cools (-3/night), and
        an empty bar is a man who has stopped showing up for good."""
        st = self.state
        served = set()
        for rid, rec in st.get("regulars", {}).items():
            if rec.get("satisfaction", 0) <= 0:
                continue
            if any(c.get("regular") == rid for c in st.get("clients", [])
                   if c.get("_served")):
                served.add(rid)
        cooled = []
        for rid, rec in st.get("regulars", {}).items():
            sat = rec.get("satisfaction", 0)
            if sat <= 0 or rid in served:
                continue
            rec["satisfaction"] = max(0, sat - 3)
            if rec["satisfaction"] <= 0:
                cooled.append(rec["def"]["name"])
        for name in cooled:
            self._event("%s has stopped coming around. Some chairs stay empty." % name)
        return cooled

    def regular_scenario(self, client):
        """The regular's scenario for tonight - his stored moment, spent on
        serving him. The Dressing Room and the digest both read it; the
        image pipeline gets his prompt through the client entry."""
        st = self.state
        rec = st.get("regulars", {}).get(client.get("regular"))
        if rec is None:
            return None
        return rec["def"].get("scenario")

    def save(self):
        (self.root / "save.json").write_text(json.dumps(self.state, indent=1))

    def _event(self, msg):
        self.state["events"].insert(0, msg)
        del self.state["events"][50:]
        # the nightly ledger records every planning-phase event so the
        # end-of-night summary can show the player everything that happened
        led = self.state.setdefault("night_ledger", [])
        led.append({"day": self.state["day"], "text": msg})

    # ---------------------------------------------------------- generation

    def _refresh_hot_list(self, rng):
        app = self.data["appearance"]
        dims = list(DEMAND_DIMS)
        rng.shuffle(dims)
        self.state["hot"] = [{"dim": d, "value": rng.choice(app[d])} for d in dims[:HOTS_PER_WEEK]]

    def _base_tolerance(self):
        return 4

    def _roll_body(self, rng, app):
        """Body = exactly ONE word on the plain scale (very skinny .. very fat).
        One word only: two words can contradict each other ("curvy + slender")
        and confuse the image generator."""
        return [rng.choice(app["body"])]

    def _roll_marks(self, rng, app):
        """Marks are mostly nothing. Common marks (tattoos, piercings,
        glasses, freckles) are modest; skin marks (scars, birthmark,
        vitiligo) are RARE - each is its own small roll, so most girls
        carry none and only a few carry one."""
        marks = []
        common = app.get("marks", [])
        if common and rng.random() < 0.35:
            marks.append(rng.choice(common))
            if rng.random() < 0.15:
                marks.append(rng.choice([m for m in common if m not in marks]))
        for rare in app.get("rare_marks", []):
            if rng.random() < 0.08:
                marks.append(rare)
        return marks

    def _tolerance(self, traits):
        tol = self._base_tolerance() + sum(TOLERANCE_MODS.get(t, 0) for t in traits)
        return max(0, min(10, tol))

    def _heritage_for_name(self, first, last, rng, app):
        """Pick heritage consistent with the chosen names. First name is the
        primary signal; last name votes too (50/50) so mixed backgrounds read
        naturally. Falls back to 'Mixed heritage' when neither name maps."""
        by_name = (self.data.get("names") or {}).get("heritage_by_name") or {}
        fmap = by_name.get("first") or {}
        lmap = by_name.get("last") or {}
        vocab = app.get("heritage") or []
        candidates = [v for v in (fmap.get(first), lmap.get(last)) if v]
        if not candidates:
            return "Mixed heritage" if "Mixed heritage" in vocab else (
                rng.choice(vocab) if vocab else "Mixed heritage")
        if len(candidates) == 1:
            return candidates[0]
        return rng.choice(candidates)

    def _gen_girl(self, rng):
        st = self.state
        pool = [n for n in self.data["names"]["first"] if n not in st["taken_first_names"]]
        if not pool:
            raise RuntimeError("name pool exhausted")
        first = rng.choice(pool)
        st["taken_first_names"].append(first)
        last = rng.choice(self.data["names"]["last"])
        app = self.data["appearance"]
        appearance = {
            "age": rng.choice([18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30,
                               33, 35, 38, 41, 44, 47, 50, 55, 60, 65]),
            "hair": rng.choice(app["hair"]),
            "hair_style": rng.choice(app.get("hair_style", ["long straight"])),
            "chest": rng.choice(app["chest"]),
            # Body = exactly one word on the plain scale (never two, so
            # never contradictory). Height is its own word.
            "body": self._roll_body(rng, app),
            "height": rng.choice(app.get("height", ["average"])),
            "face": rng.choice(app["face"]),
            # heritage follows the NAME, not a free roll: a woman named Yuki
            # should not be "North African" and a blonde Vivian should not be
            # "South Asian". Last name gets a 50/50 vote (mixed families are
            # real); the first name wins ties. Apollo: names/appearances must
            # stop contradicting each other.
            "heritage": self._heritage_for_name(first, last, rng, app),
            "marks": self._roll_marks(rng, app),
        }
        grng = random.Random("%s:%s" % (st["seed"], first))
        tags = self.data["services"]["tags"]
        stances = {t: _stance_roll(grng) for t in tags}
        p = self.data["personas"]
        arch = rng.choice(self.data["archetypes"]["archetypes"])
        # Two traits from her archetype's pool (coherent), one from the
        # global pool (surprise) - she is recognizably HER, not a blend.
        traits = rng.sample(arch["traits"], k=2)
        rest = [t for t in p["traits"] if t not in traits]
        traits.append(rng.choice(rest))
        wish = None
        if rng.random() < self.WISH_CHANCE:
            # wishes can be for a color, a style, or a piece of makeup.
            # Makeup wishes are category-level ("she's been eyeing that
            # crimson lipstick") - ANY item of the wished category fulfills it.
            r = rng.random()
            mk_cats = [c for c in self.data["store"]["categories"]
                       if self.data["store"]["categories"][c].get("makeup")]
            if mk_cats and r < 0.3:
                wish = {"kind": "makeup", "value": rng.choice(mk_cats)}
            elif r < 0.65 and app.get("hair_style"):
                wish = {"kind": "hair_style", "value": rng.choice(
                    [h for h in app["hair_style"] if h != appearance.get("hair_style", "")])}
            else:
                wish = {"kind": "hair", "value": rng.choice(
                    [h for h in app["hair"] if h != appearance["hair"]])}
        girl = {
            "first": first, "name": first + " " + last, "appearance": appearance,
            "stances": stances, "traits": traits, "archetype": arch["id"], "tolerance": self._tolerance(traits),
            "gift_taste": rng.choice(p["gifts"]),
            "skill": rng.randint(3, 9), "spirit": 60,
            "rapport": 0, "stage": "stranger", "wages_owed": 0,
            "hired_day": st["day"], "outfits": [], "gifted": [], "wish": wish,
            "keepsakes": [],
            "imported": False,
        }
        return girl

    def _refresh_market(self):
        st = self.state
        rng = random.Random("%s:market:%s" % (st["seed"], st["weeks_billed"]))
        st["market"] = [self._gen_girl(rng) for _ in range(self.MARKET_SIZE)]
        st["market"].extend(self._import_candidates())

    def _import_candidates(self):
        """Imported women work the market's rotation - they are never hired
        over the back door. Up to MARKET_IMPORT_SLOTS of them show per weekly
        refresh, rotating deterministically so a big library cycles through."""
        st = self.state
        taken = {n.lower() for n in st["taken_first_names"]}
        pool = sorted((g for g in self.library() if g["first"].lower() not in taken),
                      key=lambda g: g["first"].lower())
        if not pool:
            return []
        slots = min(self.MARKET_IMPORT_SLOTS, len(pool))
        # Randomized each weekly refresh: which imported women walk the market
        # is a surprise, not a fixed rotation. Seeded by the playthrough seed
        # plus the week, so a given week is reproducible but different weeks
        # (and different playthroughs) show different women.
        rng = random.Random("%s:imports:%s" % (st["seed"], st["weeks_billed"]))
        picks = rng.sample(pool, slots)
        out = []
        for entry in picks:
            girl = json.loads(json.dumps(entry))
            girl["imported"] = True
            out.append(girl)
        return out

    def _insert_import_now(self, sheet):
        """A fresh import walks in immediately if the market has room for her."""
        st = self.state
        have = sum(1 for g in st["market"] if g.get("imported"))
        if have >= self.MARKET_IMPORT_SLOTS:
            return False
        if sheet["first"].lower() in {g["first"].lower() for g in st["market"]}:
            return False
        girl = json.loads(json.dumps(sheet))
        girl["imported"] = True
        st["market"].append(girl)
        return True

    def _tier_revealing(self, rng, lo, hi, tier):
        """Price tier biases how bold the piece is (v0.7.48, Apollo): budget
        pieces roll the modest half of the category range, mid pieces the
        full range, luxury pieces the bold half plus one (capped at hi+1).
        Same category, same favor - the luxury version is simply the BOLDER
        version of it. Money buys revealing, and revealing is what the
        closet, the pictorial gates, and the bolder looks are made of - so
        the spend-up choice now has a mechanical reason to exist. The risk
        is real and visible: a bold piece past her tolerance is a Spirit
        loss, so luxury only pays off with a woman who can take it."""
        span = hi - lo
        if tier <= 0:
            return rng.randint(lo, lo + max(0, span // 2))
        if tier == 1:
            return rng.randint(lo, hi)
        return min(rng.randint(lo + (span + 1) // 2, hi) + 1, hi + 1)

    def _gen_store(self):
        st = self.state
        rng = random.Random("%s:store:%s" % (st["seed"], st["day"]))
        sd = self.data["store"]
        items = []
        # de-duplicate within the day's store: no two items share the same
        # color, material, or style word if avoidable - the old generator drew
        # independently from small pools and produced piles of near-identical
        # names (and contradictions like 'black leather silk blouse'). Each
        # pick now avoids words already used that day until the pool runs dry,
        # then falls back to a free draw.
        used = {"colors": set(), "materials": set(), "styles": set(),
                "finishes": set(), "makeup_styles": set()}

        def fresh(pool_key, avoid=()):
            pool = sd[pool_key]
            # 'styles' and 'makeup_styles' share vocabulary (classic, bold,
            # dramatic...) - avoid words used from EITHER pool, so a day's
            # names never repeat a style word across clothing and makeup
            used_words = set(used[pool_key])
            if pool_key in ("styles", "makeup_styles"):
                other = "makeup_styles" if pool_key == "styles" else "styles"
                used_words |= set(used[other])
            avail = [w for w in pool
                     if w not in used_words and w not in avoid]
            word = rng.choice(avail) if avail else rng.choice(pool)
            used[pool_key].add(word)
            return word

        # Words in labels that imply a material - used to detect if the
        # category label already specifies composition, in which case we
        # skip the separate material slot to avoid contradictions like
        # "leather cozy knit sweater" or "ribbon whimsical silk blouse".
        MATERIAL_WORDS = set(sd["materials"]) | {"knit", "silk", "leather"}

        for i in range(self.STORE_SIZE):
            cat = rng.choice(list(sd["categories"]))
            c = sd["categories"][cat]
            lo, hi = c["revealing"]
            if c.get("makeup"):
                # Makeup is named color + FINISH + style + label - never a
                # material ("crimson lace romantic lipstick" is nonsense).
                # Bold colors (crimson, red, ...) run bolder: +1 revealing,
                # capped at hi + 1 so the nudge never becomes an economy.
                # Makeup skews to the cheaper tiers - small affordable treats.
                tier = rng.choices([0, 1, 2], weights=[5, 3, 1])[0]
                price = rng.randint(sd["tiers"][tier][0], sd["tiers"][tier][1])
                color = fresh("colors")
                name = "%s %s %s %s" % (color, fresh("finishes"),
                                        fresh("makeup_styles"), c["label"].lower())
                rev = self._tier_revealing(rng, lo, hi, tier)
                if color in set(sd.get("bold_colors", [])):
                    rev = min(rev + 1, hi + 1)
                items.append({
                    "id": i,
                    "name": name,
                    "category": cat, "revealing": rev, "tier": tier,
                    "favor": c["favor"], "price": price,
                })
                continue
            tier = rng.choices([0, 1, 2], weights=[4, 3, 2])[0]
            price = rng.randint(sd["tiers"][tier][0], sd["tiers"][tier][1])
            label_lower = c["label"].lower()
            label_words = set(label_lower.split())
            # Does the label already contain a material word? (e.g. "silk
            # blouse", "knit sweater", "silk robe") If so, we do NOT prepend
            # a separate material - the label IS the material spec.
            label_has_material = bool(label_words & MATERIAL_WORDS)
            if label_has_material:
                # name = color + style + label (no separate material)
                name = "%s %s %s" % (fresh("colors"), fresh("styles"), label_lower)
            else:
                mat = fresh("materials", avoid=label_words)
                name = "%s %s %s %s" % (fresh("colors"), mat,
                                        fresh("styles"), label_lower)
            items.append({
                "id": i,
                "name": name,
                "category": cat,
                "revealing": self._tier_revealing(rng, lo, hi, tier),
                "tier": tier, "favor": c["favor"], "price": price,
            })
        st["store"] = items

    def _make_request(self, rng, app):
        """One stated mood for a stranger client. The text is rendered at
        generation time so the UI just reads it; the kind/value carry the
        check. Default gender is male - the house's trade, spoken plainly."""
        kind = rng.choices(["hair", "body", "chest", "look"],
                           weights=[3, 3, 2, 2])[0]
        if kind == "hair":
            val = rng.choice(app["hair"])
            text = "He's in the mood for someone with %s hair." % val
        elif kind == "body":
            val = rng.choice(list(REQUEST_BODY))
            text = "He's in the mood for %s." % REQUEST_BODY[val]
        elif kind == "chest":
            val = rng.choice(list(REQUEST_CHEST))
            text = "He's in the mood for %s." % REQUEST_CHEST[val]
        else:
            val = rng.choice(REQUEST_MATERIALS)
            text = "He's in the mood for someone in %s." % val
        return {"kind": kind, "value": val, "text": text}

    def request_satisfied(self, girl, req):
        """Does this girl fit the client's stated mood? Appearance kinds read
        off her permanently; a 'look' reads off what she is WEARING tonight -
        including the accessories that ride along, so a lace choker counts.
        She can be re-dressed into any request only by owning the pieces."""
        a = girl.get("appearance", {})
        kind, val = req.get("kind"), req.get("value")
        if kind == "hair":
            return a.get("hair") == val
        if kind == "chest":
            return a.get("chest") == val
        if kind == "body":
            return val in a.get("body", [])
        if kind == "look":
            words = set()
            for name in self.worn_outfit_names(girl):
                words.update(name.lower().split())
            return val.lower() in words
        return False

    def _new_clients(self):
        st = self.state
        weeks = (st["day"] - 1) // 7
        n = min(self.CLIENT_CAP,
                self.CLIENT_BASE + weeks + st["rep"] // 25 + (st["prestige"] - 1))
        rng = random.Random(st["seed"] * 1000 + st["day"])
        tags = self.data["services"]["tags"]
        app = self.data["appearance"]
        clients = []
        for i in range(n):
            if st["hot"] and rng.random() < CLIENT_TASTE_HOT_CHANCE:
                h = rng.choice(st["hot"])
                dim, val = h["dim"], h["value"]
            else:
                dim = rng.choice(list(DEMAND_DIMS))
                val = rng.choice(app[dim])
            budget = rng.choice([80, 120, 160, 200, 260, 320, 400])
            client = {
                "id": i, "name": "Client %d" % (i + 1),
                "budget": budget,
                "tags": rng.sample(tags, k=rng.randint(2, 4)),
                "taste_dim": dim, "taste_value": val,
                "type": rng.choices(["one-nighter", "regular", "connoisseur", "hard"],
                                    weights=[5, 3, 2, 1])[0],
            }
            # VIP GROUP clients: budget >= 320 means they brought someone and
            # expect a specific multi-person act, or they leave dissatisfied.
            # The $400 guest is rare and prestigious - she brought a girl along.
            # CRITICAL: the demanded act MUST be affordable within the budget,
            # or the client can never be served (group clients accept only their
            # act) and become an automatic reputation hit. So we only offer an
            # act whose price <= budget; if the budget cannot cover a group act,
            # we raise the budget to the act's price (they brought a friend and
            # came prepared to pay).
            if budget >= 400 and rng.random() < 0.25:
                client["group"] = "mff"
                client["group_label"] = "brought a girl along - expects Threesome, MFF"
                client["budget"] = max(budget, 400)
            elif budget >= 320:
                # a $320 budget covers Blowjob x2 ($320) but not Threesome MFM
                # ($350); a $400 budget covers both. Only offer what he can pay.
                if budget >= 350:
                    pick = rng.choice(["mfm", "bj2"])
                else:
                    pick = "bj2"
                if pick == "mfm":
                    client["group"] = "mfm"
                    client["group_label"] = "brought a friend - expects Threesome, MFM"
                    client["budget"] = max(budget, 350)
                else:
                    client["group"] = "bj2"
                    client["group_label"] = "brought a friend - expects Blowjob x2"
                    client["budget"] = max(budget, 320)
            # a stated mood rides on strangers only - group clients arrive
            # with an act in mind, not a look, and regulars carry their own
            # tastes and scenarios
            if not client.get("group") and rng.random() < REQUEST_CHANCE:
                client["request"] = self._make_request(rng, app)
            clients.append(client)
        # regulars are the faces the town keeps: they join the list with
        # their own satisfaction bar, and the weekly refresh is also when a
        # NEW regular first hears about the House (prestige-gated)
        st["clients"] = clients + self._regular_clients(rng)
        if rng.random() < self.REGULAR_SPAWN_CHANCE:
            self._spawn_regular(rng)
        st["bookings"] = []

    # ------------------------------------------------------------- helpers

    def _find_staff(self, first):
        for g in self.state["staff"]:
            if g["first"].lower() == first.lower():
                return g
        raise ValueError("%s is not on staff" % first)

    def upkeep_breakdown(self):
        st = self.state
        parts = {
            "prestige": self.UPKEEP_PRESTIGE * st["prestige"],
            "staff": self.UPKEEP_STAFF * len(st["staff"]),
            "improvements": self.UPKEEP_IMPROVEMENT * len(st.get("improvements", [])),
        }
        parts["total"] = sum(parts.values())
        return parts

    def bill_nights_left(self):
        n = (-self.state["day"]) % 7
        return n  # 0 = bills collected when tonight ends

    def improvement_names(self):
        return [self.improvement_defs[i]["name"] for i in self.state["improvements"]
                if i in self.improvement_defs]

    def profit_multiplier(self):
        mult = 1.0
        for i in self.state["improvements"]:
            d = self.improvement_defs.get(i)
            if d:
                mult += d["profit_pct"] / 100.0
        return mult

    def buy_improvement(self, imp_id):
        st = self.state
        self._require_planning()
        d = self.improvement_defs.get(imp_id)
        if d is None:
            raise ValueError("No such improvement")
        if imp_id in st["improvements"]:
            raise ValueError("The House already has that")
        if st["cash"] < d["cost"]:
            raise ValueError("Can't afford it")
        st["cash"] -= d["cost"]
        st["improvements"].append(imp_id)
        self._event("The House improves: %s (-$%d)." % (d["name"], d["cost"]))
        self.save()
        return True

    # ------------------------------------------------------ pictorials

    PICTORIAL_COOLDOWN_DEFAULT = 5

    def pictorial_defs(self):
        """The eight relationship pictorials PLUS one 'look reveal' per
        completed-set definition: finishing a look unlocks a dedicated
        dressing sequence for it - nude but for her jewelry, then the pieces
        layering on, then the completed look in full. The reveal is gated by
        the set itself (requires_set), not by stage or Spirit: the wardrobe
        IS the relationship here."""
        defs = list(self.data["pictorials"]["pictorials"])
        for s in self.data["sets"]["sets"]:
            defs.append({
                "id": "look_" + s["id"],
                "name": s["name"] + " Reveal",
                "stage": "stranger",
                "spirit": 0,
                "requires_set": s["id"],
                "cooldown": 7,
                "blurb": s["blurb"],
                "setting": ("in the private dressing room of an exclusive "
                            "house, before a tall gilded mirror, soft warm "
                            "light"),
                "beats": [
                    "she stands nude but for her jewelry and makeup, "
                    "unhurried and entirely at ease, before the mirror",
                    "mid-dressing, the first pieces of the look on, her "
                    "hands caught adjusting one of them",
                    "the completed look worn in full, standing straight, "
                    "the picture of a woman who knows exactly how she "
                    "appears",
                ],
            })
        return defs

    def look_reveal_wear(self, girl, defn, beat):
        """(outfits, makeup) for one frame of a look reveal. The wardrobe is
        NOT tonight's draw - it is the set itself, layered frame by frame:
        beat 0 is nude but for her jewelry/accessories and makeup, beat 1
        adds every piece but the last, beat 2 wears the completed look in
        full. Pieces come from her gifted items (any reaction - the closet
        is the closet), most recently gifted per category; accessories ride
        in every frame; pieces that ARE accessories (a choker in the set)
        appear once, not twice."""
        sdef = next((s for s in self.data["sets"]["sets"]
                     if s["id"] == defn.get("requires_set")), None)
        if sdef is None:
            return None
        pieces = []
        for cat in sdef["parts"]:
            item = next((it for it in reversed(girl.get("gifted", []))
                         if it.get("category") == cat), None)
            if item is not None:
                pieces.append(item["name"])
        acc = [it["name"] for it in self.worn_extras(girl)
               if it.get("category") in self.ACCESSORY_CATEGORIES]
        makeup = [it["name"] for it in self.worn_makeup(girl)]
        if beat <= 0:
            outfits = list(acc)
        elif beat == 1:
            outfits = list(acc) + pieces[:-1]
        else:
            outfits = list(acc) + pieces
        # de-dup, order preserved (a set piece that is also an accessory)
        seen, out = set(), []
        for n in outfits:
            if n not in seen:
                seen.add(n)
                out.append(n)
        return out, makeup

    def _pictorial_unlock_why(self, defn, girl):
        """Why she cannot do this pictorial yet (None = she can). Stage and
        Spirit are hers; prestige and the revealing-look requirement belong
        to the House and what you have given her."""
        if self.STAGES.index(girl["stage"]) < self.STAGES.index(defn["stage"]):
            return "%s and up" % defn["stage"]
        if girl["spirit"] < defn.get("spirit", 60):
            return "Spirit %d+" % defn.get("spirit", 60)
        req_p = defn.get("requires_prestige")
        if req_p and self.state["prestige"] < req_p:
            return "House prestige %d+" % req_p
        req_rev = defn.get("requires_gifted_revealing")
        if req_rev and not any(it.get("revealing", 0) >= req_rev
                               for it in girl.get("gifted", [])):
            return "a look of revealing %d+" % req_rev
        req_set = defn.get("requires_set")
        if req_set:
            if req_set in girl.get("sets_complete", []):
                return None
            sname = next((s["name"] for s in self.data["sets"]["sets"]
                          if s["id"] == req_set), req_set)
            return "complete the %s look" % sname
        return None

    def _pictorial_cooldown_why(self, defn, girl):
        """The re-shoot cooldown - separate from the unlock gate. A set she
        has shot before stays unlocked (her album is hers); the cooldown
        only blocks the RE-SHOOT and its reward, never the viewer or the
        album. (Playtest bug: folding the cooldown into the unlock gate
        made a shot set flip to 'Locked' the moment you shot it.)"""
        last = (girl.get("pictorial_log") or {}).get(defn["id"])
        cd = defn.get("cooldown", self.PICTORIAL_COOLDOWN_DEFAULT)
        if last is not None and self.state["day"] - last < cd:
            return "%d night%s until the next set" % (
                cd - (self.state["day"] - last),
                "" if cd - (self.state["day"] - last) == 1 else "s")
        return None

    def pictorial_view(self, girl):
        """Every pictorial with its state for one woman - the Dressing Room
        renders this. Unlocked entries carry the beats so the viewer can
        develop them one by one."""
        out = []
        for defn in self.pictorial_defs():
            why = self._pictorial_unlock_why(defn, girl)
            cd_why = self._pictorial_cooldown_why(defn, girl)
            last = (girl.get("pictorial_log") or {}).get(defn["id"])
            out.append({"id": defn["id"], "name": defn["name"],
                        "blurb": defn.get("blurb", ""),
                        "stage": defn["stage"],
                        "spirit": defn.get("spirit", 60),
                        "cooldown": defn.get("cooldown", self.PICTORIAL_COOLDOWN_DEFAULT),
                        "unlocked": why is None, "why": why or "",
                        "cooldown_why": cd_why or "",
                        # a pictorial is ONE-SHOT in the player's eyes (Apollo,
                        # v0.7.41): once shot, the album is hers forever. Gates
                        # and cooldown govern the RE-shoot and nothing else -
                        # that is what can_shoot is for.
                        "can_shoot": why is None and cd_why is None,
                        # `shot` = it has been shot before, so an album exists.
                        # Viewing the album keys off THIS, not the current
                        # gates: a set you developed stays viewable even if her
                        # Spirit later dips below the requirement. The gates
                        # only ever govern RE-shooting.
                        "shot": last is not None,
                        "beats": list(defn["beats"]),
                        "last_day": last})
        return out

    def shoot_pictorial(self, girl_first, pictorial_id):
        """The moment a pictorial is shot: stage gate, Spirit gate, House
        gate, cooldown - then the album. NO gameplay bonuses (Apollo,
        v0.7.44): pictorials pay nothing - no Spirit, no rapport, no Rep.
        They used to, and the rewards were farmable: shoot one for the
        Spirit, wait out the cooldown, shoot another. A pictorial is a
        MEMORY, not a mechanic; the relationship that unlocks it is the
        reward. The log doubles as the cooldown AND the persistence across
        runs: it lives on the woman, and the library copy of her keeps it."""
        st = self.state
        self._require_planning()
        girl = self._find_staff(girl_first)
        defn = next((d for d in self.pictorial_defs() if d["id"] == pictorial_id), None)
        if defn is None:
            raise ValueError("No such pictorial")
        why = self._pictorial_unlock_why(defn, girl)
        if why:
            raise ValueError("%s is not ready for %s yet - %s." % (girl["first"], defn["name"], why))
        cd_why = self._pictorial_cooldown_why(defn, girl)
        if cd_why:
            raise ValueError("%s was shot recently - %s." % (defn["name"], cd_why))
        first_time = defn["id"] not in (girl.get("pictorial_log") or {})
        girl.setdefault("pictorial_log", {})[defn["id"]] = st["day"]
        self._event("%s shoots %s - %s."
                    % (girl["first"], defn["name"],
                       "the House will be talking about this one" if first_time else "another set for the album"))
        self.save()
        return {"id": defn["id"], "name": defn["name"],
                "first_time": first_time,
                "beats": list(defn["beats"]), "setting": defn["setting"]}

    # ------------------------------------------------------ photoshoots

    # v0.7.54 (Apollo): a photoshoot is a TOY, not a ladder rung - the three
    # photographs ARE the reward, no rapport, ever. The tension is the
    # wardrobe gate (she must own something at the shoot's level) versus her
    # HIDDEN tolerance (v0.7.52): a bold girl in a demure shoot is bored, a
    # modest girl pushed past her line refuses - and pressing a girl who is
    # already running low on Spirit is how you lose her.
    SHOOT_COOLDOWN_DEFAULT = 5
    SHOOT_REFUSE_DIFF = 5      # brief minus tolerance; at or above -> refusal
    SHOOT_GREAT_DELTA = 8      # brief within her comfort (-3..+1)
    SHOOT_BORED_DELTA = -4     # brief far below her comfort (<= -4)
    SHOOT_STRAINED_DELTA = -6  # brief just past her comfort (2..4)
    SHOOT_PRESSED_DELTA = -12  # she posed under protest
    PRESS_SPIRIT_LINE = 30     # pressing at or below this Spirit -> walkout

    def shoot_wear(self, girl, defn):
        """What she wears on camera: the piece she OWNS that fits the brief
        best - the wardrobe gate cashing out in front of the lens. Within 3
        of the brief's revealing score counts as fitting; a bold piece worn
        for a modest shoot (or nothing that fits) falls back to the house
        default, which the prompt builder renders as the blouse and slacks.
        Makeup rides along with the keepsake wardrobe."""
        outfits, makeup = self.worn_keepsake(girl)
        brief = defn.get("revealing", 0)
        req = defn.get("requires_revealing", 0)
        best = None  # (gap, revealing, name)
        for it in girl.get("gifted", []):
            rev = it.get("revealing", 0)
            if rev < req:
                continue
            gap = abs(rev - brief)
            if best is None or gap < best[0] or (gap == best[0] and rev > best[1]):
                best = (gap, rev, it.get("name"))
        if best is not None and best[0] <= 3:
            return [best[2]], makeup
        return [], makeup

    def shoot_defs(self):
        return self.data["shoots"]["shoots"]

    def _shoot_why(self, defn, girl):
        """The wardrobe gate: the shoot is only bookable if she already owns
        something at the shoot's revealing level. The Boutique feeds the
        dressing room feeds the camera - the collect-a-thon cashing out."""
        req = defn.get("requires_revealing", 0)
        if req and not any(it.get("revealing", 0) >= req
                           for it in girl.get("gifted", [])):
            return "she needs a gift of revealing %d+ first" % req
        return None

    def _shoot_cooldown_why(self, defn, girl):
        last = (girl.get("shoot_log") or {}).get(defn["id"])
        cd = defn.get("cooldown", self.SHOOT_COOLDOWN_DEFAULT)
        if last is not None and self.state["day"] - last < cd:
            return "%d night%s until the next one" % (
                cd - (self.state["day"] - last),
                "" if cd - (self.state["day"] - last) == 1 else "s")
        return None

    def shoot_view(self, girl):
        """Every shoot type with its state for one woman - the roster sheet
        books from this, the Dressing Room shows the albums."""
        out = []
        for defn in self.shoot_defs():
            why = self._shoot_why(defn, girl)
            cd_why = self._shoot_cooldown_why(defn, girl)
            last = (girl.get("shoot_log") or {}).get(defn["id"])
            out.append({"kind": "shoot", "id": defn["id"], "name": defn["name"],
                        "blurb": defn.get("blurb", ""),
                        "revealing": defn.get("revealing", 0),
                        "studio_fee": defn.get("studio_fee", 0),
                        "her_fee": defn.get("her_fee", 0),
                        "cooldown": defn.get("cooldown", self.SHOOT_COOLDOWN_DEFAULT),
                        "unlocked": why is None, "why": why or "",
                        "cooldown_why": cd_why or "",
                        "can_shoot": why is None and cd_why is None,
                        "shot": last is not None,
                        "beats": ["frame"] * len(defn.get("beats", [])),
                        "last_day": last})
        return out

    def _shoot_quality(self, diff):
        """The symmetric gap model: the shoot's revealing brief against her
        HIDDEN tolerance. Comfortable is the jackpot; past her line she is
        strained; far below it she is bored by the whole exercise. (A diff
        at or above SHOOT_REFUSE_DIFF never gets here - she refuses.)"""
        if 2 <= diff <= 4:
            return "strained", self.SHOOT_STRAINED_DELTA
        if -3 <= diff <= 1:
            return "great", self.SHOOT_GREAT_DELTA
        return "bored", self.SHOOT_BORED_DELTA

    def book_shoot(self, girl_first, shoot_id):
        """Book and pay for a shoot. The studio fee is paid up front and is
        gone if she refuses. On completion she earns her fee (the House
        books it), the day is logged (cooldown + album), and the quality of
        the session lands on her Spirit - the numbers stay out of the event
        text (v0.7.52): the reaction is the feedback."""
        st = self.state
        self._require_planning()
        if st.get("last_shoot_day") == st["day"]:
            raise ValueError("One photoshoot per night - the studio is busy")
        girl = self._find_staff(girl_first)
        defn = next((d for d in self.shoot_defs() if d["id"] == shoot_id), None)
        if defn is None:
            raise ValueError("No such photoshoot")
        why = self._shoot_why(defn, girl)
        if why:
            raise ValueError("%s - %s." % (defn["name"], why))
        cd_why = self._shoot_cooldown_why(defn, girl)
        if cd_why:
            raise ValueError("%s was shot recently - %s." % (defn["name"], cd_why))
        fee = defn.get("studio_fee", 0)
        if st["cash"] < fee:
            raise ValueError("Can't afford the studio")
        st["cash"] -= fee
        st["last_shoot_day"] = st["day"]
        diff = defn.get("revealing", 0) - girl.get("tolerance", 4)
        if diff >= self.SHOOT_REFUSE_DIFF:
            # the fee is gone - the studio was booked - and the choice is
            # the player's: press her, or let it go
            st["shoot_pending"] = {"girl": girl["first"], "id": defn["id"],
                                   "day": st["day"]}
            self._event("%s refuses to pose for %s."
                        % (girl["first"], defn["name"]))
            self.save()
            return {"outcome": "refused", "id": defn["id"],
                    "name": defn["name"], "fee_lost": fee}
        quality, delta = self._shoot_quality(diff)
        girl["spirit"] = max(0, min(100, girl["spirit"] + delta))
        girl.setdefault("shoot_log", {})[defn["id"]] = st["day"]
        st["cash"] += defn.get("her_fee", 0)
        st.pop("shoot_pending", None)
        line = {"great": "%s was a natural in front of the camera.",
                "bored": "%s found the whole thing beneath her.",
                "strained": "%s got through the shoot, but it showed."}
        self._event(line[quality] % girl["first"])
        self.save()
        return {"outcome": "shot", "quality": quality, "id": defn["id"],
                "name": defn["name"], "spirit_delta": delta,
                "her_fee": defn.get("her_fee", 0),
                "beats": len(defn.get("beats", []))}

    def press_shoot(self):
        """Press a girl who refused. Apollo's rule: pressing only makes her
        WALK when her Spirit is already low - a woman with fight left poses
        under protest and resents it; a woman at the edge is gone, and a
        walkout reserves her name like any quit."""
        st = self.state
        self._require_planning()
        pend = st.get("shoot_pending")
        if not pend or pend.get("day") != st["day"]:
            raise ValueError("There is no refused shoot waiting")
        girl = self._find_staff(pend["girl"])
        defn = next((d for d in self.shoot_defs() if d["id"] == pend["id"]), None)
        st.pop("shoot_pending", None)
        if girl["spirit"] <= self.PRESS_SPIRIT_LINE:
            st["staff"].remove(girl)
            self._event("%s walked out on the House." % girl["name"])
            self.save()
            return {"outcome": "walkout", "name": girl["name"]}
        girl["spirit"] = max(0, girl["spirit"] + self.SHOOT_PRESSED_DELTA)
        girl.setdefault("shoot_log", {})[defn["id"]] = st["day"]
        st["cash"] += defn.get("her_fee", 0)
        self._event("%s posed for the shoot under protest." % girl["first"])
        self.save()
        return {"outcome": "shot", "quality": "pressed", "id": defn["id"],
                "name": defn["name"], "spirit_delta": self.SHOOT_PRESSED_DELTA,
                "her_fee": defn.get("her_fee", 0),
                "beats": len(defn.get("beats", []))}

    def drop_shoot(self):
        """Let a refused shoot go. No penalty beyond the lost studio fee."""
        st = self.state
        self._require_planning()
        if not st.get("shoot_pending") or st["shoot_pending"].get("day") != st["day"]:
            raise ValueError("There is no refused shoot waiting")
        st.pop("shoot_pending", None)
        self._event("You call the shoot off. The studio fee is gone.")
        self.save()
        return {"outcome": "dropped"}

    # ------------------------------------------------------ dates and sessions

    def set_lora_tag(self, girl_first, tag):
        """Attach a LoRA tag (e.g. <lora:person:1>) to a woman's portrait.
        Works for staff, market candidates, and library imports alike - the
        tag rides at the end of every prompt she generates. (The old version
        only searched staff, so a library girl's tag save failed with a
        confusing 'not on your roster' error that the UI swallowed.)"""
        st = self.state
        for g in st["staff"]:
            if g["first"].lower() == girl_first.lower():
                g["lora_tag"] = (tag or "").strip() or None
                self.save()
                return g["first"]
        for g in st["market"]:
            if g["first"].lower() == girl_first.lower():
                g["lora_tag"] = (tag or "").strip() or None
                self.save()
                return g["first"]
        lib = self.library()
        for g in lib:
            if g["first"].lower() == girl_first.lower():
                g["lora_tag"] = (tag or "").strip() or None
                self._save_library(lib)
                return g["first"]
        raise ValueError("She is not on your roster, market, or library")

    def set_library_lora(self, girl_first, tag):
        lib = self.library()
        for g in lib:
            if g["first"].lower() == girl_first.lower():
                g["lora_tag"] = (tag or "").strip() or None
                self._save_library(lib)
                return g["first"]
        raise ValueError("No one by that name in the library")

    def _date_ready(self, girl):
        if self.STAGES.index(girl["stage"]) < self.STAGES.index(self.DATE_STAGE):
            return "She is not close enough for a date yet (%s and up)." % self.DATE_STAGE
        if girl["spirit"] < self.DATE_SPIRIT:
            return "%s's Spirit is too low for a date right now." % girl["first"]
        last = girl.get("last_date_day")
        if last is not None and self.state["day"] - last < self.DATE_COOLDOWN:
            return "You were out with %s recently - give it a few nights." % girl["first"]
        return None

    def venue_why(self, venue, girl, cash=True):
        """Why this venue is not open yet, or None. The first unmet gate
        wins, in the order a player would fix them: closeness, then the
        house, then the wardrobe, then the purse."""
        if self.STAGES.index(girl["stage"]) < self.STAGES.index(venue["stage"]):
            return "You need to be %s with her first." % venue["stage"]
        req = venue.get("requires_improvement")
        if req and req not in self.state.get("improvements", []):
            name = next((i["name"] for i in self.data["improvements"]["improvements"]
                         if i["id"] == req), req)
            return "Build the %s first." % name
        need = venue.get("requires_gifted_revealing")
        if need and not any(it["revealing"] >= need for it in girl.get("gifted", [])):
            return "Give her something revealing %d or more first." % need
        if cash and self.state["cash"] < venue["cost"]:
            return "You need $%d - you have $%d." % (venue["cost"], self.state["cash"])
        return None

    def venue_available(self, venue, girl):
        """Stage + room + wardrobe gates only - the purse is checked
        separately in open_date, after the venue is picked."""
        return self.venue_why(venue, girl, cash=False) is None

    def venue_spirit(self, venue, girl):
        """Edgy venues cost Spirit unless her temperament runs bold - the
        store\'s tolerance mechanic, extended to the evening out."""
        d = venue["spirit"]
        bold = venue.get("spirit_bold")
        if d < 0 and bold is not None and girl.get("tolerance", 4) >= 7:
            return bold
        return d

    def venue_rapport(self, venue, girl):
        """Rapport paid on a good evening. Edgy venues take rapport
        instead of giving it - the photo is the only reward."""
        return venue.get("rapport", 0)

    def venue_miss(self, venue):
        """(spirit, rapport) cost of ONE missed moment, scaled by tier."""
        return (venue.get("miss_spirit", self.DATE_FAIL_SPIRIT),
                venue.get("miss_rapport", 0))

    def pick_venue(self, girl):
        """The engine chooses the evening; the LLM only describes it."""
        st = self.state
        rng = random.Random("%s:date:%s:%d" % (st["seed"], girl["first"], st["day"]))
        pool = [v for v in self.data["venues"]["venues"]
                if self.venue_available(v, girl)]
        return rng.choice(pool)

    def available_venues(self, girl):
        """Venues this girl can go to (stage + improvements gate)."""
        return [v for v in self.data["venues"]["venues"]
                if self.venue_available(v, girl)]

    def open_date(self, girl_first, venue_id=None):
        st = self.state
        if st.get("conversation"):
            raise ValueError("You are already with someone")
        girl = self._find_staff(girl_first)
        why = self._date_ready(girl)
        if why:
            raise ValueError(why)
        if venue_id:
            venue = next((v for v in self.data["venues"]["venues"]
                          if v["id"] == venue_id), None)
            if venue is None:
                raise ValueError("Unknown venue")
            why = self.venue_why(venue, girl)
            if why:
                raise ValueError(why)
        else:
            venue = self.pick_venue(girl)
        cost = venue["cost"]
        if st["cash"] < cost:
            raise ValueError("Can\'t afford %s ($%d)" % (venue["name"], cost))
        st["cash"] -= cost
        st["conversation"] = {"girl": girl["first"], "kind": "date",
                              "venue": venue["id"], "moment_idx": 0,
                              "reads": 0, "cards": {}}
        self.save()
        return dict(st["conversation"], venue=venue,
                    spirit=self.venue_spirit(venue, girl))

    # ------------------------------------------------ the evening out

    def date_moment(self, girl_first):
        """One decision point of the evening. The engine owns the shape: the
        same three tones (sincere/playful/bold) in a seeded order, the same
        three themes across venues. The API may dress the options in the
        player's voice; the concepts - and the scoring - stay here."""
        st = self.state
        conv = st.get("conversation")
        if not conv or conv.get("kind") != "date":
            raise ValueError("No date open with %s" % girl_first)
        if conv.get("girl", "").lower() != girl_first.lower():
            raise ValueError("No date open with %s" % girl_first)
        idx = conv.get("moment_idx", 0)
        if idx >= self.DATE_MOMENTS:
            raise ValueError("The evening is over")
        venue = next((v for v in self.data["venues"]["venues"]
                      if v["id"] == conv.get("venue")), None)
        pool = (self.data.get("moments") or {}).get("venues", {}).get(conv.get("venue")) or []
        if pool and idx < len(pool):
            mom = pool[idx]
            card = {"concepts": ["sincere", "playful", "bold"],
                    "theme": mom["scene"], "tell": mom["tell"],
                    "tell_tone": mom["tell_tone"], "tone": mom["tone"],
                    "options": list(DATE_OPTION_TEXT["sincere"][:1]) + list(DATE_OPTION_TEXT["playful"][:1]) + list(DATE_OPTION_TEXT["bold"][:1])}
            # seeded order so the player never learns a fixed slot
            rng = random.Random("%s:moment:%s:%d:%d"
                                % (st["seed"], conv["girl"], st["day"], idx))
            order = [0, 1, 2]
            rng.shuffle(order)
            card["concepts"] = [["sincere", "playful", "bold"][i] for i in order]
            card["options"] = [card["options"][i] for i in order]
        else:
            rng = random.Random("%s:moment:%s:%d:%d"
                                % (st["seed"], conv["girl"], st["day"], idx))
            concepts = ["sincere", "playful", "bold"]
            rng.shuffle(concepts)
            card = {"concepts": concepts, "theme": DATE_THEMES[idx],
                    "options": [rng.choice(DATE_OPTION_TEXT[c]) for c in concepts]}
        conv.setdefault("cards", {})[str(idx)] = card
        self.save()
        return {"n": idx + 1, "total": self.DATE_MOMENTS,
                "theme": card["theme"], "tell": card.get("tell", ""),
                "concepts": list(card["concepts"]),
                "options": list(card["options"])}

    def date_choose(self, girl_first, idx):
        """The player picks one of the three replies. The engine scores it
        against who she actually is - traits, Spirit band, how far apart you
        still are - and after the third moment the evening resolves."""
        st = self.state
        conv = st.get("conversation")
        if not conv or conv.get("kind") != "date":
            raise ValueError("No date open with %s" % girl_first)
        if conv.get("girl", "").lower() != girl_first.lower():
            raise ValueError("No date open with %s" % girl_first)
        girl = self._find_staff(conv["girl"])
        m_idx = conv.get("moment_idx", 0)
        if m_idx >= self.DATE_MOMENTS:
            raise ValueError("The evening is over")
        card = (conv.get("cards") or {}).get(str(m_idx))
        if card is None:
            self.date_moment(girl_first)
            card = conv["cards"][str(m_idx)]
        if not (0 <= idx < 3):
            raise ValueError("No such reply")
        concept = card["concepts"][idx]
        read, reasons = self._score_read(girl, concept, card)
        venue = next((v for v in self.data["venues"]["venues"]
                      if v["id"] == conv.get("venue")), None)
        miss_spirit = miss_rapport = 0
        if read:
            conv["reads"] = conv.get("reads", 0) + 1
            conv["streak"] = conv.get("streak", 0) + 1
            if conv["streak"] >= self.DATE_STREAK_PHOTO and not conv.get("streak_photo"):
                conv["streak_photo"] = True
        else:
            conv["streak"] = 0
            if venue is not None:
                miss_spirit, miss_rapport = self.venue_miss(venue)
                girl["spirit"] = max(0, min(100, girl["spirit"] + miss_spirit))
                girl["rapport"] = max(0, girl["rapport"] + miss_rapport)
        conv["moment_idx"] = m_idx + 1
        out = {"n": m_idx + 1, "total": self.DATE_MOMENTS,
               "read": read, "why": reasons,
               "miss_spirit": miss_spirit, "miss_rapport": miss_rapport,
               "streak": conv.get("streak", 0), "streak_photo": bool(conv.get("streak_photo")),
               "read_line": "You read her." if read else "That missed."}
        if conv["moment_idx"] >= self.DATE_MOMENTS:
            out["done"] = True
            out["summary"] = self._resolve_date(conv["girl"])
        else:
            out["done"] = False
        self.save()
        return out

    def _score_read(self, girl, concept, card=None):
        """Does this tone land with THIS woman? The venue moment's true
        tone is the read; the visible tell points at a tone but sometimes
        lies. Traits, her Spirit band, the stage, and her archetype swing
        the score. Bold is the high-risk/high-reward tone by design."""
        score = 0
        reasons = []
        if card and card.get("tone"):
            if concept == card["tone"]:
                score += 2
                reasons.append("The tell was true: she needed %s." % concept)
            elif concept == card.get("tell_tone"):
                score -= 1
                reasons.append("You followed the tell - and the tell lied. She needed %s." % card["tone"])
            else:
                reasons.append("You missed her entirely - she needed %s." % card["tone"])
        tones = (self.data.get("moments") or {}).get("archetype_tones", {}).get(girl.get("archetype"))
        if tones:
            if concept == tones.get("primary"):
                score += 1
                reasons.append("It suits who she is at her core.")
            elif concept == tones.get("anti"):
                score -= 1
                reasons.append("It clashes with who she is at her core.")
        for t in girl.get("traits", []):
            if t in CONCEPT_GOOD[concept]:
                score += 1
                reasons.append("Her %s side reads that as exactly right." % t)
            elif t in CONCEPT_BAD[concept]:
                score -= 1
                reasons.append("Her %s side bristled at that." % t)
        if concept == "bold":
            spirit = girl["spirit"]
            if spirit < 70:
                score -= 1
                reasons.append("She is stretched thin tonight - pressure reads as pressure.")
            elif spirit >= 85:
                score += 1
                reasons.append("She is glowing - she is up for the dance.")
            if self.STAGES.index(girl["stage"]) < self.STAGES.index("intimate"):
                score -= 1
                reasons.append("Too familiar for how far apart you still are.")
            else:
                score += 1
                reasons.append("You are close enough that the risk reads as trust.")
        return (1 if score >= 1 else 0), reasons

    def _resolve_date(self, girl_first):
        """The evening pays (or costs). Every read banks one more photograph
        (v0.7.51): one read the memory alone, two the memory and the closer
        beat, three all three; zero reads cost Spirit and bank nothing.
        Either way the week-long cooldown starts - the evening happened,
        whatever came of it."""
        st = self.state
        girl = self._find_staff(girl_first)
        conv = st.get("conversation") or {}
        venue = next((v for v in self.data["venues"]["venues"]
                      if v["id"] == conv.get("venue")), None)
        if venue is None:
            raise ValueError("Unknown venue")
        reads = conv.get("reads", 0)
        if reads >= 1:
            delta = self.venue_spirit(venue, girl)
            girl["spirit"] = max(0, min(100, girl["spirit"] + delta))
            gain = self.venue_rapport(venue, girl)
            girl["rapport"] = max(0, girl["rapport"] + gain)
            girl["last_date_day"] = st["day"]
            tier = 2 if (reads == self.DATE_MOMENTS or conv.get("streak_photo")) else 1
            girl.setdefault("keepsakes", []).append(
                {"day": st["day"], "venue": venue["id"],
                 "name": venue["name"], "pov": venue["pov"],
                 "reads": reads,  # v0.7.51: one read, one photograph
                 "tier": tier, "beat_files": {}})
            self._advance_stage(girl)
            beat_note = (", and the scandal beat is hers to develop"
                         if reads >= self.DATE_MOMENTS
                         else (", the closer beat is hers to develop"
                               if reads >= 2 else ""))
            self._event("%s's evening at %s - %d of %d moments read. (Spirit %+d, rapport %+d%s)"
                        % (girl_first, venue["name"], reads, self.DATE_MOMENTS,
                           delta, gain, beat_note))
            st["conversation"] = None
            return {"reads": reads, "tier": tier, "spirit_delta": delta,
                    "rapport_gain": gain, "keepsake": girl["keepsakes"][-1],
                    "streak_photo": bool(conv.get("streak_photo")),
                    "photo_bonus": bool(venue.get("photo_bonus")),
                    "edgy": bool(venue.get("edgy")), "venue": venue["name"]}
        girl["spirit"] = max(0, min(100, girl["spirit"] + self.DATE_FAIL_SPIRIT))
        girl["last_date_day"] = st["day"]
        self._event("%s's evening at %s fell flat - not one moment landed. (Spirit %+d)"
                    % (girl_first, venue["name"], self.DATE_FAIL_SPIRIT))
        st["conversation"] = None
        return {"reads": 0, "tier": 0, "spirit_delta": self.DATE_FAIL_SPIRIT,
                "rapport_gain": 0, "keepsake": None, "streak_photo": False,
                "photo_bonus": bool(venue.get("photo_bonus")),
                "edgy": bool(venue.get("edgy")), "venue": venue["name"]}

    def date(self, girl_first):
        self._require_planning()
        """Legacy flat date (CLI): venue chosen by the engine, paid in full."""
        st = self.state
        girl = self._find_staff(girl_first)
        why = self._date_ready(girl)
        if why:
            raise ValueError(why)
        venue = self.pick_venue(girl)
        if st["cash"] < venue["cost"]:
            raise ValueError("Can\'t afford %s ($%d)" % (venue["name"], venue["cost"]))
        st["cash"] -= venue["cost"]
        girl["last_date_day"] = st["day"]
        delta = self.venue_spirit(venue, girl)
        girl["spirit"] = max(0, min(100, girl["spirit"] + delta))
        girl["rapport"] += venue["rapport"]
        self._advance_stage(girl)
        self.save()
        return {"venue": venue["name"], "spirit": girl["spirit"],
                "rapport": girl["rapport"], "stage": girl["stage"]}

    def session_ready(self, girl):
        if self.STAGES.index(girl["stage"]) < self.STAGES.index(self.SESSION_STAGE):
            return "She is not close enough yet (%s and up)." % self.SESSION_STAGE
        if girl["spirit"] < self.SESSION_SPIRIT:
            return "%s's Spirit is too low right now." % girl["first"]
        return None

    def session_system(self, girl_first, scene="session", moves_left=None):
        """System prompt for the in-app session chat: who she is, what you
        share, and the scene. The LLM voices her; the game keeps the truth."""
        st = self.state
        girl = self._find_staff(girl_first)
        if scene == "session":
            why = self.session_ready(girl)
            if why:
                raise ValueError(why)
        conv = None
        venue = None
        conv0 = st.get("conversation") or {}
        if conv0.get("kind") == "date" and conv0.get("girl", "").lower() == girl_first.lower():
            venue = next((v for v in self.data["venues"]["venues"]
                          if v["id"] == conv0.get("venue")), None)
        if venue is None and scene == "talk":
            conv = st.get("conversation")
            if not conv or conv["girl"].lower() != girl_first.lower() or not conv.get("option"):
                raise ValueError("No conversation open with %s" % girl_first)
        outfits = self.worn_outfit_names(girl)
        history = [h for h in st["history"] if h["girl"] == girl["name"]][-6:]
        a = girl["appearance"]
        lines = [
            "You are %s, a woman of %d working at an exclusive house. " % (girl["name"], a["age"]),
            "Stay in character at all times. Speak in first person, with the voice and temperament below - "
            "casually, the way people actually talk (the voice rules below are not optional).",
            "",
            "APPEARANCE: %s build; %s height; %s chest; %s hair; %s heritage; %s face%s." % (
                ", ".join(a["body"]), a.get("height", "average"), a["chest"],
                a["hair"], a["heritage"], a["face"],
                "; " + ", ".join(a["marks"]) if a.get("marks") else ""),
            "PERSONALITY: %s." % ", ".join(girl["traits"]),
        ]
        lines += voice_block(girl["traits"], self.data["archetypes"]["archetypes"], girl.get("archetype"))
        lines += [
            "She is %s with you (rapport %d); her Spirit today is %d/100 - a low Spirit means she is tired or troubled, not cold." % (
                girl["stage"], girl["rapport"], girl["spirit"]),
            "She enjoys: %s. She refuses: %s." % (
                ", ".join(t.replace("_", " ") for t, v in sorted(girl["stances"].items()) if v == 2) or "nothing specified",
                ", ".join(t.replace("_", " ") for t, v in sorted(girl["stances"].items()) if v == -2) or "nothing"),
            "",
            "YOUR LIMITS - IMPORTANT: you are a character in a conversation, "
            "NOT the game master. You cannot make anything actually happen in "
            "the House or in the player's life. Specifically, you CANNOT:",
            "- Promise or arrange real outcomes: no 'I'll run away with you', "
            "no 'I'll quit the House', no 'I'll save up to leave', no promises "
            "of meetings, gifts, money, or future events. The game decides all "
            "of that, through the player's actions.",
            "- Change your own mind, your relationship stage, your Spirit, or "
            "the player's cash or rep. Those are mechanical states you know "
            "nothing about moving.",
            "- Narrate or decide the player's words, actions, or feelings.",
            "You MAY express feelings, hints, wishes, and flirtation in the "
            "moment - 'someday', 'if things were different', 'stay a little "
            "longer' are all fine as FEELING. What is not fine is treating "
            "them as a plan that will come true. Keep the romance in the "
            "conversation, not in the contract.",
        ]
        if outfits:
            lines.append("She is wearing what you gave her: %s." % ", ".join(outfits))
        if girl.get("lora_tag"):
            lines.append("(Note: her likeness is rendered with the LoRA tag %s when you generate her images.)" % girl["lora_tag"])
        if history:
            lines.append("Recent history you share: " + "; ".join(
                "night %d, %s - %s" % (h["day"], h["service"], h["outcome"]) for h in history) + ".")
        if venue is not None:
            lines.append("")
            lines.append("SCENE: %s. The two of you are out for the evening - %s. "
                         "Warm, character-driven; this is her night away from the House." % (venue["name"], venue["pov"]))
            lines.append("Keep it a real back-and-forth: short, warm, human replies. You are the only character; the player speaks for himself. Never narrate the player's words or actions.")
            if moves_left is not None and moves_left <= 2:
                lines.append("(The evening is winding down - begin steering toward a natural close: a lingering look, a last word, the cab home.)")
        elif scene == "talk":
            opt = TALK_OPTIONS[conv["option"]]
            lines.append("")
            lines.append("SCENE: The two of you have slipped away for a quiet, private conversation - %s. %s" % (opt["label"], opt["desc"]))
            lines.append("Keep it a real back-and-forth: short, warm, human replies. You are the only character; the player speaks for himself. Never narrate the player's words or actions.")
            if moves_left is not None and moves_left <= 2:
                lines.append("(The night is running late - begin steering toward a natural close: she checks the time, mentions the floor, wraps up warmly.)")
        elif scene == "date":
            lines.append("")
            lines.append("SCENE: The two of you are out for the evening - a date. Warm, romantic, character-driven. Play her as you know her: this is a woman getting to know the person who runs her house.")
        else:
            lines.append("")
            lines.append("SCENE: A private session in her room at the House. This is a private adult fiction scene between two consenting adults. Write in her voice, responsive and in character. Keep the pacing human - let the scene breathe through conversation and description.")
        if moves_left is not None and moves_left <= 2 and scene != "talk":
            lines.append("(The night is running late - begin steering toward a natural close: she pulls close, murmurs about the hour, and wraps the evening warmly.)")
        return "\n".join(lines)

    def prompt_packet(self, girl_first, scene="session"):
        """Build the text packet the player feeds to THEIR OWN tools.

        The game ships no content; this is scaffolding - persona, shared
        history, relationship state, and scene tags - so the player's LLM
        and image tools can do the rest, privately.
        """
        st = self.state
        girl = self._find_staff(girl_first)
        if scene == "session":
            why = self.session_ready(girl)
            if why:
                raise ValueError(why)
        from .prompts import girl_prompt
        outfits = self.worn_outfit_names(girl)
        history = [h for h in st["history"] if h["girl"] == girl["name"]][-8:]
        lines = [
            "== ROLEPLAY SCENE: %s ==" % scene.upper(),
            "",
            "WHO: %s, %d." % (girl["name"], girl["appearance"]["age"]),
            "Appearance: %s; %s height; %s chest; %s hair; %s; %s face." % (
                ", ".join(girl["appearance"]["body"]), girl["appearance"].get("height", "average"),
                girl["appearance"]["chest"], girl["appearance"]["hair"],
                girl["appearance"]["heritage"], girl["appearance"]["face"]),
            "Personality: %s." % ", ".join(girl["traits"]),
        ]
        lines += voice_block(girl["traits"], self.data["archetypes"]["archetypes"], girl.get("archetype"))
        lines += [
            "Her temperament: %s (she accepts gifts up to revealing %d/10)." % (
                girl.get("temperament", "moderate"), girl.get("tolerance", 4)),
            "Your relationship: %s (rapport %d). Her Spirit today: %d/100." % (
                girl["stage"], girl["rapport"], girl["spirit"]),
            "She enjoys (services she loves): %s." % ", ".join(
                t for t, v in sorted(girl["stances"].items()) if v == 2) or "nothing in particular yet",
            "She tolerates: %s." % ", ".join(
                t for t, v in sorted(girl["stances"].items()) if v == 0) or "-",
            "She refuses: %s." % ", ".join(
                t for t, v in sorted(girl["stances"].items()) if v == -2) or "-",
        ]
        if outfits:
            lines.append("What she wears from you: %s." % ", ".join(outfits))
        if history:
            lines.append("")
            lines.append("RECENT HISTORY TOGETHER:")
            for h in history:
                lines.append("- Night %d: %s for %s - %s." % (
                    h["day"], h["service"], h["client"], h["outcome"]))
        ks = girl.get("keepsakes", [])
        if ks:
            lines.append("")
            lines.append("KEEPSAKES (POV photos you two have made - scene descriptors for your image tool):")
            for k in ks[-4:]:
                lines.append("- night %d, %s: %s" % (k["day"], k["name"], k["pov"]))
        lines.append("")
        if scene == "date":
            lines.append("SCENE: A date - the two of you out on the town, or a quiet "
                         "evening at the House. Warm, romantic, character-driven.")
        else:
            lines.append("SCENE: A private session in her room at the House. "
                         "Whatever happens next is yours to write with your own tools.")
            lines.append("PACING: she has until midnight - let the night have a shape.")
        lines.append("")
        lines.append("IMAGE PROMPT (for your image tool):")
        lines.append(girl_prompt(girl, scene, outfits))
        return "\n".join(lines)

    def staff_cap(self):
        """Beds are built, not inherited: prestige no longer raises the cap.
        Two rooms come with the House; each further room holds one more
        woman, up to MAX_BEDS."""
        return self.BASE_BEDS + self.state.get("rooms", 0)

    def room_cost(self):
        """Price of the next room: $1000, $2000, then $5000 each. None when
        the House is at maximum capacity."""
        n = self.state.get("rooms", 0)
        if self.BASE_BEDS + n >= self.MAX_BEDS:
            return None
        if n < len(self.ROOM_COSTS):
            return self.ROOM_COSTS[n]
        return self.ROOM_COST_AFTER

    def build_room(self):
        st = self.state
        cost = self.room_cost()
        if cost is None:
            raise ValueError("The House is at maximum capacity")
        if st["cash"] < cost:
            raise ValueError("Can't afford the %d room" % cost)
        st["cash"] -= cost
        st["rooms"] = st.get("rooms", 0) + 1
        self._event("A new room is ready - the House can hold %d women. (-$%d)"
                    % (self.staff_cap(), cost))
        self.save()
        return cost

    def demand_hits(self, dim, value):
        return sum(1 for c in self.state["clients"]
                   if c["taste_dim"] == dim and c["taste_value"] == value)

    def demand_premium(self, girl):
        total = 0.0
        for dim in DEMAND_DIMS:
            hits = self.demand_hits(dim, girl["appearance"][dim])
            if hits >= 1:
                total += 0.15
            if hits >= 2:
                total += 0.10
        return min(0.75, total)

    def hire_fee(self, girl):
        raw = self.HIRE_FEE_BASE + 100 * self.demand_premium(girl)
        return int(round(raw / 25) * 25)

    # ----------------------------------------------------------- player acts

    def can_reroll_starting(self):
        """True while the player may still reroll their starting girls: night 1
        and nothing booked yet. The UI shows the Reroll buttons off this."""
        st = self.state
        return st["day"] == 1 and not st["bookings"] and len(st["staff"]) >= 1

    def reroll_starting(self, slot):
        st = self.state
        if st["day"] != 1 or st["bookings"]:
            raise ValueError("Rerolls are for the preview only - the first night has started")
        if slot not in (0, 1) or slot >= len(st["staff"]):
            raise ValueError("Bad slot")
        old = st["staff"][slot]
        st["taken_first_names"].remove(old["first"])
        st["rerolls"] += 1
        rng = random.Random("%s:reroll:%s:%s" % (st["seed"], slot, st["rerolls"]))
        st["staff"][slot] = self._gen_girl(rng)
        self.save()
        return st["staff"][slot]

    def hire(self, idx):
        st = self.state
        self._require_planning()
        if not (0 <= idx < len(st["market"])):
            raise ValueError("No such candidate")
        if len(st["staff"]) >= self.staff_cap():
            raise ValueError("House is full (%d rooms) - build another room" % self.staff_cap())
        girl = st["market"][idx]
        fee = self.hire_fee(girl)
        if st["cash"] < fee:
            raise ValueError("Can't afford the %d hiring fee" % fee)
        st["cash"] -= fee
        st["market"].pop(idx)
        girl["hired_day"] = st["day"]
        st["staff"].append(girl)
        self._event("Hired %s for $%d." % (girl["name"], fee))
        self.save()
        return fee

    def book(self, girl_first, service_id, client_id):
        st = self.state
        girl = self._find_staff(girl_first)
        svc = self.services.get(service_id)
        if svc is None:
            raise ValueError("Unknown service")
        client = next((c for c in st["clients"] if c["id"] == client_id), None)
        if client is None:
            raise ValueError("Unknown client")
        for t in svc["tags"]:
            if girl["stances"].get(t, 0) == -2:
                raise ValueError("%s REFUSES work tagged '%s' - not bookable" % (girl["first"], t))
        # A VIP group client expects a specific multi-person act. Booking her
        # with anything else is refused at the door - she wants THAT or nothing.
        if client.get("group"):
            want = {"bj2": "bj2", "mfm": "threesome_mfm", "mff": "threesome_mff"}
            if svc["id"] != want.get(client["group"]):
                raise ValueError("%s expects '%s' - nothing else will do"
                                 % (client["name"], client.get("group_label", "a group act")))
        if svc["price"] > client["budget"]:
            raise ValueError("%s won't pay %d (budget %d)" % (client["name"], svc["price"], client["budget"]))
        if any(b["girl"] == girl["first"] and b["service"] == service_id for b in st["bookings"]):
            raise ValueError("Already booked")
        # ONE CLIENT, ONE SERVICE: a client can only be served once per night
        # (a girl may still work several clients - that is her night). This
        # makes client choice a real decision instead of free double-dipping.
        if any(b["client"] == client_id for b in st["bookings"]):
            raise ValueError("%s is already taken tonight - one client, one service" % client["name"])
        st["bookings"].append({"girl": girl["first"], "service": service_id, "client": client_id})
        self.save()
        return True

    def unbook(self, idx):
        st = self.state
        if not (0 <= idx < len(st["bookings"])):
            raise ValueError("No such booking")
        st["bookings"].pop(idx)
        self.save()

    # ------------------------------------------------ word from the floor

    def pick_job_feedback(self):
        """One random booked girl speaks about tonight's assignment. The pick
        is made once per night and cached on the state, so a retry (or a
        second press of the close button) never rerolls who speaks. Pure
        flavor: the engine already decided every mechanical outcome when the
        booking was made - this only calibrates a voice to the moment."""
        st = self.state
        if not st["bookings"]:
            raise ValueError("Book some work first")
        fb = st.get("job_feedback")
        if (fb and fb.get("day") == st["day"]
                and any(b["girl"] == fb["girl"] for b in st["bookings"])):
            return fb
        rng = random.Random("%s:feedback:%d" % (st["seed"], st["day"]))
        b = rng.choice(st["bookings"])
        girl = self._find_staff(b["girl"])
        svc = self.services.get(b["service"])
        if svc is None:
            raise ValueError("Unknown service")
        client = next((c for c in st["clients"] if c["id"] == b["client"]), None)
        if client is None:
            raise ValueError("Unknown client")
        likes = sum(1 for t in svc["tags"] if girl["stances"].get(t, 0) == 2)
        dislikes = sum(1 for t in svc["tags"] if girl["stances"].get(t, 0) == -1)
        verdict = "loved" if likes else ("grudging" if dislikes else "fine")
        fb = {"day": st["day"], "girl": girl["first"], "service": svc["name"],
              "service_tags": list(svc["tags"]), "client": client["name"],
              "client_tags": list(client.get("tags") or []),
              "regular": bool(client.get("regular")), "verdict": verdict,
              "spirit": girl["spirit"]}
        st["job_feedback"] = fb
        self.save()
        return fb

    def job_feedback_line(self, fb):
        """The house-written fallback line: her stance on the booking, with an
        optional aside from her Spirit band. Deterministic per night, so the
        line survives a refresh the same way the LLM line does."""
        rng = random.Random("%s:line:%s:%d" % (self.state["seed"],
                                               fb["girl"], fb["day"]))
        pool = (FEEDBACK_LOVED if fb["verdict"] == "loved"
                else FEEDBACK_GRUDGING if fb["verdict"] == "grudging"
                else FEEDBACK_FINE)
        line = rng.choice(pool)
        if fb["spirit"] < 30:
            line += " " + rng.choice(FEEDBACK_TIRED)
        elif fb["spirit"] >= 80:
            line += " " + rng.choice(FEEDBACK_BRIGHT)
        return line

    def _advance_stage(self, girl):
        stage = "stranger"
        for name, need in zip(self.STAGES, self.STAGE_AT):
            if girl["rapport"] >= need:
                stage = name
        if stage != girl["stage"]:
            order = self.STAGES.index(stage) - self.STAGES.index(girl["stage"])
            girl["stage"] = stage
            if order > 0:
                # the nightly digest reports advances so the front end can
                # play the stage chime (one list, popped each dawn)
                self.state.setdefault("stage_advances_tonight", []).append(
                    girl["first"])
                self._event("%s and you are now %s." % (girl["first"], stage))

    def talk(self, girl_first, option="small_talk"):
        st = self.state
        self._require_planning()
        if option not in TALK_OPTIONS:
            raise ValueError("Unknown conversation")
        if st["talks_used"] >= self.TALKS_PER_EVENING:
            raise ValueError("No talks left tonight")
        if girl_first.lower() in [t.lower() for t in st["talked_today"]]:
            raise ValueError("Already spoke with %s tonight" % girl_first)
        girl = self._find_staff(girl_first)
        delta = self._apply_talk(girl, option)
        st["talks_used"] += 1
        st["talked_today"].append(girl["first"])
        self.save()
        return {"delta": delta, "spirit": girl["spirit"], "rapport": girl["rapport"],
                "stage": girl["stage"]}

    def _apply_talk(self, girl, option):
        """The talk math, shared by the CLI talk and the conversation close."""
        delta = TALK_OPTIONS[option]["base"] if "base" in TALK_OPTIONS[option] else 0
        mods = TALK_MODS.get(option, {})
        delta += sum(mods.get(t, 0) for t in girl["traits"])
        if option == "listen" and girl["spirit"] < 40:
            delta += 2
        if option == "deep_talk":
            delta = 6 if self.STAGES.index(girl["stage"]) >= self.STAGES.index("friend") else -2
        girl["spirit"] = max(0, min(100, girl["spirit"] + delta))
        girl["rapport"] += 1 + (1 if option == "deep_talk" else 0)
        self._advance_stage(girl)
        return delta

    # ---------------------------------------------------- conversations (VN)

    def draw_topics(self, girl):
        """Three topic cards drawn from HER data - wish, tastes, traits, stage,
        Spirit band. Each card frames one of the talk options; the engine owns
        the math, the LLM only voices the scene."""
        st = self.state
        rng = random.Random("%s:topics:%s:%d" % (st["seed"], girl["first"], st["day"]))
        pool = []

        def add(prio, option, label, desc):
            pool.append((prio, option, label, desc))

        if girl["spirit"] < 40:
            add(5, "listen", "How SHE is doing", "She has been carrying a lot lately. Let her set the pace.")
        elif girl["spirit"] >= 80:
            add(4, "small_talk", "Ride the good mood", "She is glowing tonight. Keep it light and let her laugh.")
        if girl.get("wish"):
            # The wish is a CONVERSATIONAL CUE - the player gets a nudge
            # that she wants a change, but not WHAT. The LLM conversation
            # (if enabled) can elaborate. The salon reward is the payoff
            # for paying attention.
            if girl["wish"]["kind"] == "hair_style":
                hint = ("She keeps touching her hair, imagining something "
                        "different. A new cut or style might make her day.")
                wish_label = "Her hair"
            elif girl["wish"]["kind"] == "makeup":
                hint = ("She keeps catching her own reflection, pressing her "
                        "lips together. Something for her face might make her "
                        "whole week.")
                wish_label = "Her look"
            else:
                hint = ("She keeps glancing at the mirror, thinking about "
                        "a change. Maybe a new color would suit her.")
                wish_label = "Her hair"
            add(4, "compliment", wish_label,
                hint + " (Listen closely - she may tell you what she wants.)")
        add(3, "compliment", "Her taste",
            "She admires %s. Talk about it like you mean it." % girl["gift_taste"])
        traits = girl["traits"]
        if any(t in ("flirtatious", "vivacious", "romantic") for t in traits):
            add(3, "flirt", "A little danger",
                "There is a spark in her tonight. See where it goes.")
        if any(t in ("icy", "stern", "guarded") for t in traits):
            add(3, "listen", "Behind the wall",
                "She keeps everyone at arm\'s length. Give her a reason not to.")
        if self.STAGES.index(girl["stage"]) >= self.STAGES.index("friend"):
            add(4, "deep_talk", "The real things",
                "You are past small talk. Ask her the question you keep swallowing.")
        elif self.STAGES.index(girl["stage"]) >= self.STAGES.index("acquaintance"):
            add(2, "house_talk", "The House",
                "Her read on how the House is running. She notices things.")
        add(3, "goof", "Would you rather...",
            "Ridiculous questions, zero stakes. See where her mind goes.")
        add(3, "gossip", "Street gossip",
            "Who's new, who's feuding, what the street is saying. Light drama only.")
        add(1, "small_talk", "Nothing in particular",
            "Easy conversation. Sometimes that is the point.")
        add(1, "flirt", "Flirt",
            "Risky - depends entirely on the woman.")
        add(1, "deep_talk", "Deep talk",
            "A real conversation. Awkward until trust is real.")
        seen, cards = set(), []
        rng.shuffle(pool)
        for prio, option, label, desc in sorted(pool, key=lambda c: -c[0]):
            if option in seen:
                continue
            seen.add(option)
            cards.append({"option": option, "label": label, "desc": desc})
            if len(cards) == 3:
                break
        return cards

    def open_conversation(self, girl_first):
        st = self.state
        if st["talks_used"] >= self.TALKS_PER_EVENING:
            raise ValueError("No talks left tonight")
        if st.get("conversation"):
            raise ValueError("You are already with someone")
        if girl_first.lower() in [t.lower() for t in st["talked_today"]]:
            raise ValueError("Already spoke with %s tonight" % girl_first)
        girl = self._find_staff(girl_first)
        st["conversation"] = {"girl": girl["first"], "kind": "talk",
                              "topics": self.draw_topics(girl),
                              "option": None, "moves_left": 0}
        self.save()
        return dict(st["conversation"], turns=self.TALK_TURNS)

    def choose_topic(self, girl_first, option):
        st = self.state
        conv = st.get("conversation")
        if not conv or conv["girl"].lower() != girl_first.lower():
            raise ValueError("No conversation open with %s" % girl_first)
        if conv["option"]:
            raise ValueError("The conversation is already underway")
        if option not in TALK_OPTIONS:
            raise ValueError("Unknown topic")
        conv["option"] = option
        conv["moves_left"] = self.TALK_TURNS
        self.save()
        return {"moves_left": conv["moves_left"], "option": option}

    def conversation_turn(self, girl_first):
        """Spend one move (called after a successful LLM reply)."""
        st = self.state
        conv = st.get("conversation")
        if not conv or conv["girl"].lower() != girl_first.lower():
            raise ValueError("No conversation open with %s" % girl_first)
        if conv["moves_left"] <= 0:
            raise ValueError("The night has ended")
        conv["moves_left"] -= 1
        self.save()
        return conv["moves_left"]

    def room_bonuses(self, girl):
        """Extra moves for a room night, each with a legible reason."""
        st = self.state
        bonuses = []
        if girl["spirit"] >= 85:
            bonuses.append({"label": "she is radiant", "n": 2})
        if "vip_floor" in st.get("improvements", []):
            bonuses.append({"label": "the VIP floor", "n": 2})
        if girl["stage"] == "devoted":
            bonuses.append({"label": "devoted to you", "n": 2})
        if girl["first"] in st.get("loved_gift_tonight", []):
            bonuses.append({"label": "something she loves, tonight", "n": 1})
        return bonuses

    def open_room(self, girl_first):
        st = self.state
        if st.get("conversation"):
            raise ValueError("You are already with someone")
        girl = self._find_staff(girl_first)
        why = self.session_ready(girl)
        if why:
            raise ValueError(why)
        bonuses = self.room_bonuses(girl)
        bonus = min(self.ROOM_BONUS_CAP, sum(b["n"] for b in bonuses))
        st["conversation"] = {"girl": girl["first"], "kind": "room", "topics": [],
                              "option": None, "moves_left": self.ROOM_MOVES + bonus,
                              "bonuses": bonuses}
        self.save()
        return dict(st["conversation"], base=self.ROOM_MOVES, bonus=bonus)

    def close_conversation(self, girl_first, completed=False):
        """Seal the night\'s conversation: apply the talk math, mark it used."""
        st = self.state
        conv = st.get("conversation")
        if not conv or conv["girl"].lower() != girl_first.lower():
            raise ValueError("No conversation open with %s" % girl_first)
        girl = self._find_staff(conv["girl"])
        kind = conv.get("kind", "talk")
        if kind == "talk" and not conv.get("option"):
            raise ValueError("No topic was chosen")
        st["conversation"] = None
        if kind == "date":
            # Dates resolve through the moment system (v0.7.47): the evening
            # pays - or costs - inside date_choose, never here. An early
            # goodbye, walking out before the third moment, pays nothing and
            # buys nothing, cooldown included.
            venue = next((v for v in self.data["venues"]["venues"]
                          if v["id"] == conv.get("venue")), None)
            result = {"delta": 0, "kind": "date",
                      "venue": (venue or {}).get("name", ""),
                      "keepsake": None, "spirit": girl["spirit"],
                      "rapport": girl["rapport"], "stage": girl["stage"]}
        elif kind == "room":
            # A room pays only when the night ran to its close. An early
            # goodbye costs nothing and buys nothing - the Spirit economy is
            # the cooldown, and she has to want to still be standing at dawn.
            if completed:
                girl["spirit"] = max(0, girl["spirit"] - self.ROOM_SPIRIT_COST)
                girl["rapport"] += self.ROOM_RAPPORT_GAIN
                self._advance_stage(girl)
                result = {"delta": -self.ROOM_SPIRIT_COST, "kind": "room",
                          "rapport_gain": self.ROOM_RAPPORT_GAIN,
                          "spirit": girl["spirit"], "rapport": girl["rapport"],
                          "stage": girl["stage"]}
            else:
                result = {"delta": 0, "kind": "room", "rapport_gain": 0,
                          "spirit": girl["spirit"], "rapport": girl["rapport"],
                          "stage": girl["stage"]}
        else:
            delta = self._apply_talk(girl, conv["option"])
            st["talks_used"] += 1
            st["talked_today"].append(girl["first"])
            result = {"delta": delta, "kind": "talk",
                      "spirit": girl["spirit"], "rapport": girl["rapport"],
                      "stage": girl["stage"], "option": conv["option"]}
        self.save()
        return result

    # -------------------------------------------------------------- store

    def _require_planning(self):
        """Prep actions (shopping, hiring, salon, gifts, dates, talks) are
        only allowed while the night is still being planned. Once the night
        has begun, the player commits to the bookings they have."""
        if self.state.get("night_open"):
            raise ValueError("The night has begun - no more prep until morning")

    def buy_item(self, idx):
        st = self.state
        self._require_planning()
        if not (0 <= idx < len(st["store"])):
            raise ValueError("No such item")
        if len(st["inventory"]) >= self.MAX_INVENTORY:
            raise ValueError("Your hands are full (%d) - give something away" % self.MAX_INVENTORY)
        item = st["store"][idx]
        if st["cash"] < item["price"]:
            raise ValueError("Can't afford it")
        st["cash"] -= item["price"]
        st["inventory"].append(st["store"].pop(idx))
        self.save()
        return True

    def give_gift(self, girl_first, inv_idx):
        st = self.state
        self._require_planning()
        if not (0 <= inv_idx < len(st["inventory"])):
            raise ValueError("You don't have that")
        girl = self._find_staff(girl_first)
        item = st["inventory"].pop(inv_idx)
        # A makeup wish is fulfilled by ANY item of the wished category -
        # and it overrides the tolerance math: she ASKED for this.
        wish = girl.get("wish")
        if (wish and wish.get("kind") == "makeup"
                and item.get("category") == wish.get("value")):
            girl["spirit"] = min(100, girl["spirit"] + 15)
            girl["wish"] = None
            item["reaction"] = "loved"
            girl["gifted"].append(item)
            girl["rapport"] += 1
            st.setdefault("loved_gift_tonight", []).append(girl["first"])
            self._advance_stage(girl)
            self._check_sets(girl)
            self._event("%s's eyes go wide - it is exactly the %s she asked "
                        "for." % (girl["first"], item["name"]))
            self.save()
            return {"delta": 15, "note": "loves it"}
        rev, tol = item["revealing"], girl["tolerance"]
        # EVERY piece that reaches her hands joins the wardrobe - the reaction
        # only sets how OFTEN she reaches for it (see outfit_weight). The old
        # rule dropped accepted and disliked gifts on the floor, which made
        # the negative-spirit gifts pointless: you could not gift a piece you
        # could never see her wear.
        if rev <= tol:
            delta = item["favor"]
            note = "loves it"
            item["reaction"] = "loved"
            girl["gifted"].append(item)
            st.setdefault("loved_gift_tonight", []).append(girl["first"])
            girl["rapport"] += 1
            self._advance_stage(girl)
        elif rev <= tol + 2:
            delta = max(1, item["favor"] // 2)
            note = "accepts it, though"
            item["reaction"] = "accepted"
            girl["gifted"].append(item)
        else:
            delta = -(3 + (rev - tol))
            note = "takes it politely and says nothing more"
            item["reaction"] = "disliked"
            girl["gifted"].append(item)
        girl["spirit"] = max(0, min(100, girl["spirit"] + delta))
        self._check_sets(girl)
        if item["reaction"] == "loved":
            self._event("%s loved the %s." % (girl["first"], item["name"]))
        elif item["reaction"] == "accepted":
            self._event("%s accepted the %s." % (girl["first"], item["name"]))
        else:
            self._event("%s took the %s politely and said nothing more."
                        % (girl["first"], item["name"]))
        self.save()
        return {"delta": delta, "note": note}

    def salon(self, girl_first, new_hair=None, new_style=None):
        """Salon appointment: change hair color and/or style. Same penalty
        rules apply: if it matches her wish (+15 Spirit, wish cleared),
        otherwise unasked change costs -8 Spirit."""
        st = self.state
        self._require_planning()
        girl = self._find_staff(girl_first)
        if new_hair is not None and new_hair not in self.data["appearance"]["hair"]:
            raise ValueError("The salon doesn't offer that color")
        if new_style is not None and new_style not in self.data["appearance"].get("hair_style", []):
            raise ValueError("The salon doesn't offer that style")
        if new_hair is None and new_style is None:
            raise ValueError("Nothing to change")
        if st["cash"] < self.SALON_COST:
            raise ValueError("Can't afford the salon")
        st["cash"] -= self.SALON_COST
        wish = girl.get("wish")
        wish_hit = False
        if wish and new_hair is not None and wish["kind"] == "hair" and wish["value"] == new_hair:
            wish_hit = True
        elif wish and new_style is not None and wish["kind"] == "hair_style" and wish["value"] == new_style:
            wish_hit = True
        if wish_hit:
            girl["spirit"] = min(100, girl["spirit"] + 15)
            girl["wish"] = None
            what = "color" if wish["kind"] == "hair" else "style"
            self._event("%s's eyes go wide - it is exactly the %s she asked for." % (girl["first"], what))
        else:
            girl["spirit"] = max(0, girl["spirit"] - 8)
            self._event("You changed %s's hair without asking." % girl["first"])
        if new_hair is not None:
            girl["appearance"]["hair"] = new_hair
        if new_style is not None:
            girl["appearance"]["hair_style"] = new_style
        self.save()
        return {"wish_hit": wish_hit}

    def dismiss(self, girl_first):
        """The player lets a girl go. Unlike quitting (her choice, born of
        mistreatment - her name stays reserved forever), dismissal is a
        house decision: her first name goes back into the pool, so an
        imported woman whose card lives in the library can cross the
        threshold again in a later market week. Her gifts and her wage
        debt leave with her. The girls who stay hear about it.
        """
        st = self.state
        self._require_planning()
        girl = self._find_staff(girl_first)
        st["staff"].remove(girl)
        if girl["first"] in st["taken_first_names"]:
            st["taken_first_names"].remove(girl["first"])
        hit = self.DISMISS_SPIRIT_HIT
        for other in st["staff"]:
            other["spirit"] = max(0, other["spirit"] - hit)
        self._event("You dismissed %s. The other girls heard about it."
                    % girl["name"])
        self.save()
        return {"dismissed": girl["name"], "hit": hit}

    # ---------------------------------------------------------- resolution

    def _resolve_booking(self, b):
        st = self.state
        girl = self._find_staff(b["girl"])
        svc = self.services[b["service"]]
        client = next(c for c in st["clients"] if c["id"] == b["client"])
        rng = random.Random("%s:%s:%s:%s:%s" % (st["seed"], st["day"], girl["first"], svc["id"], client["id"]))
        tag_vals = [girl["stances"].get(t, 0) for t in svc["tags"]]
        avg = sum(tag_vals) / len(tag_vals)
        overlap = sum(1 for t in svc["tags"] if t in client["tags"])
        score = avg + (girl["skill"] - 6) * 0.1 + overlap * 0.15 + rng.uniform(-0.5, 0.5)
        if score >= 1.0:
            outcome = "MATCH"
        elif score >= 0.2:
            outcome = "WORKABLE"
        else:
            outcome = "MISS"
        mult = {"MATCH": 1.25, "WORKABLE": 1.0, "MISS": 0.7}[outcome]
        gross = svc["price"] * mult * (1 + self.demand_premium(girl)) * self.profit_multiplier()
        # what she wears tonight adds a small bonus (capped at 5%)
        gross *= (1 + self.wardrobe_bonus(girl))
        gross = int(gross)
        # NO double-dip: the house collects the FULL gross as it is made, and
        # the girl's cut (GIRL_CUT) is withheld from her wages at payday -
        # subtracting it from the house's take AND charging it again in the
        # weekly wages taxed the player twice for the same money.
        house = gross
        owed = int(gross * self.GIRL_CUT)
        girl["wages_owed"] += owed
        is_group = bool(client.get("group"))
        if outcome == "MATCH":
            # a spectacular night (client taste fully met) is talked about
            st["rep"] = min(100, st["rep"] + (3 if score >= 0.8 else 2))
            girl["rapport"] += 1  # good work together is time together
            self._advance_stage(girl)
        elif outcome == "WORKABLE":
            # decent work still builds the word on the street
            st["rep"] = min(100, st["rep"] + 1)
        elif client.get("regular"):
            # A REGULAR who leaves unsatisfied is a different animal: he was
            # a face the town knew, and he talks. The rep hit is big.
            st["rep"] = max(0, st["rep"] - self.REGULAR_MISS_REP_PENALTY)
        else:
            # a group client who leaves unsatisfied takes TWO people's word
            # with them - the rep hit is double
            st["rep"] = max(0, st["rep"] - (self.VIP_GROUP_REP_PENALTY if is_group else 2))
        # Spirit: the toll is the act's weight; only genuinely-loved work
        # turns it into the small bonus. avg is the mean stance over the
        # service's tags - the same number the UI badge reads.
        loved = avg >= 1.5
        toll = self.SPIRIT_LIGHT_TOLL if svc["intensity"] == "light" else self.SPIRIT_INTENSE_TOLL
        if loved:
            # a bold girl still caps at the usual bonus - no group multiplier
            delta = self.SPIRIT_WORK_BONUS
        else:
            delta = -toll
            if outcome == "MISS":
                delta -= self.SPIRIT_MISS_PENALTY
            # two people depending on her weighs double on a girl who is not
            # already loving the work
            if is_group:
                delta *= self.VIP_GROUP_SPIRIT_MULT
        girl["spirit"] = max(0, min(100, girl["spirit"] + delta))
        # the regular's bar moves with the night he had (None for strangers)
        # KEEPING HIM HAPPY PAYS: a good night with a regular is a tip jar on
        # top of the booking and word the House gets for free - the payoff
        # side of the satisfaction bar. The loss side (MISS -5 rep, -25 sat)
        # lands above; this is the reason to care about the bar at all.
        if client.get("regular") and outcome in self.REGULAR_GOOD_REP:
            rep_gain = self.REGULAR_GOOD_REP[outcome]
            st["rep"] = min(100, st["rep"] + rep_gain)
            bonus = min(self.REGULAR_BONUS_CAP,
                        int(gross * self.REGULAR_GOOD_CASH[outcome]))
            if bonus:
                # the tip rides on top: the house collects it whole and her
                # cut of it joins her wages, exactly like the base gross
                gross += bonus
                house = gross
                girl["wages_owed"] += int(bonus * self.GIRL_CUT)
            self._event("%s leaves %s - the town hears about it (Rep +%d%s)." % (
                client["name"],
                "glowing" if outcome == "MATCH" else "pleased",
                rep_gain, ", +$%d tip" % bonus if bonus else ""))
        # a REQUEST MET pays on top: he asked for a look, she brought it,
        # and he says so with cash. The bonus rides like a tip - house takes
        # it whole, her cut joins her wages
        req = client.get("request")
        request_met = bool(req and self.request_satisfied(girl, req))
        if request_met:
            bonus = min(REQUEST_BONUS_CAP,
                        int(gross * REQUEST_BONUS_PCT))
            if bonus:
                gross += bonus
                house = gross
                girl["wages_owed"] += int(bonus * self.GIRL_CUT)
                self._event("%s got exactly the look he asked for and pays "
                            "for it well (+$%d)." % (client["name"], bonus))
        self._regular_serve(client, outcome, girl)
        client["_served"] = True
        return {"girl": girl["name"], "service": svc["name"], "client": client["name"],
                "outcome": outcome, "gross": gross, "house": house, "owed": owed,
                "spirit_delta": delta, "avg": round(avg, 2), "score": round(score, 2),
                "intensity": svc["intensity"], "group": client.get("group"),
                "request_met": request_met}

    def advance_evening(self):
        st = self.state
        worked_bookings = list(st["bookings"])  # who worked a client last night
        results = [self._resolve_booking(b) for b in st["bookings"]]
        for r in results:
            st["cash"] += r["house"]
            st["history"].append({"day": st["day"], **r})
        served = {b["client"] for b in st["bookings"]}
        unserved_count = sum(1 for c in st["clients"] if c["id"] not in served)
        st["bookings"] = []
        # regulars: cool the unserved bars, then wipe the served marks before
        # tomorrow's list is built (the marks live on the client entries)
        self._regular_night_end()
        for c in st["clients"]:
            c.pop("_served", None)
        st["night_open"] = False  # the evening is over; planning re-opens
        if unserved_count:
            st["rep"] = max(0, st["rep"] - unserved_count)
        st["talks_used"] = 0
        st["talked_today"] = []
        st["conversation"] = None  # an unfinished conversation dies with the night
        st["job_feedback"] = None  # so does tonight's word from the floor
        st["loved_gift_tonight"] = []
        st["day"] += 1
        bonus = sum(self.improvement_defs.get(i, {}).get("spirit_bonus", 0)
                    for i in st["improvements"])
        # Recovery: a girl who was NOT assigned to any client last night gets
        # the night off to rest - +RECOVERY_GAIN Spirit, but only up to
        # RECOVERY_CAP (50). Rest rebuilds a worn-down girl; it never turns a
        # content woman into a raving one, so the ceiling keeps it a rescue
        # mechanic rather than a free spirit farm.
        worked = {b["girl"] for b in worked_bookings}
        quitters = []
        for g in list(st["staff"]):
            # Spirit as the night ENDED - the warning/quit checks read this, so
            # a girl the player let slide still raises her hand even if recovery
            # then lifts her. Recovery is a rescue, not an eraser of the signal.
            spirit_eod = g["spirit"]
            # Recovery rescues a struggling girl - but a girl at or below the
            # QUIT line has already made up her mind; a night off cannot undo
            # a decision to leave, or the whole Spirit pressure would mean
            # nothing. Only girls still in the game (> SPIRIT_QUIT) rest.
            if (g["first"] not in worked and spirit_eod > self.SPIRIT_QUIT
                    and spirit_eod < self.RECOVERY_CAP):
                g["spirit"] = min(self.RECOVERY_CAP,
                                  spirit_eod + self.RECOVERY_GAIN)
            if bonus:
                g["spirit"] = min(100, g["spirit"] + bonus)
            if spirit_eod <= self.SPIRIT_QUIT:
                quitters.append(g)
            elif spirit_eod <= self.SPIRIT_WARN:
                self._event("%s's Spirit is dangerously low." % g["first"])
        # Quitters leave for good; their first names stay reserved so they never
        # reappear via reroll. Gifted outfits leave with them (they go with the girl).
        for g in quitters:
            st["staff"].remove(g)
            self._event("%s quit the House and took her gifts with her." % g["name"])
        billed_now = False
        prestige_before = st["prestige"]
        if st["day"] % 7 == 1 and st["day"] > 1:
            billed_now = True
            self._weekly()
        self._gen_store()
        self._new_clients()
        self.pick_outfits()
        prestige_dropped = st["prestige"] < prestige_before
        st["last_digest"] = self.evening_digest(results, quitters, billed_now,
                                                unserved_count, prestige_dropped)
        # the ledger is folded into the digest, then cleared for the new night
        st["last_digest"]["ledger"] = [e["text"] for e in st.get("night_ledger", [])
                                        if e.get("day") == st["day"] - 1]
        st["night_ledger"] = []
        # sounds the front end plays over the digest: a chime per night a girl
        # stepped up a stage, and the door chime when a new regular arrives
        st["last_digest"]["stage_advances"] = st.pop("stage_advances_tonight", [])
        st["last_digest"]["new_regular"] = st.pop("new_regular", False)
        self.save()
        return results

    DIGEST_LINES = {
        "MATCH": ["%s was in her element - %s left %s thoroughly delighted.",
                  "%s read %s perfectly - %s went exactly right.",
                  "Everything landed: %s, %s, and %s all at once."],
        "WORKABLE": ["%s gave %s a decent evening with %s - fine work, fine pay.",
                     "%s saw %s through %s. Serviceable, if not sparkling.",
                     "A steady night: %s, %s, and honest %s."],
        "MISS": ["%s and %s were oil and water; %s fell flat.",
                 "It never caught fire - %s and %s, %s, and nothing clicked.",
                 "%s tried; %s tried; but %s never found its mark."],
    }

    # how the gift reaction weights the nightly draw: loved pieces lead the
    # closet, accepted pieces come out less often, disliked pieces are the
    # far-back-of-the-closet piece - rare, but they DO come out. Legacy saves
    # (items gifted before reactions existed) were loved-only by definition.
    WEAR_REACTION_W = {"loved": 1.0, "accepted": 0.35, "disliked": 0.08}

    def outfit_weight(self, girl, item, worn_yesterday):
        """How likely she is to wear this piece tonight. The reaction she had
        to the gift is the biggest factor; revealing pieces are worn rarely
        unless her temperament runs bold (high tolerance); a piece worn
        yesterday sits in the back of the closet."""
        w = 1.0 + 0.15 * (girl.get("tolerance", 4) - 4) - 0.08 * item["revealing"]
        w *= self.WEAR_REACTION_W.get(item.get("reaction", "loved"), 1.0)
        if worn_yesterday is not None and worn_yesterday.get("id") == item.get("id"):
            w *= 0.5
        return max(0.02, w)

    # accessories never compete in the outfit draw - see worn_outfit_names

    ACCESSORY_CATEGORIES = ("jewelry", "hair_accessory", "choker",
                           "bracelet", "opera_gloves")
    # Makeup is ALWAYS worn once gifted - it is not part of the outfit draw,
    # it is part of her. At most one item per category appears in prompts:
    # if she owns several lipsticks, the most recently gifted is worn (the
    # gifted list is append-order, so the LAST match wins).
    MAKEUP_CATEGORIES = ("lipstick", "blush", "eyeshadow")

    def worn_makeup(self, girl):
        """Makeup items she is wearing tonight, one per category (most recent
        gift wins). Returns item dicts - the caller decides how to phrase
        them (prompts say 'her face finished with ...')."""
        out = {}
        for it in girl.get("gifted", []):
            if it.get("category") in self.MAKEUP_CATEGORIES:
                out[it["category"]] = it  # later gifts overwrite earlier ones
        return [out[c] for c in self.MAKEUP_CATEGORIES if c in out]

    # Keepsakes and pictorials frame her close - across a table, in a mirror.
    # Footwear is omitted from scene prompts so the generator never zooms out
    # to render feet (Apollo: shoes pull the framing wide and cost quality).
    FOOTWEAR_CATEGORIES = ("heels", "boots")

    def worn_keepsake(self, girl):
        """(outfit_names, makeup_names) for keepsake/scene prompts: tonight's
        outfit plus the accessories that ride along (worn_outfit_names) and
        the worn makeup (worn_makeup), with FOOTWEAR filtered out. If the
        outfit draw landed on footwear - she can draw heels, they are not an
        accessory category - or she owns nothing wearable, she is described
        in the house default (the attractive blouse and attractive slacks)
        so she is never framed unclothed."""
        foot = {it.get("name") for it in girl.get("gifted", [])
                if it.get("category") in self.FOOTWEAR_CATEGORIES}
        names = [n for n in self.worn_outfit_names(girl) if n not in foot]
        if not names:
            # defensive: worn_outfit_names now guarantees a full pair, but
            # a footwear-only filtering edge must still land on clothes
            names = [self.FALLBACK_TOP["name"], self.FALLBACK_BOTTOM["name"]]
        makeup = [it["name"] for it in self.worn_makeup(girl)]
        return names, makeup

    # Room-night composer (v0.7.40): the wardrobe checkboxes are driven by
    # tonight's worn pieces, each tagged with the KIND the player may take
    # off - outfit, accessory, hosiery, footwear. The server is the source
    # of truth for what kind a worn name is; the client only renders boxes.
    def worn_pieces(self, girl):
        gifted = girl.get("gifted", [])
        by_name = {it.get("name"): it for it in gifted}
        out = []
        for name in self.worn_outfit_names(girl):
            cat = (by_name.get(name) or {}).get("category")
            if cat in self.ACCESSORY_CATEGORIES:
                kind = "accessory"
            elif cat in self.HOSIERY_CATEGORIES:
                kind = "hosiery"
            elif cat in self.FOOTWEAR_CATEGORIES:
                kind = "footwear"
            else:
                kind = "outfit"  # real garments AND the bland fallbacks
            out.append({"name": name, "category": cat or "", "kind": kind})
        return out

    # what may ride along with a nude body (Apollo: nude + accessories is
    # the point of the reverse check - jewelry and hosiery survive)
    ROOM_KEEP_ACCESSORY_KINDS = ("accessory", "hosiery")

    def room_keep_for(self, girl, keep, nude):
        """Filter the player's checked pieces for the prompt: when nude, only
        accessories and hosiery survive. Names come back in worn order,
        unknown names dropped - the client's checkbox list is a wish, the
        worn list is the truth."""
        order = [p["name"] for p in self.worn_pieces(girl)]
        kinds = {p["name"]: p["kind"] for p in self.worn_pieces(girl)}
        wanted = {str(k) for k in (keep or [])}
        if nude:
            wanted = {n for n in wanted
                      if kinds.get(n) in self.ROOM_KEEP_ACCESSORY_KINDS}
        return [n for n in order if n in wanted]

    def bank_room_image(self, girl_first, file, direction=None, nude=False):
        """Keep one shot from a room night in her gallery. The room_log lives
        on the woman herself, setdefault-migrated like keepsakes - it travels
        with her through foreclosure."""
        girl = self._find_staff(girl_first)
        if not file or ".." in file or "/" in file or "\\" in file:
            raise ValueError("Nothing to keep")
        girl.setdefault("room_log", []).append({
            "day": self.state["day"], "file": file,
            "direction": (direction or "")[:200], "nude": bool(nude)})
        self.save()
        return girl["room_log"][-1]

    # Tops and bottoms are worn as PAIRS: a gifted silk_blouse without a
    # matching trousers/pencil_skirt (and vice versa) never makes it into an
    # image prompt - a topless or bottomless girl in the picture was the bug.
    # Less visual variety until the player gifts both halves is the point.
    # Categories that are complete outfits on their own (dresses, sets,
    # bodysuits, robes) are unaffected.
    TOP_CATEGORIES = ("silk_blouse", "sweater", "tube_top", "corset")
    BOTTOM_CATEGORIES = ("trousers", "pencil_skirt", "mini_skirt",
                            "hot_pants")
    # Hosiery rides with what SHOWS LEGS: skirts, shorts, or lingerie -
    # never with trousers, dresses, blouses or robes (the image model reads
    # hosiery through those badly, and stockings under slacks make no sense).
    # Visibility reads tonight's OUTFIT, not the closet: owning lingerie is
    # not enough if she is wearing slacks tonight. No fallback garment here -
    # hosiery is an accent, not a coverage requirement, so unpaired hosiery
    # is simply left out of the picture.
    LINGERIE_CATEGORIES = ("lingerie_set", "bra_panty", "bodysuit", "teddy", "bikini")
    HOSIERY_CATEGORIES = ("stockings", "garter")
    # what tonight's outfit must include for hosiery to be visible
    LEGS_VISIBLE_CATEGORIES = ("pencil_skirt", "mini_skirt", "hot_pants")         + LINGERIE_CATEGORIES
    def _check_sets(self, girl):
        """Set bonuses: complete looks fire ONCE per woman. Owning every part
        of a set (any reaction counts - the closet is the closet) unlocks the
        look: Spirit, a step of rapport, and the event. Lives on the woman,
        so it travels with her through foreclosure like the rest of her."""
        # category -> piece (last one wins; the reaction of any piece
        # counts, the closet is the closet - v0.7.48 keeps that, but the
        # TIER of the pieces now sweetens the completion)
        owned = {it.get("category"): it for it in girl.get("gifted", [])}
        done = girl.setdefault("sets_complete", [])
        for s in self.data["sets"]["sets"]:
            if s["id"] in done:
                continue
            if all(p in owned for p in s["parts"]):
                done.append(s["id"])
                # v0.7.48: the luxury incentive. One luxury-tier piece in the
                # look pays +2 Spirit; an all-luxury look pays +4. Old saves
                # carry no tier field and simply miss the bonus.
                tiers = [owned[p].get("tier") for p in s["parts"]]
                bonus = 4 if all(t == 2 for t in tiers) else (
                    2 if any(t == 2 for t in tiers) else 0)
                girl["spirit"] = min(100, girl["spirit"] + s["spirit"] + bonus)
                girl["rapport"] += 1
                self._advance_stage(girl)
                self._event("%s has the %s look together now - it is "
                            "unmistakably her. (Spirit +%d%s)" % (
                                girl["first"], s["name"], s["spirit"] + bonus,
                                ", the luxury treatment" if bonus == 4 else (
                                    ", a luxury piece anchors it" if bonus else "")))

    # what may NEVER win the outfit draw: accessories ride along, makeup is
    # worn automatically (worn_makeup), perfume cannot be prompted, and
    # hosiery is an accent that rides with lingerie - letting any of them win
    # put "wearing expensive perfume" in front of an image generator
    OUTFIT_EXCLUDED = frozenset(ACCESSORY_CATEGORIES + MAKEUP_CATEGORIES
                                + HOSIERY_CATEGORIES + ("perfume",))
    # When a girl owns a top with no bottom (or vice versa), she still gets
    # dressed - in a plain, color-coordinated fallback garment so the picture
    # is never half-naked. Bland on purpose: the real gift is the point.
    FALLBACK_TOP = {"name": "an attractive blouse",
                    "category": "silk_blouse", "revealing": 1, "favor": 0}
    FALLBACK_BOTTOM = {"name": "attractive slacks",
                       "category": "trousers", "revealing": 0, "favor": 0}
    # Wardrobe bonus: what she wears tonight adds a small earnings bonus,
    # scaled by how revealing the worn pieces are. Capped at WARDROBE_BONUS_MAX
    # total so it stays a slight nudge, never an economy.
    WARDROBE_BONUS_PER_POINT = 0.005   # 0.5% per revealing point worn
    WARDROBE_BONUS_MAX = 0.05          # hard ceiling: 5%

    def worn_extras(self, girl):
        """Accessories and hosiery worn tonight - SLOTS, not the whole
        closet (Apollo: a girl does not wear four necklaces at once).

        - one item per accessory category (jewelry, hair_accessory, choker,
          bracelet, opera_gloves): the most recently gifted wins, the same
          convention as makeup;
        - hosiery takes ONE shared slot: stockings and garter belts compete,
          most recently gifted wins - one pair of legs, one pair of
          stockings;
        - hosiery is only worn when tonight's outfit SHOWS LEGS: a skirt,
          shorts, or lingerie. Owning a lingerie piece is not enough - if
          she is wearing slacks tonight, the stockings stay in the drawer.
        """
        gifted = girl.get("gifted", [])
        # one per category: later gifts overwrite earlier ones
        acc = {}
        for it in gifted:
            if it.get("category") in self.ACCESSORY_CATEGORIES:
                acc[it["category"]] = it
        hose = None
        for it in gifted:
            if it.get("category") in self.HOSIERY_CATEGORIES:
                hose = it  # one shared slot: the last one gifted wins
        # does tonight's outfit show legs?
        legs = False
        ot = girl.get("outfit_today")
        if ot is not None and ot < len(gifted):
            if gifted[ot].get("category") in self.LEGS_VISIBLE_CATEGORIES:
                legs = True
        out = [acc[c] for c in self.ACCESSORY_CATEGORIES if c in acc]
        if hose is not None and legs:
            out.append(hose)
        return out

    def worn_outfit_names(self, girl):
        """What she is wearing tonight for image prompts: her chosen outfit
        (if any) PLUS any jewelry / hair accessories she owns. Accessories
        ride along with the outfit - they are not the outfit selection.
        Perfume is deliberately absent: you cannot prompt an image generator
        for a smell.

        TOPS AND BOTTOMS ARE WORN AS PAIRS. A gifted top (silk_blouse,
        sweater) only appears if she also owns a bottom (trousers,
        pencil_skirt), and vice versa - otherwise the prompt specified a top
        with no bottom and the image came out half-dressed. When she owns one
        half but not the other, she wears a plain fallback garment instead
        (an attractive blouse / attractive slacks) so she is never naked in
        the picture; the fallback is bland on purpose - the real gift is the
        point, and the visual variety is deliberately reduced until the
        player gifts both halves."""
        gifted = girl.get("gifted", [])
        owned_cats = {it.get("category") for it in gifted}
        has_top = bool(owned_cats & set(self.TOP_CATEGORIES))
        has_bottom = bool(owned_cats & set(self.BOTTOM_CATEGORIES))
        has_lingerie = bool(owned_cats & set(self.LINGERIE_CATEGORIES))
        names = []
        # THE DEFAULT IS A FULL PAIR (v0.7.50, Apollo): when nothing wearable
        # is drawn - no gifts, an accessories-only closet, a hosiery-only
        # closet, or a draw that landed on footwear - she is described in
        # the attractive blouse and attractive slacks. An empty wardrobe
        # used to leave the prompt saying only 'an elegant outfit', which
        # weak generators read as nudity; this is not that moment in the
        # game. Accessories still ride along below the pair.
        default_pair = [self.FALLBACK_TOP["name"], self.FALLBACK_BOTTOM["name"]]
        ot = girl.get("outfit_today")
        if ot is not None and ot < len(gifted):
            item = gifted[ot]
            cat = item.get("category")
            if cat in self.HOSIERY_CATEGORIES:
                # hosiery is never "the outfit" - the slot logic in
                # worn_extras decides whether it rides along tonight
                pass
            elif cat in self.TOP_CATEGORIES:
                # a top: pair it with a bottom (real if owned, fallback if not)
                names.append(item["name"])
                partner = next((it for it in gifted
                                if it.get("category") in self.BOTTOM_CATEGORIES), None)
                names.append(partner["name"] if partner else self.FALLBACK_BOTTOM["name"])
            elif cat in self.BOTTOM_CATEGORIES:
                # a bottom: pair it with a top (real if owned, fallback if not)
                partner = next((it for it in gifted
                                if it.get("category") in self.TOP_CATEGORIES), None)
                names.append(partner["name"] if partner else self.FALLBACK_TOP["name"])
                names.append(item["name"])
            elif cat in self.FOOTWEAR_CATEGORIES:
                # footwear is not an outfit: she still gets the full pair,
                # and the heels she drew ride along with it
                names = list(default_pair)
                names.append(item["name"])
            else:
                names.append(item["name"])
        if not names:
            # nothing wearable was drawn: the full fallback pair IS the
            # outfit - she is never framed unclothed by accident
            names = list(default_pair)
        # accessories and hosiery ride along by SLOT - one per category,
        # most recently gifted wins, hosiery only over visible legs
        for it in self.worn_extras(girl):
            names.append(it["name"])
        return names

    def wardrobe_bonus(self, girl):
        """Small earnings bonus from what she wears tonight: 0.5% per
        revealing point across the worn pieces (chosen outfit + fallback
        garment if one kicked in + accessories), hard-capped at 5%. Revealing
        gifts pay off slightly when she chooses to wear them - a nudge, not
        an economy. Old saves without the field are handled by .get."""
        gifted = girl.get("gifted", [])
        owned_cats = {it.get("category") for it in gifted}
        has_top = bool(owned_cats & set(self.TOP_CATEGORIES))
        has_bottom = bool(owned_cats & set(self.BOTTOM_CATEGORIES))
        has_lingerie = bool(owned_cats & set(self.LINGERIE_CATEGORIES))
        rev = 0
        ot = girl.get("outfit_today")
        if ot is not None and ot < len(gifted):
            cat = gifted[ot].get("category")
            if cat in self.HOSIERY_CATEGORIES and not has_lingerie:
                pass  # hosiery with no lingerie is not worn - no bonus
            elif cat in self.TOP_CATEGORIES and not has_bottom:
                rev += gifted[ot].get("revealing", 0) + self.FALLBACK_BOTTOM["revealing"]
            elif cat in self.BOTTOM_CATEGORIES and not has_top:
                rev += self.FALLBACK_TOP["revealing"] + gifted[ot].get("revealing", 0)
            else:
                rev += gifted[ot].get("revealing", 0)
        # only the SLOTS she actually wears pay the bonus - four necklaces
        # in the closet are not four necklaces on the body
        for it in self.worn_extras(girl):
            rev += it.get("revealing", 0)
        # worn makeup counts too (one item per category, as prompted)
        for it in self.worn_makeup(girl):
            rev += it.get("revealing", 0)
        bonus = rev * self.WARDROBE_BONUS_PER_POINT
        return min(bonus, self.WARDROBE_BONUS_MAX)

    def pick_outfit(self, girl):
        """She dresses herself each morning from what you have given her.
        Deterministic per (seed, day, girl) so replays and tests agree."""
        gifted = girl.get("gifted", [])
        if not gifted:
            girl["outfit_today"] = None
            return None
        st = self.state
        rng = random.Random("%s:outfit:%s:%s" % (st["seed"], st["day"], girl["first"]))
        worn = girl.get("outfit_today")
        worn_item = gifted[worn] if isinstance(worn, int) and worn < len(gifted) else None
        # accessories (jewelry, hair accessories) never win the outfit draw;
        # they ride along with whatever outfit she picks (worn_outfit_names)
        cand = [i for i, it in enumerate(gifted)
                if it.get("category") not in self.OUTFIT_EXCLUDED]
        if not cand:
            girl["outfit_today"] = None
            return None
        weights = [self.outfit_weight(girl, gifted[i], worn_item) for i in cand]
        idx = rng.choices(cand, weights=weights, k=1)[0]
        girl["outfit_today"] = idx
        girl.pop("dress_charged", None)
        return gifted[idx]

    # ------------------------------------------------------ dressing room

    DRESSING_ROOM = "dressing_room"

    def dress_outfit(self, girl_first, gifted_idx):
        """The dressing room: YOU pick what she wears tonight.

        Overrides the morning draw (pick_outfit) until the next morning.
        Choosing a piece she finds too revealing costs Spirit again, with
        the same math as a disliked gift: -(3 + (revealing - tolerance)).
        A piece within her tolerance costs nothing; a piece she loves
        (+2 or more above tolerance is still just 'accepted') pays her
        favor only when she actually loves it (revealing <= tolerance).
        Accessories, makeup and hosiery are not outfits - picking them
        is refused. Re-picking the same piece does not charge twice."""
        st = self.state
        self._require_planning()
        if self.DRESSING_ROOM not in st.get("improvements", []):
            raise ValueError("Build the Dressing Room first")
        girl = self._find_staff(girl_first)
        gifted = girl.get("gifted", [])
        if not (isinstance(gifted_idx, int) and 0 <= gifted_idx < len(gifted)):
            raise ValueError("She does not own that piece")
        item = gifted[gifted_idx]
        if item.get("category") in self.OUTFIT_EXCLUDED:
            raise ValueError("That is not an outfit - it rides along with one")
        if girl.get("outfit_today") == gifted_idx and girl.get("dress_charged") == gifted_idx:
            return {"delta": 0, "note": "already wearing it"}
        rev, tol = item.get("revealing", 0), girl["tolerance"]
        if rev <= tol:
            delta, note = item.get("favor", 0), "loves it"
        elif rev <= tol + 2:
            delta, note = max(1, item.get("favor", 0) // 2), "accepts it, though"
        else:
            delta, note = -(3 + (rev - tol)), "takes it politely and says nothing more"
        girl["outfit_today"] = gifted_idx
        girl["dress_charged"] = gifted_idx
        girl["spirit"] = max(0, min(100, girl["spirit"] + delta))
        self._event("%s puts on the %s - %s (Spirit %s%d)."
                    % (girl["first"], item["name"], note,
                       "+" if delta > 0 else "", delta))
        self.save()
        return {"delta": delta, "note": note}

    def pick_outfits(self):
        for g in self.state["staff"]:
            self.pick_outfit(g)

    def evening_digest(self, results, quitters, billed_now, unserved=None,
                       prestige_dropped=False):
        """The end-of-night report: engine facts in templated prose. The LLM
        may voice it later; the engine always owns the truth."""
        st = self.state
        foreclosed = bool(st.get("just_foreclosed"))
        st["just_foreclosed"] = False
        night = max(1, st["day"] - 1)
        rng = random.Random("%s:digest:%d:%d" % (st["seed"], st["weeks_billed"], night))
        lines = []
        total = sum(r["house"] for r in results)
        gross = sum(r["gross"] for r in results)
        if foreclosed:
            lines.append({"kind": "foreclose",
                          "text": "The bank took the House. You start over - the library of imported women remains yours."})
        if not results:
            lines.append({"kind": "quiet",
                          "text": "A quiet night. No bookings, no earnings - even the bar stayed empty."})
        else:
            lines.append({"kind": "money",
                          "text": "The House took $%d of a $%d gross." % (total, gross)})
            for r in results:
                first = r["girl"].split(" ")[0]
                tpl = rng.choice(self.DIGEST_LINES[r["outcome"]])
                text = tpl % (first, r["client"], r["service"])
                if r["outcome"] == "MISS" and r.get("avg", 0) <= 0:
                    text += " The work asked for things she does not offer."
                lines.append({"kind": r["outcome"].lower(), "text": text})
        if unserved:
            lines.append({"kind": "warn",
                          "text": "%d client%s left without service tonight - the town is talking. (Rep -%d)"
                                  % (unserved, "s" if unserved != 1 else "", unserved)})
        for q in quitters:
            lines.append({"kind": "quit",
                          "text": "%s walked out for good. Her gifts went with her." % q["first"]})
        if prestige_dropped:
            lines.append({"kind": "warn",
                          "text": "Word got around town - the House slips to Prestige %d." % st["prestige"]})
        for g in st["staff"]:
            if g["spirit"] <= self.SPIRIT_WARN:
                lines.append({"kind": "warn",
                              "text": "%s is struggling - her Spirit is down to %d." % (g["first"], g["spirit"])})
        if billed_now:
            lb = st.get("last_bill") or {}
            lines.append({"kind": "bill",
                          "text": "The weekly bill came due: $%d upkeep and $%d in wages. The hot list has turned."
                                  % (lb.get("upkeep", 0), lb.get("wages", 0))})
        else:
            n = self.bill_nights_left()
            if n <= 2:
                lines.append({"kind": "bill",
                              "text": "The weekly bill ($%d upkeep, plus wages) is due in %d night%s."
                                      % (self.upkeep_breakdown()["total"], n, "s" if n != 1 else "")})
        return {"night": night, "foreclosed": foreclosed,
                "total_house": total, "lines": lines}

    def _weekly(self):
        st = self.state
        upkeep = self.upkeep_breakdown()["total"]
        wages = sum(g["wages_owed"] for g in st["staff"])
        for g in st["staff"]:
            g["wages_owed"] = 0
        st["cash"] -= upkeep + wages
        st["weeks_billed"] += 1
        st["last_bill"] = {"upkeep": upkeep, "wages": wages}
        st["rep"] = max(0, st["rep"] - 3)
        if st["rep"] < self.PRESTIGE_DROP_REP and st["prestige"] > 1:
            st["prestige"] -= 1
            st["rep"] = 15  # hysteresis: a bad week hurts, it does not end you
            self._event("The word on the street is bad. The House loses prestige.")
        if st["prestige"] < self.MAX_PRESTIGE:
            rep_needed = 30 + 15 * st["prestige"]
            cash_needed = 600 * st["prestige"]
            if st["rep"] >= rep_needed and st["cash"] >= cash_needed:
                st["prestige"] += 1
                self._event("The House is rising - Prestige %d!" % st["prestige"])
                if st["prestige"] == self.MAX_PRESTIGE:
                    st["won"] = True
        rng = random.Random("%s:week:%s" % (st["seed"], st["weeks_billed"]))
        self._refresh_hot_list(rng)
        self._refresh_market()
        if st["cash"] < 0:
            self._foreclose()

    def _foreclose(self):
        st = self.state
        st["just_foreclosed"] = True
        st["cash"] = self.FORECLOSE_CASH
        st["day"] = 1
        st["rep"] = self.START_REP
        st["prestige"] = 1
        st["won"] = False
        st["rooms"] = 0  # the bank takes the improvements with it
        st["staff"] = []
        st["taken_first_names"] = []
        st["history"] = []
        st["inventory"] = []
        self._event("The bank took the House. You start over - the library of imported women remains yours.")
        rng = random.Random("%s:fc:%s" % (st["seed"], st["weeks_billed"]))
        self._refresh_hot_list(rng)
        st["staff"] = [self._gen_girl(rng) for _ in range(2)]
        self._refresh_market()
        self._gen_store()
        self._new_clients()

    # ------------------------------------------------------- import library

    def library(self):
        if not self.library_path.exists():
            return []
        lib = json.loads(self.library_path.read_text())
        for g in lib:  # old library files predate keepsakes/lora/pictorial keys
            _migrate_appearance(g, self.data.get("appearance", {}))
            g.setdefault("keepsakes", [])
            g.setdefault("lora_tag", None)
            g.setdefault("pictorial_log", {})
            g.setdefault("pictorial_files", {})
            if not g.get("archetype"):
                g["archetype"] = archetype_for_traits(self.data["archetypes"]["archetypes"], g.get("traits", []))
        return lib

    def _save_library(self, lib):
        self.library_path.write_text(json.dumps(lib, indent=1))

    def import_card(self, png_bytes, source_name="card.png"):
        from .cards import import_card
        card = import_card(png_bytes, source_name=source_name)
        sheet = self._derive_sheet(card)
        lib = self.library()
        if any(g["first"].lower() == sheet["first"].lower() for g in lib + self.state["staff"]):
            raise ValueError("%s is already in your library or on staff" % sheet["name"])
        lib.append(sheet)
        self._save_library(lib)
        self._insert_import_now(sheet)
        self._event("%s has taken a room - watch the market." % sheet["name"])
        self.save()
        return sheet

    def llm_import_sheet(self, png_bytes, source_name="card.png", llm_client=None):
        """Import with LLM assistance. The keyword scanner (_derive_sheet) runs
        first as a floor; the LLM gets the raw card text and our controlled
        vocabularies and returns a JSON patch of corrected fields. If the LLM
        is off, unreachable, or returns junk we silently keep the keyword
        result - importing a card never depends on the network."""
        from .cards import import_card
        card = import_card(png_bytes, source_name=source_name)
        sheet = self._derive_sheet(card)
        sheet["llm_assisted"] = False
        sheet["llm_error"] = ""
        if llm_client is not None:
            try:
                before = json.dumps(sheet, sort_keys=True)
                patch = llm_import_patch(card, sheet, self.data, llm_client)
                sheet = _apply_llm_patch(sheet, patch, self.data)
                # "assisted" = the model returned a real patch that changed
                # something on the sheet (empty patch or no-op = keyword win)
                sheet["llm_assisted"] = bool(patch) and (
                    json.dumps(sheet, sort_keys=True) != before)
            except Exception as ex:
                # keyword floor stands, but the reason is RECORDED, never
                # swallowed - silent failures were the '.75' incident's
                # best friend
                sheet["llm_error"] = "%s: %s" % (type(ex).__name__, ex)
        lib = self.library()
        if any(g["first"].lower() == sheet["first"].lower() for g in lib + self.state["staff"]):
            raise ValueError("%s is already in your library or on staff" % sheet["name"])
        lib.append(sheet)
        self._save_library(lib)
        return sheet

    def _derive_sheet(self, card):
        # scan ALL card text, not just three fields - specs live in many places
        parts = [card.get("description", ""), card.get("personality", ""),
                 card.get("scenario", ""), card.get("mes_example", "")]
        parts.extend(str(t) for t in card.get("tags", []) or [])
        text = " ".join(parts).lower()
        app = self.data["appearance"]
        hair = next((h for h in app["hair"] if h in text), rng_choice_fixed(app["hair"], text))
        # hair synonyms cards actually use (a "blonde" card should not read as black)
        if hair == "black":
            for syn in ("blonde", "blond", "golden hair", "sunny hair"):
                if syn in text:
                    hair = "blonde"
                    break
        elif hair == "blonde":
            for syn in ("dirty blonde", "honey", "sandy hair"):
                if syn in text and "platinum" not in text:
                    hair = "strawberry blonde" if "strawberry" in text else hair
        chest = "average"
        for kw, val in (("huge breasts", "very large"), ("large breasts", "large"), ("busty", "large"),
                        ("top heavy", "large"), ("big breasts", "large"),
                        ("very small breasts", "very small"), ("tiny breasts", "very small"),
                        ("small breasts", "small"), ("flat chest", "very small"),
                        ("perky", "small"), ("smaller chest", "small")):
            if kw in text:
                chest = val
                break
        # body: exactly ONE word on the plain scale. Scan the scale in
        # order (skinny end first) and take the first hit; then map card
        # synonyms onto the scale. Longest-first so 'very skinny' is not
        # eaten by 'skinny'.
        body = ["average"]
        for b in sorted(app["body"], key=len, reverse=True):
            if b.lower() in text:
                body = [b]
                break
        else:
            for syn, canon in (("morbidly obese", "very fat"), ("ssbbw", "very fat"),
                               ("bbw", "chubby"), ("obese", "very fat"),
                               ("fat", "chubby"), ("heavyset", "chubby"),
                               ("full figured", "chubby"), ("curvy", "chubby"),
                               ("overweight", "chubby"), ("slim", "skinny"),
                               ("athletic", "slender"), ("petite", "slender"),
                               ("skinny", "skinny")):
                if syn in text:
                    body = [canon]
                    break
        face = "pretty"
        for kw, val in (("gorgeous", "striking"), ("stunning", "striking"), ("beautiful", "striking"),
                        ("ugly", "unconventional"), ("plain", "plain"), ("cute", "cute"),
                        ("pretty", "pretty"), ("attractive", "striking")):
            if kw in text:
                face = val
                break
        age = 30
        for token in text.replace(",", " ").split():
            if token.isdigit() and 18 <= int(token) <= 65:
                age = int(token)
                break
        # height: one word, short -> tall. 'petite' counts as short.
        height = "short" if ("short" in text or "petite" in text) else (
            "tall" if "tall" in text else "average")
        # heritage: collect ALL keyword hits (a card can say 'white woman...'
        # AND 'from North Africa'), prefer the more specific regional term,
        # and map onto the canonical appearance.json vocab so imported women
        # use the same words as generated ones. Old bug: 'white woman' mapped
        # to 'White' (not in vocab) and 'african' to 'Black' (lost North
        # African) - names, cards and portraits contradicted each other.
        # rank 2 = explicit regional origin ('from North Africa', 'moroccan');
        # rank 1 = skin-tone/general descriptor ('white woman', 'blonde').
        # When both appear, the regional origin wins - a card that says
        # 'white woman ... from North Africa' means North African.
        heritage_hits = []  # (rank, val)
        covered = []  # (start, end) spans already claimed by longer phrases
        for kw, val, rank in (
                ("native american", "Indigenous American", 2),
                ("pacific islander", "Pacific Islander", 2),
                ("sub-saharan", "Sub-Saharan African", 2),
                ("north african", "North African", 2),
                ("north africa", "North African", 2),
                ("middle eastern", "Middle Eastern", 2),
                ("east asian", "East Asian", 2),
                ("indigenous", "Indigenous American", 2),
                ("polynesian", "Pacific Islander", 2),
                ("latina", "Latin American", 2), ("hispanic", "Latin American", 2),
                ("latine", "Latin American", 2),
                ("japanese", "East Asian", 2), ("korean", "East Asian", 2),
                ("chinese", "East Asian", 2), ("asian", "East Asian", 2),
                ("moroccan", "North African", 2), ("egyptian", "North African", 2),
                ("maghrebi", "North African", 2), ("algerian", "North African", 2),
                ("tunisian", "North African", 2), ("libyan", "North African", 2),
                ("african", "Sub-Saharan African", 2),
                ("afro", "Sub-Saharan African", 2),
                ("nigerian", "Sub-Saharan African", 2), ("ethiopian", "Sub-Saharan African", 2),
                ("scandinavian", "Northern European", 2),
                ("nordic", "Northern European", 2), ("slavic", "Northern European", 2),
                ("russian", "Northern European", 2),
                ("indian", "South Asian", 2), ("desi", "South Asian", 2),
                ("persian", "Middle Eastern", 2), ("arab", "Middle Eastern", 2),
                ("mediterranean", "Mediterranean", 2), ("italian", "Mediterranean", 2),
                ("greek", "Mediterranean", 2),
                ("black woman", "Sub-Saharan African", 1),
                ("white woman", "Northern European", 1),
                ("caucasian", "Northern European", 1),
                ("white", "Northern European", 1)):
            idx = text.find(kw)
            if idx < 0:
                continue
            span = (idx, idx + len(kw))
            if any(cs <= span[0] and span[1] <= ce for cs, ce in covered):
                continue  # already covered by a longer phrase
            covered.append(span)
            heritage_hits.append((rank, val))
        if heritage_hits:
            # highest rank wins; among equals, longest phrase (first matched)
            heritage = max(heritage_hits, key=lambda hv: hv[0])[1]
        else:
            heritage = "Mixed heritage"
        traits = [t for t in self.data["personas"]["traits"] if t in text][:4] or ["guarded"]
        stances = {t: 0 for t in self.data["services"]["tags"]}
        for kw, deltas in IMPORT_STANCE_KEYWORDS.items():
            if kw in text:
                for tag, d in deltas.items():
                    stances[tag] = max(-2, min(2, stances.get(tag, 0) + d))
        tolerance = 4
        if "kinky" in text:
            tolerance = 8
        elif "modest" in text or "shy" in text:
            tolerance = 0
        name = card.get("name", "Unknown").strip() or "Unknown"
        first = name.split()[0]
        gift_taste = rng_choice_fixed(self.data["personas"]["gifts"], name)
        return {
            "first": first, "name": name, "imported": True, "source": card.get("source", "card.png"),
            "card": {"description": card.get("description", ""), "personality": card.get("personality", ""),
                     "tags": card.get("tags", [])[:10]},
            "appearance": {"age": age, "hair": hair, "chest": chest, "body": body,
                           "height": height, "face": face, "heritage": heritage,
                           "marks": []},
            "stances": stances, "traits": traits, "archetype": archetype_for_traits(self.data["archetypes"]["archetypes"], traits), "tolerance": tolerance,
            "gift_taste": gift_taste, "skill": 6, "spirit": 60,
            "rapport": 0, "stage": "stranger", "wages_owed": 0, "outfits": [], "gifted": [],
            "wish": None, "hired_day": self.state["day"] if self.state else 1,
            "lora_tag": None, "keepsakes": [],
        }

    def update_library(self, first, stances=None, appearance=None, traits=None,
                       tolerance=None, gift_taste=None):
        """Edit any part of a library sheet before hiring. The machine guesses
        from the card text; Apollo makes it true."""
        lib = self.library()
        entry = next((g for g in lib if g["first"].lower() == first.lower()), None)
        if entry is None:
            raise ValueError("%s is not in your library" % first)
        if stances:
            vocab = set(self.data["services"]["tags"])
            for t, v in stances.items():
                if t in vocab and v in STANCE_LABEL:
                    entry["stances"][t] = int(v)
        if appearance:
            app = self.data["appearance"]
            ap = entry.setdefault("appearance", {})
            if appearance.get("hair") in app["hair"]:
                ap["hair"] = appearance["hair"]
            if appearance.get("chest") in app["chest"]:
                ap["chest"] = appearance["chest"]
            if appearance.get("face") in app["face"]:
                ap["face"] = appearance["face"]
            if appearance.get("body"):
                # one body word only - the first valid one wins
                hit = next((b for b in appearance["body"] if b in app["body"]), None)
                if hit:
                    ap["body"] = [hit]
            if appearance.get("age") is not None:
                try:
                    a = int(appearance["age"])
                    ap["age"] = max(18, min(65, a))
                except (TypeError, ValueError):
                    pass
            if appearance.get("heritage"):
                ap["heritage"] = str(appearance["heritage"])[:40]
            if appearance.get("height"):
                # one height word only ("short" / "average" / "tall")
                hit = next((h for h in appearance["height"]
                            if h in ("short", "average", "tall")), None)
                if hit:
                    ap["height"] = hit
        if traits is not None:
            vocab = set(self.data["personas"]["traits"])
            picked = [t for t in traits if t in vocab][:4]
            entry["traits"] = picked or ["guarded"]
        if tolerance is not None:
            try:
                entry["tolerance"] = max(0, min(10, int(tolerance)))
            except (TypeError, ValueError):
                pass
        if gift_taste in self.data["personas"]["gifts"]:
            entry["gift_taste"] = gift_taste
        self._save_library(lib)
        return entry

    def clear_library(self):
        self._save_library([])


IMPORT_SYSTEM_PROMPT = """You convert SillyTavern character card text into a structured JSON sheet for a management game. You are given the card text, a keyword-based draft sheet, and the allowed vocabularies.

CRITICAL OUTPUT RULES:
- Your ENTIRE response must be one JSON object. Nothing else.
- No prose before or after. No explanations. No markdown fences. No commentary.
- If the draft is already correct, respond with exactly: {}

Allowed fields (include only fields you are correcting):
- appearance.hair: one of HAIR
- appearance.chest: one of CHEST
- appearance.face: one of FACE
- appearance.body: array with EXACTLY ONE word from BODY (the plain scale: very skinny, skinny, slender, average, chubby, very fat)
- appearance.age: integer 18-65
- appearance.heritage: EXACTLY one of: Northern European, Mediterranean, Middle Eastern, North African, Sub-Saharan African, East Asian, Southeast Asian, South Asian, Latin American, Indigenous American, Pacific Islander, Mixed heritage. Pick the one that fits the card text AND does not contradict her name (a woman named Yuki is East Asian unless the card says otherwise). If the card contradicts the name (e.g. 'white woman named Yuki from North Africa'), follow the CARD TEXT, not the name.
- traits: 2-4 items from TRAITS that match her personality
- tolerance: integer 0-10 (0 modest/shy, 5 average, 10 openly kinky)
- gift_taste: one of GIFTS

Judge from the card text only. If the card says nothing about a field, do not touch it. Never invent.

CORRECT EXAMPLE of a full response:
{"appearance": {"hair": "blonde"}, "traits": ["warm", "playful"], "tolerance": 7}

That is the shape. Your whole response must look like that.
"""


def llm_import_patch(card, sheet, data, llm_client):
    """Ask the LLM to correct the keyword-derived sheet. Returns a patch dict
    (possibly empty). Raises on any transport/parse failure - caller decides
    whether to fall back."""
    vocab = (
        data["appearance"]["hair"], data["appearance"]["chest"],
        data["appearance"]["face"], data["appearance"]["body"],
        data["personas"]["traits"], data["personas"]["gifts"],
    )
    system = (IMPORT_SYSTEM_PROMPT
              .replace("HAIR", ", ".join(vocab[0]))
              .replace("CHEST", ", ".join(vocab[1]))
              .replace("FACE", ", ".join(vocab[2]))
              .replace("BODY", ", ".join(vocab[3]))
              .replace("TRAITS", ", ".join(vocab[4]))
              .replace("GIFTS", ", ".join(vocab[5])))
    card_text = "\n".join(filter(None, [
        "NAME: " + str(card.get("name", "")),
        "DESCRIPTION: " + str(card.get("description", ""))[:3000],
        "PERSONALITY: " + str(card.get("personality", ""))[:800],
        "SCENARIO: " + str(card.get("scenario", ""))[:800],
        "TAGS: " + ", ".join(str(t) for t in (card.get("tags") or [])[:15]),
    ]))
    draft = json.dumps({
        "appearance": sheet["appearance"],
        "traits": sheet["traits"],
        "tolerance": sheet["tolerance"],
        "gift_taste": sheet["gift_taste"],
    })
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": "CARD TEXT:\n" + card_text +
         "\n\nDRAFT SHEET (keyword-derived, may be wrong):\n" + draft +
         "\n\nReturn the JSON patch now."},
    ]
    # Use the client's configured max_tokens (his config allows 2048). The
    # old hardcoded 400 TRUNCATED chatty models mid-JSON - no parseable
    # object, silent keyword fallback, "LLM unreachable" for a working LLM.
    raw = llm_client.chat(messages)
    try:
        return _extract_json_object(raw)
    except ValueError:
        # one blunt retry: chatty models sometimes need being told twice
        messages = messages + [
            {"role": "assistant", "content": raw[:400]},
            {"role": "user",
             "content": "That reply contained no JSON object. Respond again "
                        "with ONLY the JSON patch and nothing else."}]
        raw = llm_client.chat(messages)
        return _extract_json_object(raw)


def _extract_json_object(raw):
    """Pull the first complete, parseable JSON object out of an LLM reply.
    Scans forward from each '{' and takes the first span that parses - so a
    rambling preamble with stray braces (or an incomplete example inside the
    prose) cannot poison the result. Raises ValueError if nothing parses."""
    for start in (i for i, ch in enumerate(raw) if ch == "{"):
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(raw)):
            ch = raw[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(raw[start:i + 1])
                    except json.JSONDecodeError:
                        break  # not this span; try the next '{'
                    if isinstance(obj, dict):
                        return obj
                    break
    raise ValueError("no parseable JSON object in LLM response")


def _apply_llm_patch(sheet, patch, data):
    """Merge an LLM patch into a sheet, validating every value against the
    controlled vocabularies. Anything invalid is ignored."""
    if not isinstance(patch, dict):
        return sheet
    app = data["appearance"]
    pa = patch.get("appearance")
    if isinstance(pa, dict):
        ap = sheet.setdefault("appearance", {})
        if pa.get("hair") in app["hair"]:
            ap["hair"] = pa["hair"]
        if pa.get("chest") in app["chest"]:
            ap["chest"] = pa["chest"]
        if pa.get("face") in app["face"]:
            ap["face"] = pa["face"]
        if isinstance(pa.get("body"), list):
            hit = next((b for b in pa["body"] if b in app["body"]), None)
            if hit:
                ap["body"] = [hit]
        try:
            if pa.get("age") is not None:
                ap["age"] = max(18, min(65, int(pa["age"])))
        except (TypeError, ValueError):
            pass
        if pa.get("heritage"):
            ap["heritage"] = _canon_heritage(str(pa["heritage"])[:40], data)
        if pa.get("height") in app.get("height", []):
            ap["height"] = pa["height"]
    vocab = set(data["personas"]["traits"])
    if isinstance(patch.get("traits"), list):
        picked = [t for t in patch["traits"] if t in vocab][:4]
        if picked:
            sheet["traits"] = picked
    try:
        if patch.get("tolerance") is not None:
            sheet["tolerance"] = max(0, min(10, int(patch["tolerance"])))
    except (TypeError, ValueError):
        pass
    if patch.get("gift_taste") in data["personas"]["gifts"]:
        sheet["gift_taste"] = patch["gift_taste"]
    return sheet


def rng_choice_fixed(seq, key):
    import hashlib
    h = int(hashlib.md5(key.encode("utf-8")).hexdigest(), 16)
    return seq[h % len(seq)]
