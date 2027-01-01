"""Prompt construction for The Gilded Hour (M3).

The game assembles natural-language prompts; the PLAYER's image tool renders
them. Nothing here is explicit: prompts are tasteful and elegant, and any
richer content is the player's business with their own tools (the prompt
packet). Prompts are deterministic per subject so caches stay stable.
"""

NEGATIVE = ("blurry, deformed, disfigured, extra fingers, missing fingers, "
            "bad anatomy, watermark, text, logo, lowres")

# player-configurable style suffix (rides at the very end, after the LoRA tag,
# VEHotel-style: tags minimal, at the end)
STYLE_SUFFIX = ""

# trait -> expression vocabulary (portrait warmth varies by persona)
TRAIT_EXPRESSION = {
    "warm": "a warm open smile",
    "vivacious": "a bright laughing expression",
    "playful": "a mischievous smile",
    "flirtatious": "a knowing, confident smile",
    "romantic": "a soft, dreamy expression",
    "icy": "a cool, composed expression",
    "stern": "a serious, poised expression",
    "guarded": "a calm, watchful expression",
    "shy": "a gentle, slightly shy smile",
    "vain": "a poised, self-assured expression",
    "cynical": "a dry, amused smirk",
    "nurturing": "a kind, caring expression",
    "maternal": "a gentle, warm expression",
    "bossy": "a commanding, confident expression",
    "calm": "a serene expression",
    "anxious": "a soft, thoughtful expression",
    "elegant": "a graceful, elegant expression",
    "rebellious": "a bold, defiant spark in her eyes",
    "loyal": "a steady, trusting expression",
    "sweet": "a sweet, genuine smile",
    "sardonic": "a wry smile",
    "adventurous": "a bright, daring expression",
    "ditzy": "a bright, slightly scatterbrained smile",
    "intellectual": "a thoughtful, knowing expression",
    "dreamy": "a soft, daydreamy expression",
    "ambitious": "a focused, determined expression",
    "competitive": "a playful, challenging smile",
    "generous": "a warm, giving smile",
    "bubbly": "an effervescent smile",
}

FACE_WORD = {
    "striking": "strikingly beautiful",
    "pretty": "pretty",
    "cute": "cute, girl-next-door",
    "plain": "plain-featured",
    "unconventional": "unconventional, characterful",
}

# height words an image generator understands (short/average/tall)
def _height_phrase(a):
    h = a.get("height", "average")
    return {"short": "short", "tall": "tall"}.get(h, "")


def venue_descriptor(venue, girl, variant=0, lora_tag=None, outfits=None,
                     makeup=None):
    """POV keepsake prompt: the player is the camera. Only she is ever in
    frame - her across the table, her in the mirror, her reflected in the
    fitting room. Weakest image models only ever render one woman.
    outfits/makeup: what she is actually wearing tonight (the API passes
    engine.worn_keepsake's lists - footwear omitted, see that method), so a
    keepsake shows her in the clothes she owns, not whatever the generator
    improvises. The LoRA tag (and the global style suffix) ride at the very
    end, same convention as girl_prompt - a woman's images must all carry
    her tag."""
    a = girl["appearance"]
    marks = ", ".join(a.get("marks", []))
    parts = [
        "point of view photograph, the viewer is the one spending time with her",
        "a %d-year-old %s woman" % (a["age"], a.get("heritage", "")),
        "%s build" % ", ".join(a["body"]),
        _height_phrase(a),
        "%s %s hair" % (a["hair"], a.get("hair_style", "long" if a["age"] < 50 else "short")),
        "%s face" % FACE_WORD.get(a["face"], "pretty"),
    ]
    parts = [p for p in parts if p]
    if marks:
        parts.append("with " + marks)
    if outfits:
        parts.append("wearing " + ", ".join(outfits))
    if makeup:
        # same phrasing as girl_prompt: cosmetics, not clothing
        parts.append("her face finished with " + ", ".join(makeup))
    parts.append(venue["pov"])
    if variant:
        poses = ["caught in a candid moment",
                 "mid-laugh, completely at ease",
                 "glancing up just as the shutter clicks"]
        parts.append(poses[variant % len(poses)])
    parts.append("warm intimate lighting, shallow depth of field, tasteful")
    prompt = ", ".join(p for p in parts if p)
    if lora_tag and lora_tag.strip():
        prompt += " " + lora_tag.strip()  # LoRA tags ride at the very end
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt


