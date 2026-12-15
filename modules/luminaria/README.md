# ⚔️ Luminaria SUD

**A deterministic dungeon crawler with LLM narration — for OpenLumara.**

Luminaria SUD is a full text-RPG: descend a procedurally-generated dungeon,
explore a living town, fight turn-based combat, talk to citizens, take quests,
hire a company of companions, and grow more powerful with every descent.

It is built around one idea that sets it apart from every other "AI game":

> **The engine is the referee. The LLM is the storyteller.**

---

## 🎯 The problem this solves

LLM-driven games have a fatal flaw: the model **hallucinates outcomes and
loses track of the details.** It invents items you never picked up, forgets the
NPC you just spoke to, and quietly bends the rules to make the story more
convenient. The world stops being a world and becomes whatever the model felt
like that day.

Luminaria solves this by **splitting the work in two:**

- **The engine is authoritative.** Roughly 95% of the world is deterministic —
  the same seed builds the same world, every die is rolled by code you could
  audit, mod, or argue with, and every outcome is resolved by real rules. The
  engine *cannot* be talked into lying to you. If the prose and the rules ever
  disagree, the rules win.
- **The LLM provides the voice.** A local language model narrates your deeds,
  speaks for the citizens, and — crucially — **translates your free-form words
  into the engine's mechanics.** It can only *describe* and *call* the
  engine's existing rules. It can never invent a new one, bend a die, or cheat.

The result is the best of both: **the reliability of a classic CRPG with the
openness of a real conversation.** You are not choosing between "rigid menu
picking" and "the AI making things up." You get both — the engine keeps the
world honest, and the LLM lets you solve problems in completely creative ways.

**Say what you want to do, not what the menu allows.** Want to drop the
chandelier on the ogre? Bribe the guard with a handful of gems? Talk the
spider to death? Improvise a lockpick out of a spoon and a prayer? The engine
resolves it — and the narrator makes it feel real.

---

## ✨ Features

- **A persistent world that remembers.** A town of **35 citizens**, each with
  their own memory of you, their wares, and their quests. **44 quests.** A
  dungeon of **8 levels**, **55 kinds of monster**, **42 spells**, **13 magic
  items**, and **14 discoveries** waiting off the mapped roads.
- **Procedurally-generated party members.** Hire a company of companions at the
  town barracks — up to your Charisma bonus. Every hireling is **rolled fresh**:
  their own name, appearance, and voice, with a conversational memory of your
  dealings. Seven trades (torch-bearer, shield-bearer, soldier, thief, hauler,
  healer, archer), each with real mechanics. They cost coin twice — an upfront
  fee, then a cut of everything you find — and **they are mortal.** There is no
  revival. You will grow attached. That's the point.
- **Click *or* speak.** Every action is available two ways: click a button in
  the Ultima-style interface, or just type it. The game meets you wherever you
  are.
- **Virtue is your compass.** Your deeds are tallied. Some earn virtue; some
  cost it. The city is watching, even when it forgets.
- **Death is a setback, not an ending.** You will die — it's part of the
  marathon. You lose gear; you keep everything that made you stronger. The world
  persists, the road waits, and the next descent is already yours.
- **Integrated image generation.** Scene art, portraits, and item icons are
  generated on the fly, plugging **directly into the official OpenLumara Stable
  Diffusion module** when present (with an A1111-compatible fallback). No
  images? The game plays perfectly fine without them.
- **Runs on your hardware.** A local LLM for narration, optional local image
  generation. No API keys, no subscriptions, no phone-home. Your saves live on
  your machine.

---

## 🎲 Roots & inspiration

Luminaria's rules and soul come from a combination of:

- **Original Dungeons & Dragons** and **Swords & Wizardry: White Box** — for the
  deterministic, referee-driven, "the rules are the game" feel.
- **Akalabeth and Ultima I–VI** — for the shape of the world, the town-and-
  dungeon loop, the virtue-aligned morality, and the Ultima-style interface.

It's a love letter to the era when a dungeon crawl was a conversation with a
referee who never broke character — except here the referee is code, and the
storyteller is a language model that can't cheat.

---

## 🛠 Installing

**The easy way:** in OpenLumara, open **Your Modules** and paste this repo's
address into the bar at the top:

```
https://github.com/FridayAndCo/FridayAndCo/tree/master/modules/luminaria
```

Then flip the module's **toggle in the settings** under **Your Modules** to
enable it. That's it — no config file to edit, nothing to copy by hand.

**The manual way** also works: copy this `luminaria/` folder into your
OpenLumara `user_modules/` directory, enable it (`user_modules.enabled` in the
config, or the same settings toggle), and restart OpenLumara.

The module is **self-contained** — the game ships inside it. Nothing to clone,
nothing to install separately.

### Settings
- **narrate** *(on by default)* — the LLM narrator's voice. The engine resolves
  outcomes either way; this only adds the prose.
- **llm_api_url / llm_model / llm_api_key** — optional. Leave empty to use your
  OpenLumara instance's own endpoint for narration. Set these only to give the
  narrator a *different* model.
- **image_mode** — `auto` (Stable Diffusion module, else A1111), or `off` for no
  images.
- **image_api_url** — an A1111-compatible server URL for the fallback image tier.

---

## 🎮 How to play

Open the **Luminaria SUD** tab in the sidebar and click **Open Luminaria** to
launch the full game in a new tab — or just ask the AI to play:

> *"play Luminaria"* · *"look around"* · *"go north"* · *"talk to the
> innkeeper"*

You start in the **Temple of Radiance** with 100 gold and a cloth robe.
Everything else — the town, the dungeon, the quests — is yours to find.

**The engine is authoritative.** If you let the AI play for you, it voices the
world but never invents a mechanical result the engine didn't produce. Full
combat and the complete command set are best in the browser tab; the chat tools
cover exploration, social, and shop/quest play.

### Where to go from here
The full player's orientation — the world, the core loop, the panels, your
company, and honest warnings about what will kill you — lives in **MANUAL.md**
(in the game's source repo). Read it; it teaches you how to *think*, not what to
*find*. The joy is in the not-knowing.

---

## 📝 Technical notes

- **Self-contained:** the game is vendored inside this module (`game/`) and
  loads nothing from outside `user_modules/`, per OpenLumara's module rules.
- **Game snapshot:** this is a port of **Luminaria SUD v0.8.7**. The engine and
  content are vendored wholesale so the module works out of the box.
- **No save-file migration:** a fresh install starts a brand-new game. Saves are
  created under `game/state/` on first play and are never shipped.
- **Language:** Python. The web UI is a single self-contained HTML page.

---

## 🙏 Credits

Luminaria SUD is an original project by **Apollo** (FridayAndCo), ported to
OpenLumara as a module. It's actively played and improved — **feedback and bug
reports are very welcome.** Give it a try and tell me what breaks.
