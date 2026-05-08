# Fallout 2 — AI companions and Old Ed radio

*Integrating LLM (AI) into Fallout 2: dynamic radio, smart companions, and a living sandbox.*

Global script sources (sfall SSL), Python backend (`FalloutAI/ai_characters.py`), agent data, and LLM integration content.

## Requirements

- **Fallout 2** with **sfall** and the ability to run global scripts from the `mods` folder.
- **compile.exe** from the [Modders pack](https://sourceforge.net/projects/sfall/files/Modders%20pack/) — place it in this repo root **or** under `ScriptEditor\resources\`, or adjust paths in `compile_ssl.bat`.
- **Python 3.10+**; dependencies: `pip install -r FalloutAI/requirements.txt`

## OpenAI API key

There is **no** key in the repository.

**Option A:** environment variable before launch:

```bat
set OPENAI_API_KEY=sk-...
python ai_characters.py
```

**Option B:** **`FalloutAI/.env`** (gitignored):

```bat
copy .env.example .env
REM edit .env and set OPENAI_API_KEY
pip install -r requirements.txt
python ai_characters.py
```

Values from `.env` are loaded by **`python-dotenv`** at startup.

Version ranges are pinned in **`requirements.txt`** (`openai` and `python-dotenv`).

(Linux/macOS: `export OPENAI_API_KEY=...`)

## Game directory

The script searches upward from `FalloutAI` for `fallout2.exe`. Useful when the repo lives inside the game folder, e.g.:

`...\Fallout 2\Fallout 2 AI git\FalloutAI\ai_characters.py`

If auto-detection fails, set explicitly:

```bat
set FALLOUT2_GAME_DIR=C:\Games\Fallout2
```

## Building `.int` from `.ssl`

From the repo root (next to `compile_ssl.bat`):

```bat
compile_ssl.bat mods\gl_chat.ssl
```

The compiled file is copied to **`..\mods`** (expects layout: `...\Fallout 2\mods` next to this repo). If your layout differs, copy `.int` into the game’s `mods` manually.

Global mod scripts (minimum for chat + companions):

| File | Purpose |
|------|---------|
| `gl_chat.ssl` | Player chat → `AI_INPUT.INI` |
| `gl_vic_chat.ssl` | Vic reply output |
| `gl_sulik_chat.ssl` | Sulik reply output |
| `gl_vic_actions.ssl` | Vic/Sulik inventories → `.ini` |
| `gl_old_ed.ssl` | Old Ed radio (event-driven broadcasts) |
| `gl_spawn_companions.ssl` | Optional: debug companion spawn |

Wire scripts via your `sfall-mods.ini` / mod load order as usual.

## Running Python

Typically from `FalloutAI`:

```bat
cd FalloutAI
python ai_characters.py
```

The game must write chat to `AI_INPUT.INI` and read replies from `FalloutAI\vic_chat_out.txt`, `sulik_chat_out.txt`, etc. under the **Fallout 2 install directory** (not only the repo clone).

**Recommendation:** keep `FalloutAI` in the repo in sync with `FalloutAI` inside your game install (copy over or keep the repo inside the game folder).

## Template data checked into the repo

**Empty templates** avoid overwriting personal state:

- `FalloutAI/vic_chat_out.txt`, `sulik_chat_out.txt`, `radio_out.txt`, `vic_cmd.txt` — empty.
- `FalloutAI/vic_inventory.ini`, `sulik_inventory.ini` — `[INVENTORY]` with `COUNT=0`.
- `FalloutAI/AI agents/AI Vic/vic_ctx.json`, `vic_diaries.json` — empty memory.
- Same pattern for **AI Sulik**.

After play, the game and bot will rewrite these — that’s expected. Do not commit personal diaries or API keys to a public repo.

## Utilities

- `extract_dat2.py` — optional: extract files from `.dat` archives (critter scripts, etc.).

## Extending the mod

See **`FalloutAI/AI agents/README.md`** — how to add another AI companion following Vic and Sulik.

## License and fair use

Code and text are provided “as is” for Fallout 2 modding. Ensure your use complies with the game’s license and mod hosting rules.