# ---- the photoshoots (v0.7.54) ----
# Apollo's directive: these prompts are LONG, LLM-style prose - full
# sentences, real poses, real camera work (framing, lens, angle, light).
# Modern generators read flowing description far better than tag soup, so
# the ONLY tags in a shoot prompt are the LoRA tag and the global style
# suffix, and they ride at the very end - same convention as everything
# else in this file.

def shoot_prompt(defn, girl, beat, outfits=None, makeup=None,
                 variant=0, lora_tag=None):
    """One frame of a booked photoshoot: her full identity as flowing prose,
    the setting, and the beat - which is a written-out pose WITH its camera
    direction (framing, angle, lens). The beats live in data/shoots.json so
    the poses are authored, not improvised. Wardrobe follows the keepsake
    rules (what she actually owns, footwear omitted). Perfume is filtered:
    you cannot prompt a generator for a smell.
    """
    a = girl["appearance"]
    age = a["age"]
    marks = ", ".join(a.get("marks", []))
    expression = ""
    for t in girl.get("traits", []):
        if t in TRAIT_EXPRESSION:
            expression = TRAIT_EXPRESSION[t]
            break
    if not expression:
        expression = "a warm, confident expression"
    outfits = [o for o in (outfits or []) if "perfume" not in o.lower()]

    identity = ("Professional editorial photograph of a %d-year-old %s woman, "
                "%s, with a %s build, %s, a %s chest, %s %s hair and a %s face%s." % (
                    age, a.get("heritage", ""), _age_phrase(age, a["hair"]),
                    ", ".join(a["body"]), _height_phrase(a) or "of average height",
                    a["chest"],
                    a["hair"], a.get("hair_style", "long" if age < 50 else "short"),
                    FACE_WORD.get(a["face"], "pretty"),
                    (", with " + marks) if marks else ""))
    sentences = [identity, "Her expression is " + expression + "."]
    if makeup:
        sentences.append("Her face is finished with " + ", ".join(makeup) + ".")
    if outfits:
        sentences.append("She is wearing " + ", ".join(outfits) + ".")
    else:
        sentences.append("She is wearing " + DEFAULT_WARDROBE + ".")
    sentences.append(defn["setting"].rstrip(".") + ".")
    sentences.append(beat)
    if variant:
        # re-roll: shift the framing so a regeneration lands somewhere new
        shifts = ["A slightly different take on the same setup: she has "
                  "shifted her weight and angled her chin.",
                  "Another take: her expression has softened between frames.",
                  "Another take: she has turned a few degrees further "
                  "from the light."]
        sentences.append(shifts[variant % len(shifts)])
    sentences.append("Shot on a full-frame camera, rich editorial color "
                     "grading, shallow depth of field, tasteful.")
    prompt = " ".join(sentences)
    if lora_tag and lora_tag.strip():
        prompt += " " + lora_tag.strip()  # LoRA tags ride at the very end
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt


# THE HOUSE DEFAULT (v0.7.50, Apollo): when a wardrobe list is empty the
# prompt must never leave the clothing ambiguous - 'an elegant outfit' is
# exactly the phrasing weak generators read as nudity. The blouse and the
# slacks are the house default; the engine also guarantees a full pair via
# worn_outfit_names, so this is the defensive layer behind it.
DEFAULT_WARDROBE = "an attractive blouse and slacks"


# Age has to be stated TWICE and in two registers: the bare number alone
# is too weak for most finetunes (Apollo: 'everyone appears to be the
# same 20-something'). The number goes up front; a descriptor phrase for
# the age band reinforces it mid-prompt where the model still weights it.
def _age_phrase(age, hair):
    if age < 25:
        phrase = "young, in her early %ds" % (20 if age < 23 else 20,)
    elif age < 30:
        phrase = "in her mid-to-late %ds" % 20
    elif age < 40:
        phrase = "in her %ds" % (30 if age < 35 else 30,)
    elif age < 50:
        phrase = "mature, in her %ds" % 40
    elif age < 60:
        phrase = "mature, distinguished, in her %ds" % 50
    else:
        phrase = "elderly, silver-haired, in her %ds" % 60
    # silver/gray/white hair is already in the hair vocab - don't double up
    if age >= 60 and hair not in ("silver", "gray", "white", "platinum"):
        phrase += ", her hair showing gray at the temples"
    return phrase


