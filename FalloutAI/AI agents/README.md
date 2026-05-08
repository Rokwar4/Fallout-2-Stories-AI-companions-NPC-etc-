# Adding new AI companions

The stack has two layers: **SSL scripts** (game) and **Python** (LLM). Vic and Sulik are the reference pattern. A new companion repeats their setup exactly.

---

## File layout (Vic example)

```
FalloutAI/
├── AI agents/
│   ├── AI Vic/
│   │   ├── persona.py          ← personality, prompts, get_system_prompt / build_user_prompt
│   │   ├── vic_card.txt        ← optional card (extra prompt material)
│   │   ├── vic_ctx.json        ← runtime: short_term + diary + diary_checkpoint
│   │   └── vic_diaries.json    ← diary snapshots per save hash (anti–meta-gaming)
│   └── AI Sulik/
│       ├── persona.py
│       ├── sulik_ctx.json
│       └── sulik_diaries.json
├── vic_chat_out.txt             ← Python writes → SSL reads → float_msg over Vic
├── sulik_chat_out.txt
├── vic_inventory.ini            ← SSL writes → Python reads on SHOW_INVENTORY
├── sulik_inventory.ini
└── ai_characters.py

mods/ (game SSL)
├── gl_vic_chat.ssl              ← reads vic_chat_out.txt, shows float_msg
├── gl_sulik_chat.ssl
├── gl_vic_actions.ssl           ← writes inventories for ALL companions (single script)
└── gl_spawn_companions.ssl      ← debug spawn, PgUp
```

---

## Checklist for a new companion

Replace `[name]` with lowercase (e.g. `cassidy`), `[NAME]` with uppercase (`CASSIDY`),
`[Name]` with title case (`Cassidy`).

---

### STEP 0 — Find the companion PID

Use `gl_spawn_companions.ssl`: **PgDn** prints PIDs of critters near the player.
Stand next to the NPC and press PgDn — the log shows `NEAR [Name] PID=XXXXXXX`.

Known PIDs (Fallout 2 RPU):

| Companion | PID      |
|-----------|----------|
| Vic       | 16777278 |
| Sulik     | 16777313 |
| Cassidy   | 16777305 |
| Lenny     | 16777323 |
| Marcus    | 16777377 |
| Myron     | 16777376 |

---

### STEP 1 — SSL: `gl_[name]_chat.ssl`

Copy `mods/gl_vic_chat.ssl` and rename/replace:

- `VIC_CHAT_PATH` → `"FalloutAI\\[name]_chat_out.txt"`
- `VIC_CHAT_TMP`  → `"_[name]_chat_tmp"`
- `PID_VIC`       → `PID_[NAME]` with the new PID value
- `last_vic_msg`  → `last_[name]_msg`
- `read_vic_file` → `read_[name]_file`
- `"Vic: "`       → `"[Name]: "`

Compile:

```bat
.\compile_ssl.bat mods\gl_[name]_chat.ssl
```

---

### STEP 2 — SSL: extend `gl_vic_actions.ssl`

This single script writes inventories for **all** companions.

**At the top of the file add:**

```ssl
#define [NAME]_INVENTORY_INI "FalloutAI\\[name]_inventory.ini"
#define PID_[NAME]           (XXXXXXX)   // ← PID from step 0
```

**Declare the procedure:**

```ssl
procedure write_[name]_inventory;
```

**Inside `if (inv_write_timer >= INV_WRITE_INTERVAL)` add:**

```ssl
call write_[name]_inventory;
```

**Append the procedure:**

```ssl
procedure write_[name]_inventory begin
   _inv_obj := party_member_obj(PID_[NAME]);
   if (_inv_obj == 0) then return;
   _inv_ini := [NAME]_INVENTORY_INI;
   call write_inventory_to_ini;
end
```

Compile:

```bat
.\compile_ssl.bat mods\gl_vic_actions.ssl
```

