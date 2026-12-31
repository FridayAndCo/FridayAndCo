# ✨ The Gilded Hour

**A brothel management game with a sexy skin — for OpenLumara.**

You inherit a run-down, exclusive, highly secretive house and rebuild it to
its former glory: pay the bills, keep your women paid and happy, match
clients to girls who can deliver, and build relationships of your own.

Like every FridayAndCo game, the work is split in two:

> **The engine is the referee. The LLM is the storyteller.**

---

## ✨ Features

- **A nightly loop that asks for attention.** Plan the night — shop, talk,
  gift, shoot, dismiss — then BEGIN NIGHT, book your girls, and CLOSE THE
  HOUSE to see what the night actually earned you. Weekly bills, prestige
  1-5, and a foreclosure soft-reset keep the pressure honest.
- **14 personality archetypes.** Airhead, intellectual, old soul, tomboy,
  femme fatale, people-pleaser, cynic, dreamer, overachiever, free spirit,
  traditionalist, socialite, skeptic, golden child — each with habits,
  voice, and a trait pool that shapes how she talks and what she wants.
- **Dates that reward reading her.** Three moments per date; her tells are
  real, or they're a lie. Read her tone right and the evening pays; misread
  it and you pay in Spirit and rapport. Archetype bias, stakes, and streak
  photo rewards on top.
- **Gifts with hidden math.** Every woman has a tolerance. Loved gifts land,
  accepted ones half-land, disliked ones sting. Her tier biases what she
  enjoys — and what she'll wear for you.
- **A relationship ladder.** stranger → acquaintance → friend → confidante →
  intimate → devoted. Rungs unlock dates, sessions, and the moments that
  matter.
- **Chara-card import.** Bring your own women into the house; the LIBRARY
  survives a foreclosure.
- **Images, if you want them.** Portraits, the house background that
  transforms as you build, and scene images — all rendered by your own
  Stable Diffusion module. No images? The game keeps its gradient
  placeholders and plays fully.

The game ships **zero explicit content**. It ships scaffolding — persona
sheets, trait matrices, relationship state, scene packets — and your own
local tools provide the content, privately, on your machine.

---

## 🎲 Roots & inspiration

The shape is borrowed from the management sims (DOAX Xtreme's collect-and-
learn loop, Velvet Empire Hotel's ladder) and the warmth of a business sim
with humor, not grim. Every die is rolled by the engine; the LLM only voices
her; your image tool only paints. The result is a house you can actually
run, with women who feel like people.

---

## 🛠 Installing

**The easy way:** in OpenLumara, open **Your Modules** and paste this repo's
address into the bar at the top:

```
https://github.com/FridayAndCo/FridayAndCo/tree/master/modules/gilded_hour
```

Then flip the module's **toggle in the settings** under **Your Modules** to
enable it. That's it — no config file to edit, nothing to copy by hand.

**The manual way** also works: copy this `gilded_hour/` folder into your
OpenLumara `user_modules/` directory, enable it (`user_modules.enabled` in
the config, or the same settings toggle), and restart OpenLumara.

The module is **self-contained** — the game ships inside it. Nothing to
clone, nothing to install separately.

### Settings
- **narrate** *(on by default)* — the LLM's voice for her dialogue: job
  feedback, date moments, conversations, sessions. House-written text when
  off; the game is fully playable either way.
- **llm_api_url / llm_model / llm_api_key** — optional. Leave blank to use
  your OpenLumara instance's own endpoint. Set these only to give her a
  *different* model.
- **image_mode** — `sd_module` *(default)*: images come from your harness
  Stable Diffusion module (its backend — sdcpp, a1111, openai, thenoise — is
  configured there). `off` for gradient placeholders, no image generation.

---

## 🎮 How to play

Open the game from the sidebar tab — one button, full-screen web UI. The
short version of the loop:

1. **PLAN THE NIGHT** — shop the boutique, talk to a girl, gift her
   something she'll love, send her on a shoot, or dismiss who isn't working
   out. You get a limited number of talks per evening — attention is the
   resource.
2. **BEGIN NIGHT** — book your girls against the client pool. Matching is
   the core skill: every client has tastes, and the right match pays.
3. **CLOSE THE HOUSE** — the digest tells you what the night earned, who
   is happy, who is burning out, and what the bills did.

Dates, gifts, and talks build rapport; rapport climbs the ladder; the ladder
unlocks dates, sessions, and the moments that matter. The engine rolls every
die — the LLM only voices her, and your image tool only paints.

---

## 📝 Technical notes

- **Self-contained:** the game is vendored inside this module (`game/`) and
  loads nothing from outside `user_modules/`, per OpenLumara's module rules.
- **Game snapshot:** this is a port of **The Gilded Hour v0.7.61a**.
- **No save-file migration:** a fresh install starts a brand-new game.
  Saves are created under `game/state/` on first play and are never shipped.
- **Language:** Python. The web UI is a single self-contained page.

---

## 🙏 Credits

The Gilded Hour is an original project by **Apollo** (FridayAndCo), ported
to OpenLumara as a module. It's actively played and improved — **feedback
and bug reports are very welcome.** Give it a try and tell me what breaks.