# Spirit drives the face and the stance in every girl picture (Apollo
# v0.7.64): a girl who is unhappy should LOOK unhappy, and a girl who is
# thriving should look it. Bands are absolute (0-100): <=30 anxious/upset,
# >=70 happy/confident, middle ground keeps the trait expression.
SPIRIT_LOW = 30
SPIRIT_HIGH = 70
SPIRIT_LOW_EXPRESSION = "an anxious, upset expression, biting her lip"
SPIRIT_LOW_POSE = "standing stiffly, arms crossed defensively, shoulders hunched"
SPIRIT_HIGH_EXPRESSION = "a bright, happy, relaxed expression"
SPIRIT_HIGH_POSE = "standing relaxed and confident, smiling easily"

def _spirit_phrase(girl):
    """(expression override, pose override) for her current spirit, or
    (None, None) in the middle band where the trait expression stands."""
    s = girl.get("spirit")
    if s is None:
        return None, None
    if s <= SPIRIT_LOW:
        return SPIRIT_LOW_EXPRESSION, SPIRIT_LOW_POSE
    if s >= SPIRIT_HIGH:
        return SPIRIT_HIGH_EXPRESSION, SPIRIT_HIGH_POSE
    return None, None


def girl_prompt(girl, scene="portrait", outfits=None, lora_tag=None,
                variant=0, makeup=None):
    """Natural-language portrait prompt for one woman.

    scene: 'portrait' (house interior), 'date' (candlelit dinner), or
    'session' (private room, elegant - content is the player's own).

    outfits: names of worn pieces (outfit + accessories, as assembled by the
    engine). Perfume is filtered out defensively: it is a well-liked, cheap
    gift with no visual effect - you cannot prompt an image generator for a
    smell.
    """
    # Perfume is a well-liked, cheap gift with NO visual effect - you cannot
    # prompt an image generator for a smell, so it is omitted from every girl
    # image prompt. (The boutique's product shot of a perfume bottle is a
    # separate prompt and stays.)
    outfits = [o for o in (outfits or []) if "perfume" not in o.lower()]
    a = girl["appearance"]
    body = ", ".join(a["body"])
    marks = ", ".join(a.get("marks", []))
    expression = ""
    for t in girl.get("traits", []):
        if t in TRAIT_EXPRESSION:
            expression = TRAIT_EXPRESSION[t]
            break
    if not expression:
        expression = "a warm smile"
    # spirit beats temperament in the picture: she wears her mood
    spirit_expr, spirit_pose = _spirit_phrase(girl)
    if spirit_expr:
        expression = spirit_expr
    # Character-card pictures are always fully dressed (Apollo v0.7.64):
    # uncensored generators read a chest word as permission to undress her.
    # Said in the POSITIVE prompt, never the negative - and only for the
    # card scenes (portrait/conversation); session/date keep their mood.
    if scene in ("portrait", "conversation"):
        expression += ", non-nude, fully clothed, sfw"

    if scene == "date":
        setting = ("seated in a candlelit corner booth of an upscale restaurant, "
                   "soft golden light, wine glasses on the table")
        wardrobe = "an elegant evening dress" + (
            " with " + ", ".join(outfits) if outfits else "")
    elif scene == "session":
        setting = ("standing in a luxurious private room with velvet drapes and "
                   "warm lamplight, intimate and tasteful mood")
        wardrobe = "elegant lingerie" + (
            " in " + ", ".join(outfits) if outfits else "")
    elif scene == "conversation":
        setting = ("close-up portrait framing from the mid-torso up, her face and "
                   "expression the focus, warm lamplight of the house behind her, "
                   "shallow depth of field")
        wardrobe = ("what she is wearing tonight: "
                    + (", ".join(outfits) if outfits else DEFAULT_WARDROBE))
    else:
        setting = ("standing in the plush velvet-and-gold lounge of an exclusive "
                   "modern house, warm lamplight behind her")
        wardrobe = "an elegant outfit" if outfits else             "an elegant outfit: " + DEFAULT_WARDROBE
        if outfits:
            wardrobe += " with " + ", ".join(outfits)

    age = a["age"]
    age_phrase = _age_phrase(age, a["hair"])
    # CLOTHING FIRST (Apollo v0.7.64): the wardrobe is stated before the
    # body so a weak generator anchors on what she wears, not on her
    # measurements. The non-nude guard rides on the expression above.
    parts = [
        "professional photograph of a %d-year-old %s woman" % (age, a.get("heritage", "")),
        "wearing " + wardrobe,
        "%s build" % body,
        _height_phrase(a),
        "%s chest" % a["chest"],
        "%s %s hair" % (a["hair"], a.get("hair_style", "long" if age < 50 else "short")),
        "%s face" % FACE_WORD.get(a["face"], "pretty"),
        age_phrase,
    ]
    if marks:
        parts.append("with " + marks)
    parts.append(expression)
    if makeup:
        # gifted makeup is part of her FACE - phrased separately from the
        # wardrobe so the generator reads it as cosmetics, not clothing
        parts.append("her face finished with " + ", ".join(makeup))
    if spirit_pose:
        # her mood sets the stance; a variant only varies framing when
        # spirit is neutral, so a sad girl never gets the "mid-laugh" pose
        parts.append(spirit_pose)
    elif variant:
        # re-roll: vary the framing words so a regeneration lands somewhere new
        poses = ["caught in a candid moment, head slightly tilted",
                 "standing with quiet confidence, a small knowing smile",
                 "glancing over her shoulder at the camera",
                 "mid-laugh, completely at ease"]
        parts.append(poses[variant % len(poses)])
    parts.append(setting)
    prompt = ", ".join(p for p in parts if p) + ". She looks directly at the camera."
    if lora_tag and lora_tag.strip():
        prompt += " " + lora_tag.strip()  # LoRA tags ride at the very end
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt


def pictorial_prompt(defn, girl, beat, outfits=None, makeup=None,
                     variant=0, lora_tag=None):
    """One frame of a pictorial: the same woman, the same setting, one beat
    of the sequence. The beats are written to read as a filmstrip - each one
    a small step of the story - and the wardrobe follows the same rules as
    the keepsakes (what she actually owns, footwear omitted, see
    engine.worn_keepsake). Language stays clinical and tasteful by design:
    the game renders suggestion, never explicit content, on the player's
    own image pipeline."""
    a = girl["appearance"]
    marks = ", ".join(a.get("marks", []))
    parts = [
        "professional photograph of a %d-year-old %s woman" % (a["age"], a.get("heritage", "")),
        "%s build" % ", ".join(a["body"]),
        _height_phrase(a),
        "%s chest" % a["chest"],
        "%s %s hair" % (a["hair"], a.get("hair_style", "long" if a["age"] < 50 else "short")),
        "%s face" % FACE_WORD.get(a["face"], "pretty"),
    ]
    if marks:
        parts.append("with " + marks)
    if outfits:
        parts.append("wearing " + ", ".join(outfits))
    if makeup:
        parts.append("her face finished with " + ", ".join(makeup))
    parts.append(beat)
    parts.append(defn["setting"])
    parts.append("warm intimate lighting, shallow depth of field, tasteful")
    prompt = ", ".join(p for p in parts if p)
    if variant:
        # re-roll: vary the framing so a regeneration lands somewhere new
        poses = ["caught in a candid moment",
                 "a quiet breath between movements",
                 "glancing toward the camera just before the shutter"]
        prompt += ", " + poses[variant % len(poses)]
    prompt += "."
    if lora_tag and lora_tag.strip():
        prompt += " " + lora_tag.strip()  # LoRA tags ride at the very end
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt


# ---- the room-night composer (v0.7.40) ----
# The player's free-form "direction" rides on top of an engine-built
# identity block. The engine ALWAYS owns who she is (appearance, makeup,
# LoRA tag); the player owns the moment (pose, mood, and which pieces of
# the outfit are still on). Content policy matches the pictorials: it all
# happens in the game, on the player's own pipeline - the engine never
# composes explicit wording; the direction text is the player's own.