---

### STEP 3 — SSL: `gl_spawn_companions.ssl` (optional)

Add to `do_spawn`:

```ssl
SPAWN_ONE(PID_[NAME], DIR, "[Name]")   // DIR = 0–5 (direction from player)
```

---

### STEP 4 — Python: `AI agents/AI [Name]/persona.py`

Copy `AI Sulik/persona.py` as a template. Replace:

- `_BASE_SYSTEM_PROMPT` — character, background, speech style
- In `get_system_prompt` — diary header (`=== PERSONAL MEMORY DIARY [NAME] ===` or similar)
- In `build_user_prompt` — replace `"Sulik"` with `"[Name]"` in `action_block` strings

Required functions:

```python
def get_system_prompt(ctx_items=None, diary_items=None) -> str: ...
def build_user_prompt(player_text: str, action: str | None = None, inventory: str = "") -> str: ...
```

---

### STEP 5 — Python: empty data files

```
# AI agents/AI [Name]/[name]_ctx.json
{"short_term": [], "diary": [], "diary_checkpoint": [], "last_activity": null}

# AI agents/AI [Name]/[name]_diaries.json
{}

# FalloutAI/[name]_chat_out.txt
(empty file)
```

---

### STEP 6 — Python: `ai_characters.py`

Mirror the Sulik block everywhere. Order matters.

#### 6.1 — Agent constants (near `SULIK_AGENT_DIR`)

```python
[NAME]_AGENT_DIR = os.path.join(FALLOUT_AI_DIR, 'AI agents', 'AI [Name]')
```

#### 6.2 — Persona loader (after `sulik_persona = ...`)

```python
def _load_[name]_persona():
    path = os.path.join([NAME]_AGENT_DIR, 'persona.py')
    if not os.path.exists(path): return None
    spec = importlib.util.spec_from_file_location("[name]_persona", path)
    if spec is None or spec.loader is None: return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["[name]_persona"] = mod
    spec.loader.exec_module(mod)
    return mod

[name]_persona = _load_[name]_persona()
```

#### 6.3 — File constants (near `SULIK_CHAT_OUT_FILE`)

```python
[NAME]_CHAT_OUT_FILE = os.path.join(GAME_DIR, 'FalloutAI', '[name]_chat_out.txt')
[NAME]_INVENTORY_INI = os.path.join(GAME_DIR, 'FalloutAI', '[name]_inventory.ini')
[NAME]_CTX_FILE      = os.path.join([NAME]_AGENT_DIR, '[name]_ctx.json')
[NAME]_DIARIES_FILE  = os.path.join([NAME]_AGENT_DIR, '[name]_diaries.json')
[NAME]_DIARIES_MAX_SLOTS = 30
[NAME]_MEM_SHORT_MAX     = 20
[NAME]_MEM_COMPRESS_AT   = 20
[NAME]_MEM_COMPRESS_TAKE = 15
[NAME]_DIARY_MAX         = 50
[NAME]_DIARY_CONTEXT_N   = 8
[NAME]_INACTIVITY_SEC    = 60
MAX_[NAME]_CHARS         = 220
```

#### 6.4 — Memory functions (copy Sulik block, rename `sulik` → `[name]`, `Sulik` → `[Name]`)

You need:

- `_load_[name]_diaries()`
- `_save_[name]_diaries()`
- `_update_[name]_diary_snapshot()`
- `_restore_[name]_diary_for_hash()`
- `_load_[name]_memory()`
- `_save_[name]_memory()`
- `_reset_[name]_ctx()`
- `_summarize_[name]_exchanges()`
- `_archive_[name]_short_term()`
- `check_[name]_inactivity()`
- `_update_[name]_context()`
- `read_[name]_inventory()`
- `generate_[name]_reply()`
- `_write_[name]_message()`

#### 6.5 — Router: add the companion name

In `COMPANION_TRIGGERS`:

```python
"[name]": ["[russian nickname]", "[name]"],
```

In `COMPANION_ROSTER`:

```python
"[name]": "[Name] — short description for the LLM router.",
```

#### 6.6 — `poll_vic_chat`: add block (after Sulik)

```python
if target in ("[name]", "all"):
    action = detect_vic_action_intent(player_text)
    inventory = ""
    if action == "SHOW_INVENTORY":
        inventory = read_[name]_inventory()
    reply = generate_[name]_reply(player_text, action=action, inventory=inventory)
    if reply:
        _write_[name]_message(reply)
        print(f"\n💬 Chat: player → [Name]: {player_text}\n   [Name] → player: {reply}\n")
        _update_[name]_context(player_text, reply)
```

#### 6.7 — `check_reset_broadcast_timer`: diary restore on load

After the Sulik restore block, same pattern:

```python
[n]mem = _load_[name]_memory()
[n]_restored = _restore_[name]_diary_for_hash(world_hash, [n]mem.get("diary_checkpoint", []))
[n]mem["diary"]            = [n]_restored
[n]mem["diary_checkpoint"] = list([n]_restored)
[n]mem["short_term"]       = []
[n]mem["last_activity"]    = None
_save_[name]_memory([n]mem)
_update_[name]_diary_snapshot(world_hash, [n]_restored)
```

Also update the print that shows entry counts.

#### 6.8 — `clear_state_on_start`: clear chat file

Add `[NAME]_CHAT_OUT_FILE` to the chat files loop:

```python
for _chat_file in (VIC_CHAT_OUT_FILE, SULIK_CHAT_OUT_FILE, [NAME]_CHAT_OUT_FILE):
```

#### 6.9 — `main()`: inactivity checker

```python
check_[name]_inactivity()
```

---

## Final checklist

- [ ] `mods/gl_[name]_chat.ssl` created and compiled
- [ ] `mods/gl_vic_actions.ssl` extended and compiled
- [ ] `AI agents/AI [Name]/persona.py` created
- [ ] `AI agents/AI [Name]/[name]_ctx.json` created (empty structure)
- [ ] `AI agents/AI [Name]/[name]_diaries.json` created (`{}`)
- [ ] `FalloutAI/[name]_chat_out.txt` created (empty)
- [ ] `ai_characters.py`: agent constants added
- [ ] `ai_characters.py`: persona loader added
- [ ] `ai_characters.py`: all ~14 memory helpers added
- [ ] `ai_characters.py`: `COMPANION_TRIGGERS` updated
- [ ] `ai_characters.py`: `COMPANION_ROSTER` updated
- [ ] `ai_characters.py`: `poll_vic_chat` extended
- [ ] `ai_characters.py`: `check_reset_broadcast_timer` extended
- [ ] `ai_characters.py`: `clear_state_on_start` extended
- [ ] `ai_characters.py`: `main()` extended

---

## Notes

**Why one `gl_vic_actions.ssl` for everyone?**  
Writing inventory needs map context (type 0). One script is easier to maintain.

**Why separate `gl_[name]_chat.ssl` per companion?**  
`float_msg` needs the companion object (`party_member_obj`). Each companion has its own PID and reply file.

**`COMPANION_TRIGGERS` vs `COMPANION_ROSTER`**

- **TRIGGERS** — keywords for instant routing (no LLM, ~0 ms).
- **ROSTER** — descriptions for the LLM router (only when no explicit name).

Both dicts must share the same keys.

**Prompt length rules**  
Do not phrase instructions as “always aim for 200 characters” — models treat that as a target. Prefer: “Length matches question complexity. Short question → one line. Hard max 200 characters.”

**Test spawn**  
`gl_spawn_companions.ssl` (PgUp) spawns companions without their original script (`sid=-1`). They join the party and `float_msg` works, but vanilla AI (combat, follow) is inactive. Enough for routing and chat tests.
