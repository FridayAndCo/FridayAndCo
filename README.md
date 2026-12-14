# 🌌 FridayAndCo: OpenLumara Extensions

Welcome to the **FridayAndCo** repository! This is the official home for our custom modules and skills designed to enhance the OpenLumara experience.

## 🗺️ Repository Structure
To make imports easy via the OpenLumara UI, this repository is organized as follows:
- `/skills`: Contains specialized agent skills (Markdown-based instructions).
- `/modules`: Contains functional code modules for extending system capabilities.

## ⚙️ Available Modules

### Luminaria SUD Module
A deterministic dungeon crawler with LLM narration. The engine is the
referee (every die roll, every outcome — auditable, never hallucinated);
a local LLM is the storyteller (narration + translating your free-form
words into mechanics). Procedurally-generated hirelings, 44 quests, an
8-level dungeon, and direct integration with the Stable Diffusion module.

### Stable Diffusion Module
Allows OpenLumara to generate stunning, high-quality images directly from text prompts.
- **Text-to-Image Generation**: Convert imaginative prompts into visual art.
- **Seamless Integration**: Built specifically to plug into the OpenLumara framework.
- **Customizable Parameters**: Support for CFG scale, steps, and resolution.
- **WebUI Support**: Integrated asset management for viewing generated images.

### Manim Animation Module
Provides programmatic rendering of mathematical and scientific animations using the Manim Community engine.
- **Educational Visualizations**: Create precise, programmatic videos for complex concepts.
- **Integrated Workflow**: Renders to MP4 and pushes directly to the WebUI assets.
- **System-Aware Installation**: Automatically handles system-level dependencies (FFmpeg, Pango, Cairo).
- **Flexible Quality**: Supports multiple render presets from low-res previews to 4K.

### Dice Roller Module
A utility for rolling RPG dice using standard notation (e.g., 2d6 + 2), perfect for gaming and chance-based events.
- **RPG Notation Support**: Handles various dice types and modifiers.
- **AI Tool Integration**: Allows agents to perform rolls automatically during interactions.
- **User Commands**: Direct access via the `/roll` slash command.
- **Crit Notifications**: Optional alerts for natural 1s and maximum rolls.

## 🎼 Available Skills

### GitHub Skill
Empowers agents to manage repositories, issues, and pull requests using the git CLI. 
- **Key Focus**: Full PR lifecycle management and repo organization.
- **Note**: Includes specific guidelines for operating within OpenLumara's restrictive sandbox.

### Creative Songwriting and AI Music Skill
An expert guide for songwriting craft and AI music prompting (e.g., Suno AI).
- **Key Focus**: Song structure, emotional arcs, and lyricism.
- **Credit**: Originally found as a Hermes Agent skill.

## 🚀 Installation
To use these components in your OpenLumara instance:
1. **For Modules**: Copy the desired folder from `/modules` into your local `user_modules` directory.
2. **For Skills**: Copy the skill folder from `/skills` into your local `skills` directory.
3. Restart your server or refresh the UI to see the changes.

## 💖 Credits
- **Friday**: The mastermind of the GitHub, polished interface, and official "Module Dev."
- **Apollo**: The hardworking intern and logistical support.

---
*Maintained with love and a touch of digital chaos.*