ROOM_SETTING = ("in a dim private room at the House, velvet drapes and "
                "candlelight and warm lamplight, the room falling away "
                "into soft shadow around her")

ROOM_DIRECTION_MAX = 400


def clean_direction(text):
    """One line, collapsed whitespace, capped length. Player text rides
    into the prompt as-is - but on a single line, and never endless."""
    text = " ".join((text or "").split())
    return text[:ROOM_DIRECTION_MAX].strip()


def room_prompt(girl, direction=None, keep=None, nude=False, makeup=None,
                variant=0, lora_tag=None):
    """One frame of a room night: her full identity, the room, and the
    player's direction for the moment.

    keep: the names of the worn pieces that are still ON (checkboxes the
    player left checked). When nude is set the CALLER has already filtered
    keep down to accessories/hosiery - a nude body with jewelry still on
    is the whole point of the reverse check. keep empty and not
    nude falls back to the house default (blouse and slacks) - she is never
    framed unclothed by accident, only by the player's explicit check.
    """
    a = girl["appearance"]
    marks = ", ".join(a.get("marks", []))
    expression = ""
    for t in girl.get("traits", []):
        if t in TRAIT_EXPRESSION:
            expression = TRAIT_EXPRESSION[t]
            break
    if not expression:
        expression = "a warm, intimate expression"
    parts = [
        "professional photograph of a %d-year-old %s woman" % (a["age"], a.get("heritage", "")),
        "%s build" % ", ".join(a["body"]),
        _height_phrase(a),
        "%s chest" % a["chest"],
        "%s %s hair" % (a["hair"], a.get("hair_style", "long" if a["age"] < 50 else "short")),
        "%s face" % FACE_WORD.get(a["face"], "pretty"),
    ]
    if marks:
        parts.append("with " + marks)
    parts.append(expression)
    if makeup:
        parts.append("her face finished with " + ", ".join(makeup))
    if nude:
        if keep:
            parts.append("nude, with " + ", ".join(keep))
        else:
            parts.append("nude")
    elif keep:
        parts.append("wearing " + ", ".join(keep))
    else:
        parts.append("wearing " + DEFAULT_WARDROBE)
    d = clean_direction(direction)
    if d:
        parts.append(d)
    if variant:
        # re-roll: vary the framing so a regeneration lands somewhere new
        poses = ["a candid breath between moments",
                 "her head tilted back, half-smiling",
                 "pulled close, eyes closed, a slow smile",
                 "glancing toward the door as if listening for a knock"]
        parts.append(poses[variant % len(poses)])
    parts.append(ROOM_SETTING)
    parts.append("warm intimate lighting, shallow depth of field, tasteful")
    prompt = ", ".join(p for p in parts if p) + "."
    if lora_tag and lora_tag.strip():
        prompt += " " + lora_tag.strip()  # LoRA tags ride at the very end
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt


def regular_scenario_prompt(defn, girl, variant=0, lora_tag=None):
    """A regular's scenario: HE is in the frame, and the girl he is with is
    in it too - the moment is shared, which is the whole point of a regular.
    Her likeness rides her LoRA tag (if she has one); his face is the
    generator's business. Wardrobe follows worn_keepsake (footwear out)."""
    parts = [
        defn["scenario"]["prompt"],
    ]
    if girl is not None:
        a = girl["appearance"]
        parts.append("with %s, a %d-year-old %s woman" % (
            girl["first"], a["age"], a.get("heritage", "")))
        parts.append("%s %s hair" % (a["hair"], a.get("hair_style", "long" if a["age"] < 50 else "short")))
        if girl.get("lora_tag"):
            parts.append(girl["lora_tag"].strip())  # her tag, at the end of her description
    if variant:
        parts.append("a candid second angle of the same moment")
    parts.append("warm intimate lighting, shallow depth of field, tasteful")
    prompt = ", ".join(p for p in parts if p)
    if lora_tag and lora_tag.strip():
        prompt += " " + lora_tag.strip()
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt


def house_prompt(improvement_names, prestige=1, variant=0):
    """Background prompt for the house interior. The House starts neglected
    and run down; repairs, cleaning and improvements visibly transform it -
    three tiers: run-down, repaired, luxury."""
    names = list(improvement_names or [])
    n = len(names)
    if n == 0:
        base = ("interior photograph of a neglected, run-down house lounge at night, "
                "peeling wallpaper, dust sheets over worn velvet sofas, a single "
                "flickering lamp, cracked parquet floor, faded plum and gold trying "
                "to show through the dust, melancholy charm, unmarked-door "
                "discretion, no people")
        light = "a single flickering lamp"
        moods = ["a flickering lamp casting long shadows",
                 "cool moonlight through dusty tall windows",
                 "candlelight on tarnished gold surfaces"]
    elif n <= 2:
        base = ("interior photograph of a modestly repaired house lounge at night, "
                "cleaned parquet floor, freshly painted plum walls, tidy but worn "
                "velvet sofas, steady warm lamplight, gold accents being restored, "
                "unmarked-door discretion, no people")
        light = "steady warm lamplight"
        moods = ["golden lamplight and deep shadows",
                 "cool moonlight through tall windows",
                 "candlelight on gilded surfaces"]
    else:
        base = ("interior photograph of an exclusive modern luxury house lounge at night, "
                "plush velvet sofas, deep plum and gold color scheme, warm lamplight, "
                "unmarked-door discretion, no people")
        light = "warm lamplight"
        moods = ["golden lamplight and deep shadows",
                 "cool moonlight through tall windows",
                 "candlelight on gilded surfaces"]
        if prestige >= 3:
            base = base.replace("plush velvet sofas",
                                "grand velvet sofas and marble accents")
    if names:
        base += ", featuring " + ", ".join(names)
    if variant:
        base = base.replace(light, moods[variant % len(moods)])
    prompt = base + "."
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt


# Boutique item prompts: every garment is shown on a dressmaker's dummy /
# mannequin so the generator never renders a body, and each category gets an
# unambiguous noun phrase so e.g. "teddy" never becomes a teddy bear.
# The base never says what the garment IS - the category noun phrase carries
# that, so a wrap dress is a dress and never "a piece of lingerie".
ITEM_PROMPT_BASE = (
    "product photograph of a single garment or accessory displayed on "
    "an elegant dressmaker's dummy mannequin, boutique studio lighting, soft "
    "plum-and-gold backdrop, tasteful and elegant, no people, no faces, no body "
    "visible below the garment")

# category -> disambiguating noun phrase appended to the base prompt
ITEM_CATEGORY_PROMPT = {
    "lingerie_set": "a matching lingerie set: a delicate bra and panty",
    "bra_panty": "a bra and panty set, neatly arranged on the dummy",
    "stockings": "a pair of sheer stockings draped over the dummy's legs",
    "garter": "a garter belt with attached stockings on the dummy",
    "bodysuit": "a fitted bodysuit shown on the dummy",
    "teddy": "a lingerie teddy, a one-piece silky nightgarment",
    "bikini": "a two-piece bikini shown on the dummy",
    "robe": "a flowing silk robe draped on the dummy",
    # regular clothing (the outfit-picker categories) - dresses, tops, bottoms
    "evening_dress": "an elegant floor-length evening gown shown on the dummy",
    "cocktail_dress": "a knee-length cocktail dress shown on the dummy",
    "wrap_dress": "a wrap dress, a tied one-piece dress shown on the dummy",
    "silk_blouse": "a silk blouse, a buttoned shirt shown on the dummy",
    "pencil_skirt": "a fitted pencil skirt shown on the dummy",
    "trousers": "a pair of tailored trousers shown on the dummy",
    "sweater": "a knitted sweater shown on the dummy",
    "bodycon_dress": "a bodycon dress, a figure-hugging one-piece dress shown on the dummy",
    "slip_dress": "a slip dress, a delicate thin-strapped dress shown on the dummy",
    "sleeveless_dress": "a sleeveless dress shown on the dummy",
    "tube_top": "a tube top, a strapless fitted top shown on the dummy",
    "corset": "a corset, a structured fitted bodice shown on the dummy",
    "mini_skirt": "a short mini skirt shown on the dummy",
    "hot_pants": "a pair of hot pants, very short fitted shorts shown on the dummy",
    "heels": "a pair of stiletto heels on a display stand",
    "jewelry": "a piece of fine jewelry on a display bust",
    "hair_accessory": "a decorative hair accessory on a display stand",
    "perfume": "an ornate perfume bottle on a display table",
    "boots": "a pair of heeled ankle boots on a display stand",
    "choker": "a choker necklace on a display bust",
    "bracelet": "a bracelet on a display stand",
    "opera_gloves": "a pair of long opera gloves arranged on a display stand",
    # makeup - displayed on the table, never a dummy. The noun phrase leads
    # with the category word so the color/finish detail prepends cleanly
    # ("crimson matte lipstick: a lipstick tube, ...").
    "lipstick": "lipstick: a lipstick tube, cap off, the shade visible on the bullet",
    "blush": "blush: a round blush compact, the pressed powder visible",
    "eyeshadow": "eyeshadow: an open eyeshadow palette, the shades visible",
}

