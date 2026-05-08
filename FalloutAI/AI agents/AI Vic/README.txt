AI agent folder for Vic (Fallout 2).

Files here:
- persona.py       — Vic personality (prompts, card loading). Loaded by ai_characters.py.
- vic_card.txt     — lore / canon snippets (read by persona.py).
- In-game lines: ai_characters.py writes to FalloutAI\vic_chat_out.txt (path must have no spaces or the game may fail to open it). The game reads from there.
- vic_ctx.json     — short-term dialogue memory (ai_characters.py).

Game script that shows Vic’s float messages: source mods\gl_vic_chat.ssl;
compiled gl_vic_chat.int goes in Fallout 2\mods\ for sfall to load.