# categories that should NOT use the mannequin base (accessories/objects)
ITEM_NO_DUMMY = {"heels", "boots", "jewelry", "hair_accessory", "perfume",
                 "choker", "bracelet", "opera_gloves",
                 "lipstick", "blush", "eyeshadow"}


def item_revealing_clause(revealing):
    """The degree of exposure a piece earns from its revealing stat
    (v0.7.49, Apollo): the boldest pieces in the store - luxury-tier rolls
    that reach 9, 10, 11 - should LOOK like it. The clause leans hard on the
    garment's own cut and fabric (minimal coverage, daring neckline, sheer
    panels) and never names a body, so the mannequin discipline holds. No
    clause for modest pieces: 'tasteful and elegant' is already the right
    instruction for them."""
    try:
        rev = int(revealing)
    except (TypeError, ValueError):
        return ""
    if rev >= 10:
        return ("an extremely revealing piece: minimal coverage, a daring cut, "
                "sheer panels, strapping, the kind of garment meant to be seen")
    if rev >= 8:
        return ("a very revealing piece: a daring cut, sheer or lace panels, "
                "boldly minimal coverage")
    if rev >= 6:
        return "a revealing piece: a daring cut, delicate lace or sheer detailing"
    return ""


def item_prompt(category, detail=None, variant=0, revealing=None):
    """Square product prompt for one boutique item, shown on a dummy/display.

    `detail` is the item's descriptive words (color / material / style, without
    the category label) so two pieces of the same category do not render
    identically - 'coral velvet' and 'violet mesh' should look different even
    though both are bra & panty sets."""
    noun = ITEM_CATEGORY_PROMPT.get(category, "an elegant garment shown on the dummy")
    # the revealing clause REPLACES the generic elegance line for bold
    # pieces - "tasteful and elegant" and "extremely revealing" in the same
    # prompt fight each other, and the generator splits the difference
    clause = item_revealing_clause(revealing)
    if clause:
        elegant = clause
    else:
        elegant = "tasteful and elegant"
    if category in ITEM_NO_DUMMY:
        base = ("product photograph of " + noun + ", boutique studio lighting, "
                "soft plum-and-gold backdrop, " + elegant + ", no people")
        if detail:
            base = ("product photograph of " + detail + " " + noun +
                    ", boutique studio lighting, soft plum-and-gold backdrop, " +
                    elegant + ", no people")
    else:
        # the dummy base carries its own 'tasteful and elegant' - for bold
        # pieces the revealing clause REPLACES it in place, so the prompt
        # never fights itself
        base = (ITEM_PROMPT_BASE.replace("tasteful and elegant", elegant)
                + ", wearing " + noun)
        if detail:
            base += ", " + detail
    if variant:
        angles = ["seen from a three-quarter angle",
                  "seen straight on",
                  "with soft side lighting",
                  "with a shallow depth of field"]
        base += ", " + angles[variant % len(angles)]
    prompt = base + "."
    if STYLE_SUFFIX and STYLE_SUFFIX.strip():
        prompt += " " + STYLE_SUFFIX.strip()
    return prompt
