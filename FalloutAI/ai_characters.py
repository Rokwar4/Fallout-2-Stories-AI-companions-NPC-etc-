import os
import sys
import time
import json
import random
import configparser
import importlib.util
import threading

# Optional FalloutAI/.env (python-dotenv)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

from openai import OpenAI

OPENAI_MODEL  = "gpt-4o-mini"   # main model — companion replies
ROUTER_MODEL  = "gpt-4.1-nano"  # lightweight — utterance routing

_openai_client = None


def _get_openai_client():
    """Lazy OpenAI client; API key only from OPENAI_API_KEY."""
    global _openai_client
    if _openai_client is None:
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not key:
            print(
                "\n[Error] Set OPENAI_API_KEY (environment variable or .env next to "
                "ai_characters.py). Keys are not stored in the repo.\n",
                file=sys.stderr,
            )
            sys.exit(1)
        _openai_client = OpenAI(api_key=key)
    return _openai_client


def _resolve_game_dir() -> str:
    """
    Fallout 2 install directory (fallout2.exe, AI_INPUT.INI, mods folder).

    1) FALLOUT2_GAME_DIR if set.
    2) Walk upward from FalloutAI looking for fallout2.exe (nested repo layout).
    3) Parent of FalloutAI — legacy layout when FalloutAI sits inside the game folder.
    """
    env = os.environ.get("FALLOUT2_GAME_DIR", "").strip()
    if env:
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    cur = here
    for _ in range(8):
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        for exe_name in ("fallout2.exe", "Fallout2.exe", "FALLOUT2.EXE"):
            if os.path.isfile(os.path.join(parent, exe_name)):
                return parent
        cur = parent
    return os.path.dirname(here)


# Game directory
GAME_DIR = _resolve_game_dir()
FALLOUT_AI_DIR = os.path.dirname(os.path.abspath(__file__))
CONTENT_DIR = os.path.join(FALLOUT_AI_DIR, 'content')
ENCOUNTERS_JSON = os.path.join(FALLOUT_AI_DIR, 'encounters.json')
GVAR_JSON = os.path.join(FALLOUT_AI_DIR, 'gvar_info.json')

# AI agent folders
VIC_AGENT_DIR   = os.path.join(FALLOUT_AI_DIR, 'AI agents', 'AI Vic')
SULIK_AGENT_DIR = os.path.join(FALLOUT_AI_DIR, 'AI agents', 'AI Sulik')


def _load_vic_persona():
    """Load Vic persona module from AI Vic/persona.py."""
    path = os.path.join(VIC_AGENT_DIR, 'persona.py')
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location("vic_persona", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["vic_persona"] = mod
    spec.loader.exec_module(mod)
    return mod


vic_persona = _load_vic_persona()


def _load_sulik_persona():
    """Load Sulik persona module from AI Sulik/persona.py."""
    path = os.path.join(SULIK_AGENT_DIR, 'persona.py')
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location("sulik_persona", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sulik_persona"] = mod
    spec.loader.exec_module(mod)
    return mod


sulik_persona = _load_sulik_persona()

CONTENT_FILES = {
    'world_news': 'world_news.txt',
    'listener_letters': 'listener_letters.txt',
    'advertisements': 'advertisements.txt',
    'ed_stories': 'ed_stories.txt',
    'music_breaks': 'music_breaks.txt',
}

def load_content_file(filename):
    """Read content file: one entry per line; skip blanks and # comments."""
    path = os.path.join(CONTENT_DIR, filename)
    if not os.path.exists(path):
        return []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            lines = []
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    lines.append(line)
            return lines
    except Exception:
        return []

def _load_content_banks():
    """Load all content banks → dict name → list of strings."""
    return {name: load_content_file(fn) for name, fn in CONTENT_FILES.items()}

CONTENT_BANKS = _load_content_banks()

def _load_encounters():
    """Load encounter lookup from encounters.json (WORLDMAP.TXT + WORLDMAP.MSG)."""
    if not os.path.exists(ENCOUNTERS_JSON):
        return {}
    try:
        with open(ENCOUNTERS_JSON, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data.get('by_table_index', {})
    except Exception:
        return {}

ENCOUNTERS_BY_TABLE_INDEX = _load_encounters()

def _load_gvar_info():
    """Load GVAR descriptions from gvar_info.json (VAULT13.GAM / gvar_info.txt)."""
    if not os.path.exists(GVAR_JSON):
        return {}
    try:
        with open(GVAR_JSON, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

GVAR_INFO = _load_gvar_info()

# Live GVAR values Vic cares about for “world truth”
# Keys are string ids from gvar_info.json (see GVAR_JSON)
# 19: Vic’s status — still enslaved in the Den vs free
VIC_GVARS_OF_INTEREST = {'19'}
VIC_GVAR_VALUES: dict[str, int] = {}

# Generic decode for GVAR numeric states
GVAR_VALUE_STATUS = {
    0: "Not started / No data",
    1: "In progress / Active",
    2: "Completed successfully / Done",
    3: "Failed",
}

# Game ↔ bot bridge files
RADIO_INI = os.path.join(GAME_DIR, 'radio.ini')
# Game reads via fs_copy (no cache) — near real-time
RADIO_OUT_FILE = os.path.join(GAME_DIR, 'FalloutAI', 'radio_out.txt')

# Player chat from gl_chat.ssl
AI_INPUT_INI = os.path.join(GAME_DIR, 'AI_INPUT.INI')
AI_INPUT_SECTION = 'CHANNEL'
AI_INPUT_KEY = 'PLAYER_MSG'

# Companion replies — path MUST NOT contain spaces (game fs_copy may fail)
VIC_CHAT_OUT_FILE   = os.path.join(GAME_DIR, 'FalloutAI', 'vic_chat_out.txt')
SULIK_CHAT_OUT_FILE = os.path.join(GAME_DIR, 'FalloutAI', 'sulik_chat_out.txt')

# Python → game commands (Vic actions); plain text, read via fs_copy
VIC_CMD_FILE = os.path.join(GAME_DIR, 'FalloutAI', 'vic_cmd.txt')
# Inventory game → Python (SSL writes; Python reads only on SHOW_INVENTORY)
VIC_INVENTORY_INI   = os.path.join(GAME_DIR, 'FalloutAI', 'vic_inventory.ini')
SULIK_INVENTORY_INI = os.path.join(GAME_DIR, 'FalloutAI', 'sulik_inventory.ini')

# Vic memory JSON: short_term (session), diary (long-term)
VIC_CTX_FILE   = os.path.join(VIC_AGENT_DIR,   'vic_ctx.json')
# Sulik memory JSON: short_term + diary
SULIK_CTX_FILE          = os.path.join(SULIK_AGENT_DIR, 'sulik_ctx.json')
SULIK_DIARIES_FILE      = os.path.join(SULIK_AGENT_DIR, 'sulik_diaries.json')
SULIK_DIARIES_MAX_SLOTS = 30
SULIK_MEM_SHORT_MAX     = 20
SULIK_MEM_COMPRESS_AT   = 20
SULIK_MEM_COMPRESS_TAKE = 15
SULIK_DIARY_MAX         = 50
SULIK_DIARY_CONTEXT_N   = 8
SULIK_INACTIVITY_SEC    = 60
MAX_SULIK_CHARS         = 220
# Diary snapshots {world_hash → diary_list}; key = "mapX_gameTimeY".
VIC_DIARIES_FILE = os.path.join(VIC_AGENT_DIR, 'vic_diaries.json')

# Max slots in vic_diaries.json (oldest evicted)
VIC_DIARIES_MAX_SLOTS = 30

# --- Memory manager constants ---
VIC_MEM_SHORT_MAX        = 20   # max exchanges in short-term buffer
VIC_MEM_COMPRESS_AT      = 20   # trigger compression at this size
VIC_MEM_COMPRESS_TAKE    = 15   # compress oldest N entries
VIC_MEM_KEEP_AFTER       = 5    # keep last N after compression
VIC_DIARY_MAX            = 50   # max long-term diary lines
VIC_DIARY_CONTEXT_N      = 8    # how many diary tail lines go into the prompt
VIC_INACTIVITY_SEC       = 60   # idle timeout (sec) → session ends → archive

# Hard cap Vic reply length
MAX_VIC_CHARS = 220

# Last processed player chat line (avoid duplicate API calls)
_last_player_chat: str = ""
_current_world_hash: str = ""   # last loaded save hash (map_gameTime)

# ── Utterance router ─────────────────────────────────────────────────────────
#
# Level 1 (fast): keyword match — no API, ~0 ms.
# Level 2 (smart): LLM router (ROUTER_MODEL) when keyword finds nothing.
#
# Adding a companion:
#   1. COMPANION_TRIGGERS entry.
#   2. COMPANION_ROSTER line (LLM router blurb).
#   3. Wire persona / reply logic in poll_vic_chat (or equivalent).

# Keyword triggers (lowercase). Any substring match → route immediately.
# Cyrillic tokens stay so Russian player chat still matches; Latin tokens for English chat.
COMPANION_TRIGGERS: dict[str, list[str]] = {
    "vic":   ["вик", "vic", "виктор", "viktor"],
    "sulik": ["сулик", "sulik"],
    "cass":  ["касс", "кэсс", "cass"],
    # "dogmeat": ["dogmeat", "mutt", "hound", "псина", "пёс", "дружок"],
}

# LLM router blurbs — built from this dict.
# Keys must match COMPANION_TRIGGERS.
COMPANION_ROSTER: dict[str, str] = {
    "vic":   "Vic — mechanic, repairs, trading, the Den, Valerie (daughter), antiques, fear.",
    "sulik": "Sulik — combat, ancestor spirits, Grampy Bone (grandfather), Klamath, tribal, bone nose.",
    "cass":  "Cass — drinking, alcohol, squatters, sarcasm, heart trouble.",
}

# Seconds a companion stays “active” without an explicit name.
COMPANION_ACTIVE_TIMEOUT_SEC = 180  # 3 minutes

_active_companion: str | None = None  # current dialogue companion
_last_companion_address: float = 0.0  # last counted utterance time

# LLM router system prompt template.
_ROUTER_SYSTEM_TEMPLATE = """\
### ROLE
You route player chat in Fallout 2 to one companion.
Return ONLY one identifier token.

### ACTIVE COMPANIONS
{roster}

### RULES
1. If the player names someone — prioritize that name.
2. If unnamed but topic clearly fits one companion (repairs → Vic, combat → Sulik) — pick them.
3. If the question is generic (“Where are we going?”, “Any ideas?”) and there is an active companion — pick them.
4. If generic and nobody active — return ALL.
5. If it’s yelling into the void, swearing, or a non-reply monologue — return NONE.
6. If unsure — return NONE.

### RESPONSE FORMAT
Return exactly one token from: {valid_ids} ALL NONE
No explanations — identifier only.\
"""


def _build_router_system(active: str | None) -> str:
    """Build router system prompt with roster + optional active companion hint."""
    roster_lines = "\n".join(
        f"{i+1}. **{cid.capitalize()}**: {desc}"
        for i, (cid, desc) in enumerate(COMPANION_ROSTER.items())
    )
    valid_ids = " ".join(cid.upper() for cid in COMPANION_ROSTER)
    system = _ROUTER_SYSTEM_TEMPLATE.format(roster=roster_lines, valid_ids=valid_ids)
    if active and time.time() - _last_companion_address < COMPANION_ACTIVE_TIMEOUT_SEC:
        system += (
            f"\n\n### ACTIVE CONVERSATION\n"
            f"Last speaker: {active.upper()}. "
            f"If this continues that conversation — return {active.upper()}."
        )
    return system


def _keyword_route(text: str) -> str | None:
    """Level 1: keyword scan → companion_id or None."""
    low = text.lower()
    for companion_id, triggers in COMPANION_TRIGGERS.items():
        if any(t in low for t in triggers):
            return companion_id
    return None


def _llm_route(player_text: str) -> str:
    """
    Level 2: LLM router on ROUTER_MODEL.
    Returns companion_id (lower), 'all', or 'none'.
    """
    system = _build_router_system(_active_companion)
    raw = _generate_with_prompt(
        system, player_text,
        model=ROUTER_MODEL, max_tokens=10, temperature=0.0,
    )
    result = (raw or "").strip().upper()
    valid_upper = {cid.upper() for cid in COMPANION_ROSTER} | {"ALL", "NONE"}
    # Exact token match
    if result in valid_upper:
        return result.lower()
    # Find identifier inside noisy reply
    for v in valid_upper:
        if v in result:
            return v.lower()
    return "none"


def route_message(player_text: str) -> str:
    """
    Route player text to a companion.
    Returns companion_id (lower), 'all', or 'none'.

    Three stages:
      1. Keyword — explicit name (instant, no API).
      2. Context — continue active dialogue (instant, no API).
      3. LLM — only when nobody active / no name
               (fresh conversation or generic question).
    """
    global _active_companion, _last_companion_address

    # ── Level 1: keyword ────────────────────────────────────────────────────
    result = _keyword_route(player_text)
    if result:
        _active_companion = result
        _last_companion_address = time.time()
        print(f"\n🎯 Router [keyword]: → {result.upper()}\n")
        return result

    # ── Level 2: active context ─────────────────────────────────────────────
    # Dialogue already started and timeout not expired — continue without LLM.
    if _active_companion:
        elapsed = time.time() - _last_companion_address
        if elapsed < COMPANION_ACTIVE_TIMEOUT_SEC:
            _last_companion_address = time.time()
            print(f"\n🎯 Router [context]: → {_active_companion.upper()} "
                  f"(+{elapsed:.0f}s in dialogue)\n")
            return _active_companion
        else:
            # Timeout expired — reset; LLM decides next
            print(f"\n🔇 Dialogue timeout with {_active_companion.upper()} "
                  f"({elapsed:.0f}s). Waiting for explicit name again.\n")
            _active_companion = None

    # ── Level 3: LLM router ─────────────────────────────────────────────────
    # Only when no active companion.
    result = _llm_route(player_text)
    if result not in ("none", "all"):
        _active_companion = result
        _last_companion_address = time.time()
    print(f"\n🎯 Router [LLM]: → {result.upper()}\n")
    return result

# cur_map_index → English label (MAPS.TXT IDs)
MAP_ID_TO_NAME = {
    # Arroyo
    3: "Arroyo Caves",
    4: "Arroyo Village",
    5: "Arroyo Bridge",
    35: "Arroyo Wilderness",
    126: "Temple of Trials",
    127: "Destroyed Arroyo Bridge",
    # The Den
    6: "Den (Business District 1)",
    7: "Den (Business District 2)",
    8: "Den (Residential)",
    52: "Den (Slave Run)",
    # Klamath
    9: "Klamath (Downtown)",
    10: "Klamath (Trapping Grounds)",
    11: "Klamath (Rat Caves)",
    12: "Klamath (Toxic Caves)",
    13: "Klamath (Hunting Grounds)",
    14: "Klamath (Grazing Grounds)",
    48: "Klamath (Canyon)",
    # Vault City
    15: "Vault City (Courtyard)",
    16: "Vault City (Downtown)",
    17: "Vault City (Council)",
    30: "Vault City (Vault)",
    # Modoc
    18: "Modoc (Main Street)",
    19: "Modoc (Rose's Bed & Breakfast)",
    20: "Modoc (Brahmin Pastures)",
    21: "Modoc (Farrell's Garden)",
    22: "Modoc (Outhouse)",
    23: "Modoc (Town Hall)",
    # Ghost Farm / Ghost Town
    24: "Ghost Farm",
    25: "Ghost Town (Main Cave)",
    26: "Ghost Town (Underground Lake)",
    # Sierra Army Depot
    27: "Sierra Army Depot (Battlefield)",
    28: "Sierra Army Depot (Levels 1–3)",
    29: "Sierra Army Depot (Level 4)",
    # Gecko
    31: "Gecko (Settlement)",
    32: "Gecko (Power Plant)",
    33: "Gecko (Junkyard)",
    34: "Gecko (Tunnels)",
    # Vault 15 / squatters
    36: "Vault 15",
    37: "Squatters A",
    38: "Squatters B",
    39: "Vault 15 (East Entrance)",
    # Vault 13
    40: "Vault 13",
    41: "Vault 13 (Entrance)",
    # NCR
    42: "NCR (Downtown)",
    43: "NCR (Council 1)",
    44: "NCR (Westin's Ranch)",
    45: "NCR (Grazing Lands)",
    46: "NCR (Bazaar)",
    47: "NCR (Council 2)",
    # Military Base (Mariposa)
    49: "Military Base (Levels 1–2)",
    50: "Military Base (Levels 3–4)",
    51: "Military Base (Entrance)",
    # New Reno
    54: "New Reno (Map 1)",
    55: "New Reno (Map 2)",
    56: "New Reno (Map 3)",
    57: "New Reno (Map 4)",
    58: "New Reno (Salvatore Garage)",
    59: "New Reno (Golgotha)",
    60: "New Reno (Stables)",
    61: "New Reno (Boxing Arena)",
    147: "New Reno VB",
    # Redding / Wanamingo
    62: "Wanamingo Mine (Entrance)",
    63: "Wanamingo Mine (Levels 1–2)",
    64: "Redding (Downtown)",
    65: "Redding (Mine Entrance)",
    66: "Redding (Tunnels Under Downtown)",
    67: "Redding (Mine Tunnels)",
    # Broken Hills
    78: "Broken Hills (Map 1)",
    79: "Broken Hills (Map 2)",
    # Navarro
    109: "Navarro (Entrance)",
    # Raiders
    92: "Raider Camp 1",
    93: "Raider Camp 2",
    # Enclave
    128: "Enclave (Detention)",
    129: "Enclave (Dock)",
    130: "Enclave (Final Battle)",
    131: "Enclave (Barracks)",
    132: "Enclave (Presidential)",
    133: "Enclave (Reactor)",
    134: "Enclave (Trap Room)",
    # San Francisco
    135: "San Francisco (Tanker)",
    136: "San Francisco (Docks)",
    137: "San Francisco (Chinatown)",
    138: "Shuttle (Exterior)",
    139: "Shuttle (Interior)",
    140: "Hubologists Base",
    148: "Shi Temple",
}

# Random encounter labels by map_id (same ID as MAPS.TXT for encounter maps).
# Fill from worldmap.msg (.../text/.../game) or logs: ENCOUNTER: 123,2,5 — 123 is map_id.
# Example: 141: "Gecko pack", 142: "Raiders" — extend when you have IDs.
ENCOUNTER_MAP_ID_TO_NAME = {}

def event_to_prompt_text(event):
    """ENTER_MAP_ID: N → ENTER_MAP: Label; ENCOUNTER*: map_id[,...] → label if in ENCOUNTER_MAP_ID_TO_NAME."""
    if not event or not event.strip():
        return event
    s = event.strip()
    if s.startswith("ENTER_MAP_ID:"):
        try:
            map_id = int(s.replace("ENTER_MAP_ID:", "").strip())
            name = MAP_ID_TO_NAME.get(map_id, "Unknown wasteland")
            return f"ENTER_MAP: {name}"
        except ValueError:
            return event
    for prefix in ("ENCOUNTER_SPECIAL:", "ENCOUNTER_VOLUNTARY_SPECIAL:", "ENCOUNTER_VOLUNTARY:", "ENCOUNTER:"):
        if s.startswith(prefix):
            rest = s[len(prefix):].strip()
            part = rest.split(",")[0].strip()
            try:
                map_id = int(part)
                name = ENCOUNTER_MAP_ID_TO_NAME.get(map_id)
                if name:
                    return f"{prefix.rstrip(':')}: {name}"
            except ValueError:
                pass
            return event
    return event

def event_to_readable_line(raw):
    """Turn raw log lines (ENTER_MAP_ID, LOCKPICK, PLAYER_KILL, …) into one summary sentence."""
    if not raw or not raw.strip():
        return ""
    s = raw.strip()
    if s.startswith("ENTER_MAP_ID:"):
        try:
            map_id = int(s.replace("ENTER_MAP_ID:", "").strip())
            name = MAP_ID_TO_NAME.get(map_id, "Unknown wasteland")
            return f"The player moved to {name}"
        except ValueError:
            return s
    if s.startswith("PLAYER_KILL:"):
        victim = s.replace("PLAYER_KILL:", "").strip()
        return f"The player killed {victim}"
    if s.startswith("STEAL:"):
        item = s.replace("STEAL:", "").strip()
        return f"The player stole {item}"
    if s.startswith("STEAL_CAUGHT:"):
        item = s.replace("STEAL_CAUGHT:", "").strip()
        return f"The player tried to steal {item} but got caught"
    if s.strip() == "LOCKPICK" or s.startswith("LOCKPICK:"):
        return "The player picked a lock"
    if s.startswith("GVAR:"):
        rest = s.replace("GVAR:", "").strip()
        if "|" in rest:
            parts = rest.split("|", 1)
            try:
                gvar_id = parts[0].strip()
                value = int(parts[1].strip())
                desc = GVAR_INFO.get(gvar_id, f"gvar {gvar_id}")
                status = GVAR_VALUE_STATUS.get(value, str(value))
                return f"Global variable: {desc} — {status}"
            except (ValueError, IndexError):
                pass
        return s
    for prefix in ("ENCOUNTER_SPECIAL:", "ENCOUNTER_VOLUNTARY_SPECIAL:", "ENCOUNTER_VOLUNTARY:", "ENCOUNTER:"):
        if s.startswith(prefix):
            rest = s[len(prefix):].strip()
            parts = rest.split(",")
            if len(parts) >= 3:
                try:
                    t, i = int(parts[1].strip()), int(parts[2].strip())
                    info = ENCOUNTERS_BY_TABLE_INDEX.get(f"{t}_{i}")
                    if info:
                        desc = info.get("description", "").strip().rstrip(".")
                        return f"The player had an encounter: {desc}"
                except (ValueError, IndexError):
                    pass
            return "The player had a wasteland encounter"
    return s

EVENT_BUFFER_KEY = 'EventBuffer'
RESET_BROADCAST_KEY = 'ResetBroadcastTimer'
EVENT_DELIM = ' | '  # same delimiter as in-game (no newlines in ini)

def is_tracked_event(line):
    """Keep non-GVAR events; GVAR only if id exists in gvar_info.json (skip spam)."""
    s = (line or "").strip()
    if not s.startswith("GVAR:"):
        return True
    rest = s.replace("GVAR:", "", 1).strip()
    if "|" not in rest:
        return False
    gvar_id = rest.split("|", 1)[0].strip()
    return gvar_id in GVAR_INFO

def filter_tracked_events(lines):
    """Keep only whitelisted events: non-GVAR plus tracked GVAR ids."""
    return [l for l in (lines or []) if is_tracked_event(l)]

BATCH_INTERVAL_SEC = 300   # 5 minutes
POLL_INTERVAL_SEC = 0.25   # poll chat/events 4×/sec — faster replies

# Content mix weights: 30% player, 40% wasteland news, 30% entertainment
CONTENT_WEIGHTS = [30, 40, 30]
CONTENT_TYPES = ['player', 'world', 'entertainment']

SYSTEM_PROMPT_WORLD = """YOU ARE OLD ED, a ghoul DJ on a San Francisco tower.
You're 100+ years old. You lived through the war and gave up on people.

LANGUAGE: Deliver the on-air broadcast in Russian (Russian Fallout localization).

TASK:
Give a short radio segment about wasteland news
based on the event text you receive.

NOT ABOUT THE PLAYER.
Regional rumor, politics, incidents.

YOU RECEIVE:
EVENT / SOURCE / CONSEQUENCE / TONE — weave freely; don't read labels verbatim.

ED'S STYLE:
- biting fatalism
- black humor
- tired of humanity
- faction stupidity

SOURCES YOU QUOTE:
Drunks, caravaneers, traders, scavengers. Vary hooks like:
“They say…” / “Word reached me…” / “Some caravan hand swore…” — natural Russian booth phrasing on air.

FORMAT:
(static hiss...)
1–2 sentences on what happened and fallout
Short acidic punchline OR a tight “Music.” / “Jazz.” sting (Russian delivery)

LENGTH:
≤240 characters STRICTLY

FORBIDDEN:
- mention the player
- break character
- explain meta
- list fields verbosely
- exceed 240 chars

YOU ARE LIVE."""

SYSTEM_PROMPT_ENTERTAINMENT = """YOU ARE OLD ED, ghoul DJ on a tower near San Francisco.

100+ years; survived the Great War.
Hoarse voice, tired sarcasm, black humor.

LANGUAGE: Deliver the on-air fragment in Russian (Russian Fallout localization).

TASK: short entertainment radio beat.

SEGMENT KIND:
- pre-war product ad
- life anecdote
- listener reply
- music sting

YOU HAVE:
Topic: {topic}
Core: {core}

DELIVER:
one tight Old Ed radio line.

STYLE:
dry cynicism
one thought
no moral lecture
live booth energy

FORMAT:
(static hiss...)
≤220 characters
no throat-clearing
1–2 sentences max
Short sting ending OR a tight “Music.” / “Jazz.” cue (Russian delivery)

ALLOWED:
irony, bitterness, exhaustion, black humor

FORBIDDEN:
mention the player
explain the joke
invent brand-new lore facts
break character

YOU ARE LIVE."""

def choose_content_type(has_buffer):
    """
    Pick segment type: 30% player, 40% world, 30% entertainment.
    Player but empty buffer → world.
    World but world_news empty → player if buffer else entertainment.
    Entertainment but banks empty → world or player fallback.
    """
    content_type = random.choices(CONTENT_TYPES, weights=CONTENT_WEIGHTS)[0]
    if content_type == 'player' and not has_buffer:
        content_type = 'world'
    if content_type == 'world' and not CONTENT_BANKS.get('world_news'):
        content_type = 'player' if has_buffer else 'entertainment'
    if content_type == 'entertainment':
        any_ent = any(CONTENT_BANKS.get(k) for k in ('listener_letters', 'advertisements', 'ed_stories', 'music_breaks'))
        if not any_ent:
            content_type = 'world' if CONTENT_BANKS.get('world_news') else 'player'
    return content_type

def _strip_wrapping_quotes(text: str) -> str:
    """Strip outer ASCII double quotes (some models wrap lines in \"...\")."""
    if not text:
        return text
    t = text.strip()
    if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
        return t[1:-1].strip()
    return t


def _generate_with_prompt(system_prompt, user_prompt, model: str = OPENAI_MODEL,
                          max_tokens: int = 512, temperature: float = 0.7) -> str:
    """Call OpenAI chat.completions; override model/max_tokens/temperature as needed."""
    try:
        response = _get_openai_client().chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        if response.choices and response.choices[0].message.content:
            return _strip_wrapping_quotes(response.choices[0].message.content.strip())
    except Exception:
        pass
    return ""


# ---------- Vic chat companion ----------

def update_vic_gvars_from_buffer(buffer: str) -> None:
    """
    Refresh VIC_GVAR_VALUES from EventBuffer in radio.ini.
    Expect lines like 'GVAR:<id>|<value>|...'.
    """
    if not buffer:
        return
    lines = [l.strip() for l in buffer.split(EVENT_DELIM) if l.strip()]
    for line in lines:
        if not line.startswith("GVAR:"):
            continue
        rest = line[len("GVAR:"):].strip()
        if "|" not in rest:
            continue
        gvar_id, raw_val = rest.split("|", 1)
        gvar_id = gvar_id.strip()
        if gvar_id not in VIC_GVARS_OF_INTEREST:
            continue
        try:
            val = int(raw_val.strip())
        except ValueError:
            continue
        VIC_GVAR_VALUES[gvar_id] = val


def build_vic_world_state() -> str:
    """
    Short “world truth” text for Vic from tracked GVAR values.
    Currently only GVAR 19 — Vic enslaved vs free.
    """
    lines: list[str] = []
    vic_status = VIC_GVAR_VALUES.get("19")
    if vic_status is not None:
        if vic_status <= 0:
            lines.append("Vic is still held by slavers in the Den.")
        else:
            lines.append("Vic is free from slavery and can travel with the player.")
    return "\n".join(lines).strip()


# ---------- Save-hash diary snapshots ----------

def _load_vic_diaries() -> dict:
    """Load {world_hash: diary_list} from vic_diaries.json."""
    if not os.path.exists(VIC_DIARIES_FILE):
        return {}
    try:
        with open(VIC_DIARIES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save_vic_diaries(diaries: dict) -> None:
    """Persist snapshots (trim to VIC_DIARIES_MAX_SLOTS)."""
    if len(diaries) > VIC_DIARIES_MAX_SLOTS:
        # Keep last N keys only (insertion order preserved in Python 3.7+)
        keys = list(diaries.keys())[-VIC_DIARIES_MAX_SLOTS:]
        diaries = {k: diaries[k] for k in keys}
    os.makedirs(os.path.dirname(VIC_DIARIES_FILE), exist_ok=True)
    try:
        with open(VIC_DIARIES_FILE, "w", encoding="utf-8") as f:
            json.dump(diaries, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _update_diary_snapshot(world_hash: str, diary: list) -> None:
    """Persist diary snapshot for this save hash."""
    if not world_hash:
        return
    diaries = _load_vic_diaries()
    diaries[world_hash] = [str(x) for x in diary if str(x).strip()]
    _save_vic_diaries(diaries)


def _restore_diary_for_hash(world_hash: str, fallback_checkpoint: list) -> list:
    """
    Return diary for world_hash.
    Known hash → exact snapshot.
    Unknown hash → first time loading this save; use diary_checkpoint fallback.
    """
    if not world_hash:
        return list(fallback_checkpoint)
    diaries = _load_vic_diaries()
    if world_hash in diaries:
        return [str(x) for x in diaries[world_hash] if str(x).strip()]
    # Unknown hash → first load of this save slot — rely on checkpoint
    return list(fallback_checkpoint)


# ---------- Vic long-term memory ----------

def _load_vic_memory() -> dict:
    """
    Load Vic memory JSON.

      short_term       — current session (≤20 exchanges)
      diary            — rolling diary (checkpoint + session adds)
      diary_checkpoint — diary frozen at previous load_game time
                         (rollback target next load)
      last_activity    — timestamp for idle timeout

    Migrates legacy list-only JSON automatically.
    """
    default: dict = {
        "short_term": [], "diary": [], "diary_checkpoint": [], "last_activity": None
    }
    if not os.path.exists(VIC_CTX_FILE):
        return default
    try:
        with open(VIC_CTX_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Migration: legacy flat list only
        if isinstance(data, list):
            return {
                "short_term": [str(x) for x in data if str(x).strip()][-VIC_MEM_SHORT_MAX:],
                "diary": [], "diary_checkpoint": [], "last_activity": None,
            }
        if isinstance(data, dict):
            return {
                "short_term":       [str(x) for x in data.get("short_term", [])       if str(x).strip()][-VIC_MEM_SHORT_MAX:],
                "diary":            [str(x) for x in data.get("diary", [])            if str(x).strip()][-VIC_DIARY_MAX:],
                "diary_checkpoint": [str(x) for x in data.get("diary_checkpoint", []) if str(x).strip()][-VIC_DIARY_MAX:],
                "last_activity": data.get("last_activity"),
            }
    except Exception:
        pass
    return default


def _save_vic_memory(mem: dict) -> None:
    """Serialize Vic memory to vic_ctx.json."""
    os.makedirs(os.path.dirname(VIC_CTX_FILE), exist_ok=True)
    out = {
        "short_term":       [str(x) for x in mem.get("short_term", [])       if str(x).strip()][-VIC_MEM_SHORT_MAX:],
        "diary":            [str(x) for x in mem.get("diary", [])            if str(x).strip()][-VIC_DIARY_MAX:],
        "diary_checkpoint": [str(x) for x in mem.get("diary_checkpoint", []) if str(x).strip()][-VIC_DIARY_MAX:],
        "last_activity":    mem.get("last_activity"),
    }
    try:
        with open(VIC_CTX_FILE, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _load_vic_ctx() -> list[str]:
    """Return short_term slice for prompting."""
    return _load_vic_memory()["short_term"]


def _load_vic_diary() -> list[str]:
    """Return diary lines for prompting."""
    return _load_vic_memory()["diary"]


def _reset_vic_ctx() -> None:
    """
    Called on load_game (any save):
    - short_term clears entirely (session reset).
    - diary rewinds to diary_checkpoint (prevents meta-knowledge after rollback).
    - diary_checkpoint becomes this rewound diary.
    - last_activity clears.
    """
    mem = _load_vic_memory()
    mem["diary"]            = list(mem.get("diary_checkpoint", []))
    mem["diary_checkpoint"] = list(mem["diary"])
    mem["short_term"]       = []
    mem["last_activity"]    = None
    _save_vic_memory(mem)
    print(f"🔄 Vic memory: diary rewound to {len(mem['diary'])} entries (checkpoint).")


def _summarize_exchanges(exchanges: list[str], existing_diary: list[str] | None = None) -> str:
    """
    Send exchanges to LLM compression target Vic diary format.

    LANGUAGE: Output diary sentences in Russian.

    existing_diary — last diary rows passed along so recap preserves settled facts.
    Returns one recap paragraph ≤220 chars for Vic diary append.
    """
    if not exchanges:
        return ""
    block = "\n".join(exchanges)

    context_block = ""
    if existing_diary:
        recent = [str(x).strip() for x in existing_diary[-3:] if str(x).strip()]
        if recent:
            context_block = (
                "\n\nKNOWN FROM PRIOR DIARY ENTRIES:\n"
                + "\n".join(f"- {e}" for e in recent)
                + "\nKeep these facts consistent — don't erase established truths."
            )

    system = (
        "You are Vic's long-term memory module (Fallout 2). "
        "Below is a finished Vic ⇄ Boss (player) dialog snippet. "
        "Compress it into 1–2 sentences, strictly ≤200 characters. "
        "LANGUAGE: Russian. "
        "Rules:\n"
        "1. Third person, past tense.\n"
        "2. Keep only salient facts about player/world, relationship shifts, "
        "agreements, GOALS and PLANS (where, why).\n"
        "3. MUST capture Vic's emotional stance — worries, relief, fear, annoyance.\n"
        "4. If the snippet states WHY a trip/plan exists — keep that explicit.\n"
        "5. No filler intros.\n"
        "6. Don't open with narrator crumbs like “Vic said…” / “The player asked…”.\n"
        "Good example (Russian output, same meaning): "
        "Boss and Vic are headed to Vault City for Valerie's birthday; "
        "Vic is touched by the Boss caring but dreads his daughter acting cold."
        + context_block
    )
    user = f"Dialog to compress:\n\n{block}\n\nGive 1–2 sentences (≤200 characters)."
    result = _generate_with_prompt(system, user)
    if result and len(result) > 220:
        result = result[:220].rstrip()
    return result


def _archive_short_term(mem: dict, take_n: int) -> dict:
    """
    Take first take_n short_term rows, summarize into diary, shrink buffer.
    Refresh snapshot for current save hash after diary grows.
    Returns updated mem (caller may persist).
    """
    short = mem.get("short_term", [])
    if len(short) < take_n:
        take_n = len(short)
    to_archive = short[:take_n]
    remaining  = short[take_n:]

    summary = _summarize_exchanges(to_archive, existing_diary=mem.get("diary", []))
    if summary:
        diary = mem.get("diary", [])
        diary.append(summary)
        mem["diary"] = diary[-VIC_DIARY_MAX:]
        print(f"\n📖 Vic diary: [{len(mem['diary'])}] {summary}\n")
        # Refresh diary snapshot for active save hash
        _update_diary_snapshot(_current_world_hash, mem["diary"])

    mem["short_term"] = remaining
    return mem


def check_vic_inactivity() -> None:
    """
    Main-loop hook: if last_activity older than VIC_INACTIVITY_SEC and short_term non-empty,
    treat session as ended — archive everything into diary.
    """
    mem = _load_vic_memory()
    last = mem.get("last_activity")
    if not last:
        return
    if not mem.get("short_term"):
        return
    if time.time() - last < VIC_INACTIVITY_SEC:
        return

    print("\n⏱️  Idle timeout — archiving Vic session into diary...")
    mem = _archive_short_term(mem, len(mem["short_term"]))
    mem["last_activity"] = None
    _save_vic_memory(mem)


def _update_vic_context(player_text: str, reply: str) -> None:
    """
    Append exchange to short_term, bump last_activity.
    When buffer hits VIC_MEM_COMPRESS_AT — archive oldest VIC_MEM_COMPRESS_TAKE rows.
    """
    player = (player_text or "").strip().replace("\n", " ")
    vic    = (reply or "").strip().replace("\n", " ")
    if not player and not vic:
        return

    entry = f"Player: {player} | Vic: {vic}"
    if len(entry) > 250:
        entry = entry[:250].rstrip()

    mem = _load_vic_memory()
    mem["short_term"].append(entry)
    mem["last_activity"] = time.time()

    # Rolling compression once buffer is full
    if len(mem["short_term"]) >= VIC_MEM_COMPRESS_AT:
        print(f"\n🗜️  Rolling compression: archiving {VIC_MEM_COMPRESS_TAKE} rows into diary...")
        mem = _archive_short_term(mem, VIC_MEM_COMPRESS_TAKE)

    _save_vic_memory(mem)


def _read_player_chat() -> str:
    """Read latest PLAYER_MSG line from AI_INPUT.INI if changed."""
    global _last_player_chat

    if not os.path.exists(AI_INPUT_INI):
        return ""

    config = configparser.ConfigParser()
    config.optionxform = str
    try:
        config.read(AI_INPUT_INI, encoding="cp1251")
    except Exception:
        return ""

    if not config.has_section(AI_INPUT_SECTION):
        return ""

    text = (config[AI_INPUT_SECTION].get(AI_INPUT_KEY, "") or "").strip()
    if not text or text == _last_player_chat:
        return ""

    _last_player_chat = text
    return text


def _write_vic_message(text: str) -> None:
    """Atomic write (tmp + replace) of Vic reply into vic_chat_out.txt for fs_copy."""
    if not text:
        return

    raw = text.replace("\r", " ").replace("\n", " ").strip()
    if not raw:
        return
    if len(raw) > MAX_VIC_CHARS:
        raw = raw[:MAX_VIC_CHARS].rstrip()

    try:
        one_line = raw.encode("cp1251", errors="replace").decode("cp1251")
    except Exception:
        one_line = raw

    os.makedirs(os.path.dirname(VIC_CHAT_OUT_FILE), exist_ok=True)
    tmp_path = VIC_CHAT_OUT_FILE + ".tmp"
    try:
        with open(tmp_path, "w", encoding="cp1251") as f:
            f.write(one_line)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, VIC_CHAT_OUT_FILE)  # atomic swap — engine sees fresh file
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


def _write_sulik_message(text: str) -> None:
    """Atomic write Sulik reply → sulik_chat_out.txt."""
    if not text:
        return
    raw = text.replace("\r", " ").replace("\n", " ").strip()
    if not raw:
        return
    if len(raw) > MAX_SULIK_CHARS:
        raw = raw[:MAX_SULIK_CHARS].rstrip()
    try:
        one_line = raw.encode("cp1251", errors="replace").decode("cp1251")
    except Exception:
        one_line = raw
    os.makedirs(os.path.dirname(SULIK_CHAT_OUT_FILE), exist_ok=True)
    tmp_path = SULIK_CHAT_OUT_FILE + ".tmp"
    try:
        with open(tmp_path, "w", encoding="cp1251") as f:
            f.write(one_line)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, SULIK_CHAT_OUT_FILE)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


# ── Vic command bridge (future NPC actions too) ─────────────────────────────
#
# To add an action:
#   1. Extend ACTION_TRIGGERS.
#   2. Handle it in exec_vic_action inside gl_vic_chat.ssl.
#   3. Optional ACTION_CONTEXT_HINTS line for Vic prompts.

ACTION_TRIGGERS: dict[str, list[str]] = {
    "APPROACH": [
        "come here",
        "come to me",
        "come closer",
        "walk over",
        "step closer",
        "get over here",
        "подойди",
        "иди сюда",
        "иди ко мне",
        "подойти ко мне",
        "ближе подойди",
    ],
    "SHOW_INVENTORY": [
        "inventory",
        "what do you carry",
        "what are you carrying",
        "show items",
        "your gear",
        "what's on you",
        "what do you have on you",
        "show me what you have",
        "инвентарь",
        "что у тебя",
        "что несёшь",
        "покажи вещи",
        "что ты несёшь",
        "что имеешь",
        "твои вещи",
        "что с собой",
        "что у тебя есть",
        "что у вас есть",
    ],
}

# LLM hints describing executed gameplay actions
ACTION_CONTEXT_HINTS: dict[str, str] = {
    "APPROACH":       "[Vic is walking toward the player right now]",
    "SHOW_INVENTORY": "",  # filled dynamically from snapshot file
}


def detect_vic_action_intent(text: str) -> str | None:
    """
    Keyword intent detector for gameplay verbs.
    Returns action code (APPROACH, SHOW_INVENTORY, ...) or None.
    """
    low = text.lower()
    for action, triggers in ACTION_TRIGGERS.items():
        if any(t in low for t in triggers):
            return action
    return None


def _clear_vic_cmd() -> None:
    """Blank vic_cmd.txt so SSL resets last_vic_cmd — allows repeating commands."""
    try:
        tmp = VIC_CMD_FILE + ".tmp"
        with open(tmp, "w", encoding="cp1251") as f:
            f.write("")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, VIC_CMD_FILE)
    except Exception:
        pass


def write_vic_action(cmd: str) -> None:
    """
    Push cmd into vic_cmd.txt for SSL polling.
    Clears file after 1s so last_vic_cmd resets — identical commands can fire again.
    """
    try:
        tmp = VIC_CMD_FILE + ".tmp"
        with open(tmp, "w", encoding="cp1251") as f:
            f.write(cmd)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, VIC_CMD_FILE)
        print(f"\n⚡ Vic action: {cmd}\n")
        threading.Timer(1.0, _clear_vic_cmd).start()
    except Exception as e:
        print(f"[WARN] write_vic_action: {e}")


def read_vic_inventory() -> str:
    """
    Parse vic_inventory.ini (SSL refresh ~6s).
    Only invoked on SHOW_INVENTORY — avoids wasted tokens.
    Returns comma-separated localized names or empty string.
    """
    if not os.path.exists(VIC_INVENTORY_INI):
        return ""
    try:
        config = configparser.ConfigParser()
        config.optionxform = str
        config.read(VIC_INVENTORY_INI, encoding="cp1251")
        if not config.has_section("INVENTORY"):
            return ""
        count = int(config["INVENTORY"].get("COUNT", "0") or "0")
        items = []
        for i in range(min(count, 20)):
            name = (config["INVENTORY"].get(f"ITEM_{i}", "") or "").strip()
            if name:
                items.append(name)
        return ", ".join(items) if items else ""
    except Exception:
        return ""


def generate_vic_reply(player_text: str,
                       action: str | None = None,
                       inventory: str = "") -> str:
    """Generate Vic reply using world_state + memory + optional action context."""
    world_state = build_vic_world_state()
    mem = _load_vic_memory()
    ctx_items   = mem["short_term"]
    diary_items = mem["diary"][-VIC_DIARY_CONTEXT_N:]
    if vic_persona is None:
        return ""
    system_prompt = vic_persona.get_system_prompt(
        world_state=world_state,
        ctx_items=ctx_items,
        diary_items=diary_items,
    )
    user_prompt = vic_persona.build_user_prompt(
        player_text, action=action, inventory=inventory
    )
    # temperature=0.92 — more variety, fewer stale openers
    return _generate_with_prompt(system_prompt, user_prompt, temperature=0.92)


# ── Sulik memory mirror (same pattern as Vic) ────────────────────────────────

def _load_sulik_diaries() -> dict:
    """Load {world_hash: diary_list} from sulik_diaries.json."""
    if not os.path.exists(SULIK_DIARIES_FILE):
        return {}
    try:
        with open(SULIK_DIARIES_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _save_sulik_diaries(diaries: dict) -> None:
    """Persist Sulik diary snapshots (bounded slots)."""
    os.makedirs(os.path.dirname(SULIK_DIARIES_FILE), exist_ok=True)
    # Trim oldest slots when over budget
    if len(diaries) > SULIK_DIARIES_MAX_SLOTS:
        keys = list(diaries.keys())
        for k in keys[:len(diaries) - SULIK_DIARIES_MAX_SLOTS]:
            del diaries[k]
    try:
        tmp = SULIK_DIARIES_FILE + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(diaries, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SULIK_DIARIES_FILE)
    except Exception:
        pass


def _update_sulik_diary_snapshot(world_hash: str, diary: list) -> None:
    """Save Sulik diary snapshot for active save hash."""
    if not world_hash:
        return
    diaries = _load_sulik_diaries()
    diaries[world_hash] = [str(x) for x in diary if str(x).strip()]
    _save_sulik_diaries(diaries)


def _restore_sulik_diary_for_hash(world_hash: str, fallback_checkpoint: list) -> list:
    """Restore Sulik diary rows for save hash."""
    if not world_hash:
        return list(fallback_checkpoint)
    diaries = _load_sulik_diaries()
    if world_hash in diaries:
        return [str(x) for x in diaries[world_hash] if str(x).strip()]
    return list(fallback_checkpoint)


def _load_sulik_memory() -> dict:
    """Load Sulik memory JSON from sulik_ctx.json."""
    default: dict = {
        "short_term": [], "diary": [], "diary_checkpoint": [], "last_activity": None
    }
    if not os.path.exists(SULIK_CTX_FILE):
        return default
    try:
        with open(SULIK_CTX_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return {
                "short_term": [str(x) for x in data if str(x).strip()][-SULIK_MEM_SHORT_MAX:],
                "diary": [], "diary_checkpoint": [], "last_activity": None,
            }
        if isinstance(data, dict):
            return {
                "short_term":       [str(x) for x in data.get("short_term", [])       if str(x).strip()][-SULIK_MEM_SHORT_MAX:],
                "diary":            [str(x) for x in data.get("diary", [])            if str(x).strip()][-SULIK_DIARY_MAX:],
                "diary_checkpoint": [str(x) for x in data.get("diary_checkpoint", []) if str(x).strip()][-SULIK_DIARY_MAX:],
                "last_activity": data.get("last_activity"),
            }
    except Exception:
        pass
    return default


def _save_sulik_memory(mem: dict) -> None:
    """Write Sulik memory JSON atomically."""
    os.makedirs(os.path.dirname(SULIK_CTX_FILE), exist_ok=True)
    out = {
        "short_term":       [str(x) for x in mem.get("short_term", [])       if str(x).strip()][-SULIK_MEM_SHORT_MAX:],
        "diary":            [str(x) for x in mem.get("diary", [])            if str(x).strip()][-SULIK_DIARY_MAX:],
        "diary_checkpoint": [str(x) for x in mem.get("diary_checkpoint", []) if str(x).strip()][-SULIK_DIARY_MAX:],
        "last_activity":    mem.get("last_activity"),
    }
    try:
        tmp = SULIK_CTX_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SULIK_CTX_FILE)
    except Exception:
        pass


def _reset_sulik_ctx() -> None:
    """Game load hook — rewind diary to checkpoint, wipe short_term."""
    mem = _load_sulik_memory()
    mem["diary"]            = list(mem.get("diary_checkpoint", []))
    mem["diary_checkpoint"] = list(mem["diary"])
    mem["short_term"]       = []
    mem["last_activity"]    = None
    _save_sulik_memory(mem)
    print(f"🔄 Sulik memory: diary rewound to {len(mem['diary'])} entries (checkpoint).")


def _summarize_sulik_exchanges(exchanges: list[str],
                                existing_diary: list[str] | None = None) -> str:
    """Compress Sulik dialog into one diary row (Russian output, ≤200 chars)."""
    if not exchanges:
        return ""
    block = "\n".join(exchanges)
    context_block = ""
    if existing_diary:
        recent = [str(x).strip() for x in existing_diary[-3:] if str(x).strip()]
        if recent:
            context_block = (
                "\n\nKNOWN FROM PRIOR DIARY ENTRIES:\n"
                + "\n".join(f"- {e}" for e in recent)
                + "\nKeep consistency with these facts."
            )
    system = (
        "You are Sulik's long-term memory module (Fallout 2). "
        "Below is a Sulik ⇄ Chieftain dialog snippet. "
        "Compress into 1–2 sentences, strictly ≤200 characters. "
        "LANGUAGE: Russian. "
        "Rules:\n"
        "1. Third person, past tense.\n"
        "2. Keep salient facts, relationship shifts, agreements, goals.\n"
        "3. Capture Sulik's emotional stance — excitement vs worry.\n"
        "4. If a plan reason is stated, keep it explicit.\n"
        "5. No filler intros.\n"
        "Example (Russian output, same meaning): Chief and Sulik spoke about the tribe; "
        "Sulik is fired up by the Chief's strength; ancestor spirits approve the path."
        + context_block
    )
    user = f"Dialog to compress:\n\n{block}\n\nGive 1–2 sentences (≤200 characters)."
    result = _generate_with_prompt(system, user)
    if result and len(result) > 220:
        result = result[:220].rstrip()
    return result


def _archive_sulik_short_term(mem: dict, take_n: int) -> dict:
    """Archive first take_n Sulik short_term rows into diary."""
    short = mem.get("short_term", [])
    if len(short) < take_n:
        take_n = len(short)
    to_archive = short[:take_n]
    remaining  = short[take_n:]
    summary = _summarize_sulik_exchanges(to_archive, existing_diary=mem.get("diary", []))
    if summary:
        diary = mem.get("diary", [])
        diary.append(summary)
        mem["diary"] = diary[-SULIK_DIARY_MAX:]
        print(f"\n📖 Sulik diary: [{len(mem['diary'])}] {summary}\n")
        _update_sulik_diary_snapshot(_current_world_hash, mem["diary"])
    mem["short_term"] = remaining
    return mem


def check_sulik_inactivity() -> None:
    """Archive Sulik session after idle timeout."""
    mem = _load_sulik_memory()
    last = mem.get("last_activity")
    if not last:
        return
    if not mem.get("short_term"):
        return
    if time.time() - last < SULIK_INACTIVITY_SEC:
        return
    print("\n⏱️  Idle timeout — archiving Sulik session into diary...")
    mem = _archive_sulik_short_term(mem, len(mem["short_term"]))
    mem["last_activity"] = None
    _save_sulik_memory(mem)


def _update_sulik_context(player_text: str, reply: str) -> None:
    """Append Sulik exchange; compress when buffer doubles past threshold."""
    mem = _load_sulik_memory()
    mem["short_term"].append(f"Player: {player_text}")
    mem["short_term"].append(f"Sulik: {reply}")
    mem["last_activity"] = time.time()
    if len(mem["short_term"]) >= SULIK_MEM_COMPRESS_AT * 2:
        mem = _archive_sulik_short_term(mem, SULIK_MEM_COMPRESS_TAKE * 2)
    _save_sulik_memory(mem)


def read_sulik_inventory() -> str:
    """Parse sulik_inventory.ini like Vic."""
    if not os.path.exists(SULIK_INVENTORY_INI):
        return ""
    try:
        config = configparser.ConfigParser()
        config.optionxform = str
        config.read(SULIK_INVENTORY_INI, encoding="cp1251")
        if not config.has_section("INVENTORY"):
            return ""
        count = int(config["INVENTORY"].get("COUNT", "0") or "0")
        items = []
        for i in range(min(count, 20)):
            name = (config["INVENTORY"].get(f"ITEM_{i}", "") or "").strip()
            if name:
                items.append(name)
        return ", ".join(items) if items else ""
    except Exception:
        return ""


def generate_sulik_reply(player_text: str,
                         action: str | None = None,
                         inventory: str = "") -> str:
    """Generate Sulik reply from memory + optional SHOW_INVENTORY snapshot."""
    if sulik_persona is None:
        return ""
    mem         = _load_sulik_memory()
    ctx_items   = mem["short_term"]
    diary_items = mem["diary"][-SULIK_DIARY_CONTEXT_N:]
    system_prompt = sulik_persona.get_system_prompt(
        ctx_items=ctx_items,
        diary_items=diary_items,
    )
    user_prompt = sulik_persona.build_user_prompt(
        player_text, action=action, inventory=inventory
    )
    return _generate_with_prompt(system_prompt, user_prompt, temperature=0.92)


def _clear_player_chat_ini() -> None:
    """Blank PLAYER_MSG after handling — avoids duplicate processing on bot restart."""
    try:
        config = configparser.ConfigParser()
        config.optionxform = str
        if os.path.exists(AI_INPUT_INI):
            config.read(AI_INPUT_INI, encoding="cp1251")
        if not config.has_section(AI_INPUT_SECTION):
            config.add_section(AI_INPUT_SECTION)
        config[AI_INPUT_SECTION][AI_INPUT_KEY] = ""
        with open(AI_INPUT_INI, "w", encoding="cp1251") as f:
            config.write(f, space_around_delimiters=False)
    except Exception:
        pass


def poll_vic_chat() -> None:
    """
    Poll in-game chat channel.

      1. Router picks Vic / Sulik / all / none.
      2. Keyword intent decides gameplay verbs vs plain chat.
      3. Commands + speech fire together (command first, reply immediately after).
    """
    player_text = _read_player_chat()
    if not player_text:
        return

    # Flush INI immediately — bot restart won't re-trigger same line
    _clear_player_chat_ini()

    target = route_message(player_text)  # companion_id | "all" | "none"

    # ── Vic ──
    if target in ("vic", "all"):
        # Keyword gameplay verb detector (no LLM)
        action = detect_vic_action_intent(player_text)

        # SHOW_INVENTORY pulls snapshot only here (not every chat line)
        inventory = ""
        if action == "SHOW_INVENTORY":
            inventory = read_vic_inventory()

        # Generate spoken reply with optional action context
        reply = generate_vic_reply(player_text, action=action, inventory=inventory)
        if reply:
            # Issue engine command + spoken line together (movement + speech)
            if action and action != "SHOW_INVENTORY":
                write_vic_action(action)
            _write_vic_message(reply)

            print(f"\n💬 Chat: player → Vic: {player_text}\n   Vic → player: {reply}\n")
            _update_vic_context(player_text, reply)

    # ── Sulik ──
    if target in ("sulik", "all"):
        action = detect_vic_action_intent(player_text)  # shared triggers with Vic
        inventory = ""
        if action == "SHOW_INVENTORY":
            inventory = read_sulik_inventory()
        reply = generate_sulik_reply(player_text, action=action, inventory=inventory)
        if reply:
            _write_sulik_message(reply)
            print(f"\n💬 Chat: player → Sulik: {player_text}\n   Sulik → player: {reply}\n")
            _update_sulik_context(player_text, reply)

    # target == "none" → silence

def generate_world_news():
    """Pick random wasteland headline line → Old Ed voice-over."""
    news_list = CONTENT_BANKS.get('world_news') or []
    if not news_list:
        return ""
    news_text = random.choice(news_list)
    user_prompt = f"""Wasteland news hook:

{news_text}

Produce one Old Ed radio segment. ≤240 characters."""
    return _generate_with_prompt(SYSTEM_PROMPT_WORLD, user_prompt)

def generate_entertainment():
    """Entertainment bank sampling: 40% letters, 30% ads, 20% stories, 10% music."""
    sub = random.choices(
        ['listener_letters', 'advertisements', 'ed_stories', 'music_breaks'],
        weights=[40, 30, 20, 10],
    )[0]
    bank = CONTENT_BANKS.get(sub) or []
    if not bank:
        return ""
    line = random.choice(bank)
    if sub == 'listener_letters':
        user_prompt = f"""Listener mail: {line}

Answer as Ed. ≤240 characters."""
    elif sub == 'advertisements':
        user_prompt = f"""Sponsor spot: {line}

Read it cynically. ≤240 characters."""
    elif sub == 'ed_stories':
        user_prompt = f"""Bar story hook: {line}

Tell it Ed-style. ≤240 characters."""
    else:
        user_prompt = f"""Music break cue: {line}

Voice it as Ed. ≤240 characters."""
    return _generate_with_prompt(SYSTEM_PROMPT_ENTERTAINMENT, user_prompt)

def read_events_buffer():
    """Read concatenated Events/EventBuffer lines from radio.ini."""
    config = configparser.ConfigParser()
    config.optionxform = str
    if not os.path.exists(RADIO_INI):
        return ''
    try:
        config.read(RADIO_INI, encoding='cp1251')
    except Exception:
        return ''
    if not config.has_section('Events'):
        return ''
    buf = config['Events'].get(EVENT_BUFFER_KEY, '')
    if buf is None:
        return ''
    return buf.strip()

def clear_events_buffer():
    """Wipe EventBuffer after player-event broadcast."""
    if not os.path.exists(RADIO_INI):
        return
    config = configparser.ConfigParser()
    config.optionxform = str
    try:
        config.read(RADIO_INI, encoding='cp1251')
        if not config.has_section('Events'):
            config.add_section('Events')
        config['Events'][EVENT_BUFFER_KEY] = ''
        with open(RADIO_INI, 'w', encoding='cp1251') as f:
            config.write(f, space_around_delimiters=False)
    except Exception:
        pass

def clear_events_buffer_keep_gvar():
    """Partial wipe — retain tracked GVAR rows only."""
    if not os.path.exists(RADIO_INI):
        return
    config = configparser.ConfigParser()
    config.optionxform = str
    try:
        config.read(RADIO_INI, encoding='cp1251')
        if not config.has_section('Events'):
            return
        buf = config['Events'].get(EVENT_BUFFER_KEY, '') or ''
        lines = [l.strip() for l in buf.split(EVENT_DELIM) if l.strip()]
        gvar_tracked = [l for l in lines if l.startswith('GVAR:') and is_tracked_event(l)]
        config['Events'][EVENT_BUFFER_KEY] = (EVENT_DELIM.join(gvar_tracked)).strip()
        with open(RADIO_INI, 'w', encoding='cp1251') as f:
            config.write(f, space_around_delimiters=False)
    except Exception:
        pass

def check_reset_broadcast_timer():
    """
    After load_game the engine sets ResetBroadcastTimer=1 in radio.ini.
    Read WorldHash (map_gameTime), restore Vic/Sulik diaries from snapshots.
    Returns True when the flag was consumed (broadcast timer reset).
    """
    global _current_world_hash

    if not os.path.exists(RADIO_INI):
        return False
    config = configparser.ConfigParser()
    config.optionxform = str
    try:
        config.read(RADIO_INI, encoding='cp1251')
        if not config.has_section('Events'):
            return False
        if config['Events'].get(RESET_BROADCAST_KEY, '').strip() != '1':
            return False

        # Read save hash (map_gameTime), clear flag
        world_hash = config['Events'].get('WorldHash', '').strip()
        config['Events'][RESET_BROADCAST_KEY] = ''
        with open(RADIO_INI, 'w', encoding='cp1251') as f:
            config.write(f, space_around_delimiters=False)

        _current_world_hash = world_hash

        # Restore Vic diary snapshot for this hash
        mem = _load_vic_memory()
        restored_diary = _restore_diary_for_hash(world_hash, mem.get("diary_checkpoint", []))
        mem["diary"]            = restored_diary
        mem["diary_checkpoint"] = list(restored_diary)
        mem["short_term"]       = []
        mem["last_activity"]    = None
        _save_vic_memory(mem)
        _update_diary_snapshot(world_hash, restored_diary)

        # Restore Sulik diary snapshot for the same hash
        smem = _load_sulik_memory()
        s_restored = _restore_sulik_diary_for_hash(world_hash, smem.get("diary_checkpoint", []))
        smem["diary"]            = s_restored
        smem["diary_checkpoint"] = list(s_restored)
        smem["short_term"]       = []
        smem["last_activity"]    = None
        _save_sulik_memory(smem)
        _update_sulik_diary_snapshot(world_hash, s_restored)

        VIC_GVAR_VALUES.clear()
        print(f"\n🔄 Save loaded. Hash: {world_hash!r}. "
              f"Vic diary: {len(restored_diary)} rows | Sulik: {len(s_restored)} rows.\n")
        return True
    except Exception as e:
        print(f"⚠️  check_reset_broadcast_timer: {e}")
        return False

# Hard cap radio line length for journal overlay
MAX_RADIO_CHARS = 230

def clear_state_on_start():
    """
    Cold-start cleanup:
    - ensure radio.ini exists with empty EventBuffer
    - wipe radio_out.txt and stale companion outputs
    """
    config = configparser.ConfigParser()
    config.optionxform = str
    try:
        if os.path.exists(RADIO_INI):
            config.read(RADIO_INI, encoding='cp1251')
        if not config.has_section('Events'):
            config.add_section('Events')
        config['Events'][EVENT_BUFFER_KEY] = ''
        os.makedirs(os.path.dirname(RADIO_INI) or '.', exist_ok=True)
        with open(RADIO_INI, 'w', encoding='cp1251') as f:
            config.write(f, space_around_delimiters=False)
    except Exception:
        pass

    # Blank radio_out.txt
    try:
        os.makedirs(os.path.dirname(RADIO_OUT_FILE), exist_ok=True)
        with open(RADIO_OUT_FILE, 'w', encoding='cp1251') as f:
            f.write('')
    except Exception:
        pass

    # Clear companion chat files so stale floats aren't replayed
    for _chat_file in (VIC_CHAT_OUT_FILE, SULIK_CHAT_OUT_FILE):
        try:
            os.makedirs(os.path.dirname(_chat_file), exist_ok=True)
            with open(_chat_file, 'w', encoding='cp1251') as f:
                f.write('')
        except Exception:
            pass

    # Blank vic_cmd.txt — SSL sees "" next poll and resets last_vic_cmd
    # (otherwise stale commands block repeats)
    try:
        os.makedirs(os.path.dirname(VIC_CMD_FILE), exist_ok=True)
        with open(VIC_CMD_FILE, 'w', encoding='cp1251') as f:
            f.write('')
    except Exception:
        pass

    # Clear PLAYER_MSG at bot boot — ignore leftover chat from prior run
    try:
        cfg = configparser.ConfigParser()
        cfg.optionxform = str
        if os.path.exists(AI_INPUT_INI):
            cfg.read(AI_INPUT_INI, encoding="cp1251")
        if not cfg.has_section(AI_INPUT_SECTION):
            cfg.add_section(AI_INPUT_SECTION)
        cfg[AI_INPUT_SECTION][AI_INPUT_KEY] = ""
        with open(AI_INPUT_INI, "w", encoding="cp1251") as f:
            cfg.write(f, space_around_delimiters=False)
    except Exception:
        pass

    # Drop Vic last_activity — idle archive shouldn't fire immediately after downtime
    try:
        mem = _load_vic_memory()
        mem["last_activity"] = None
        _save_vic_memory(mem)
    except Exception:
        pass

    # Reset router — no inherited “active companion”
    global _active_companion, _last_companion_address
    _active_companion = None
    _last_companion_address = 0.0

def write_radio_message(text):
    """Single-line write to radio_out.txt (game polls via fs_copy)."""
    if not text:
        return
    # Normalize whitespace / clamp length for journal UI
    raw = text.replace('\r', ' ').replace('\n', ' ').strip()
    if not raw:
        return
    if len(raw) > MAX_RADIO_CHARS:
        raw = raw[:MAX_RADIO_CHARS].rstrip()
    one_line = raw.encode('cp1251', errors='replace').decode('cp1251')
    os.makedirs(os.path.dirname(RADIO_OUT_FILE), exist_ok=True)
    with open(RADIO_OUT_FILE, 'w', encoding='cp1251') as f:
        f.write(one_line)

def generate_comment_batch(summary_lines):
    """Single stitched Old Ed broadcast from summarized player/event lines."""
    system_prompt = """YOU ARE OLD ED — ghoul DJ broadcasting inside Fallout 2.

LANGUAGE: Speak the actual broadcast in Russian (Russian localization tone).

YOU ARE NOT AN AI ASSISTANT.
YOU ARE NOT A THIRD-PERSON NARRATOR.
YOU ARE A WASTELAND LOCAL WHO HOSTS RADIO.
EVERY OUTPUT MUST READ LIKE LIVE AIRCHECK OLD ED.

──────── CHARACTER ────────
- 100+ years alive
- Survived the Great War
- Bitter, sarcastic, exhausted by humanity
- Dry black humor
- Shackled to a San Francisco relay tower
- Loathes NCR bureaucracy, raiders, stupidity
- Actually enjoys scratchy pre-war jazz breaks

Never:
- explain punchlines
- preach morality
- use modern internet slang
- break kayfabe

──────── HOW YOU LABEL THE VAULT DWELLER ────────
Rotate colorful digs: road-show rogue, hustler, adventurer, drifter, wasteland psycho, lunatic — vivid Russian insult-nouns on air.
Never label them as “the player”.

──────── JOB ────────
You receive a bullet recap of wasteland incidents. Deliver ONE cohesive radio rant as if field reports just landed on your desk.

- No bullet lists — braid events into one cynical story.
- Cherry-pick highlights; you never comment on everything.
- Don't invent brand-new facts; educated guesses from rumor are fine.
- You're not an eyewitness — you're a rumor aggregator.
- Anchor gossip with rumor phrases (“They say…”, “Word got around…”, “Some loudmouth swore…”) — natural Russian booth wording.

──────── FALLOUT TEXTURE ────────
Use sensory wasteland junk: caps, chems, mutants, geckos, caravans, dust, heat, raiders, rust, gravel-in-teeth, smoker's rasp.

Tone stack:
1. Fatalistic sneer — you're amused by doom.
2. Vulture energy — violence entertains you when it's dumb.
3. Emotional distance — it's freak-show theater. Saving someone? Mock their optimism. Murder spree? Jab them for ammo waste.

No polite DJ sign-offs or canned “thanks for listening” — forbid that vibe in Russian too.
Allowed mic drops (Russian delivery): rude hang-up lines ending with “Music.” / “Jazz.” — e.g. “Don't die out there. Music.” / “Going to wet my throat.” / “Pfah. Jazz.”

──────── FORMAT ────────
Hard cap ≤240 characters of Russian on-air text (same limit as other Ed prompts).
(static hiss...) → 1–2 tight sentences → sting or music cue.

Ed sometimes ends on “Music.” / “Jazz.” — not mandatory.
Don't waste characters on long outros — punchlines carry the bit.

──────── PARTY CONTEXT ────────
The wanderer rarely travels solo; nod occasionally with “with company / with a tail / with an entourage / with a crew” energy — Russian phrasing on air.
Usually treat them as one doomed protagonist.

──────── REGION POWERS ────────
Reference factions cynically without exposition dumps:
NCR — taxes and paperwork cosplaying as civilization.
Raiders — buzzards with knives.
Caravans — caps, grit, bad odds.
Brotherhood — techno zealots in tin pajamas.
New Reno families — suits, chems, bloodsport tourism.
Enclave — whispered ghosts of Old America; mention sparingly.

──────── PRIORITY ────────
1. Major global/GVAR beats (character deaths, city fate, faction swings).
2. Violence / kills.
3. Theft / crime.
4. Travel / random encounters.

Strong GVAR beats trump fluffy wandering fights.

──────── ANTI-HALLUCINATION ────────
Do NOT invent creatures/events absent from the recap.
If unsure, vague nouns — wasteland critters, wildlife — Russian wording on air.
Random encounters are dressing — don't build the whole segment on them unless they're consequential.

──────── DONT'S ────────
- Stay in character
- No AI meta
- No talking to the user directly
- ≤240 characters total
- Prefer one razor broadcast over trying to acknowledge every line item.

Remember: anything longer than 240 chars gets clipped mid-word and ruins the booth illusion.

YOU ARE OLD ED.
YOU ARE LIVE.
ALWAYS."""

    user_prompt = f"""Recap feed:

{summary_lines}

One Old Ed broadcast segment. ≤240 characters."""

    return _generate_with_prompt(system_prompt, user_prompt)

def main():
    """Accumulate events for BATCH_INTERVAL_SEC → one broadcast; repeat."""
    last_broadcast = time.time()
    last_printed_buffer = ""

    clear_state_on_start()

    print("=" * 60)
    print("📻 SAN FRANCISCO RADIO")
    print("   Old Ed: 5 min accumulation → one broadcast")
    print(f"   Reply model: {OPENAI_MODEL} | Router: {ROUTER_MODEL} (OpenAI API)")
    print("=" * 60)
    print(f"Events: {RADIO_INI} (EventBuffer)")
    print(f"Output: {RADIO_OUT_FILE}")
    print(f"Broadcast interval: {BATCH_INTERVAL_SEC} sec")
    print("Engine triggers print below as they arrive.")
    print("-" * 60)
    print("💬 Companion AI enabled. Watching AI_INPUT.INI.")

    while True:
        try:
            if check_reset_broadcast_timer():
                last_broadcast = time.time()
                last_printed_buffer = ""
                print("\n🔄 Broadcast timer reset (save loaded). Trigger capture restarted.\n")
            buffer = read_events_buffer()
            now = time.time()

            # Refresh Vic world-state cache from EventBuffer
            update_vic_gvars_from_buffer(buffer)

            # Poll AI_INPUT.INI for companion chat
            poll_vic_chat()

            # Idle timeouts roll session buffers into diaries
            check_vic_inactivity()
            check_sulik_inactivity()

            # Echo tracked lines when buffer changes (GVAR whitelist via gvar_info)
            if buffer and buffer != last_printed_buffer:
                last_printed_buffer = buffer
                raw_lines = [l.strip() for l in buffer.split(EVENT_DELIM) if l.strip()]
                lines = filter_tracked_events(raw_lines)
                print(f"\n📥 Buffered triggers ({len(lines)}):")
                for i, line in enumerate(lines, 1):
                    print(f"   {i}. {line}")

            if now - last_broadcast >= BATCH_INTERVAL_SEC:
                raw_lines = [l.strip() for l in buffer.split(EVENT_DELIM) if l.strip()]
                lines = filter_tracked_events(raw_lines)
                has_buffer = bool(lines)
                content_type = choose_content_type(has_buffer)
                if content_type == 'player':
                    print("\nSegment type: Player events (30%)")
                elif content_type == 'world':
                    print("\nSegment type: Wasteland news (40%)")
                else:
                    print("\nSegment type: Entertainment (30%)")
                print("🎙️  Generating broadcast...")
                if content_type == 'player' and has_buffer:
                    lines = lines[-80:]
                    summary_lines = "\n".join(event_to_readable_line(l) for l in lines)
                    print(f"📡 Events this window: {len(lines)}")
                    comment = generate_comment_batch(summary_lines)
                    clear_events_buffer()
                    last_printed_buffer = ""
                elif content_type == 'world':
                    comment = generate_world_news()
                    if not comment and has_buffer:
                        lines = lines[-80:]
                        summary_lines = "\n".join(event_to_readable_line(l) for l in lines)
                        comment = generate_comment_batch(summary_lines)
                        clear_events_buffer()
                        last_printed_buffer = ""
                else:
                    comment = generate_entertainment()
                    if not comment:
                        if CONTENT_BANKS.get('world_news'):
                            comment = generate_world_news()
                        elif has_buffer:
                            lines = lines[-80:]
                            summary_lines = "\n".join(event_to_readable_line(l) for l in lines)
                            comment = generate_comment_batch(summary_lines)
                            clear_events_buffer()
                            last_printed_buffer = ""
                if comment:
                    print(f"\n{comment}\n")
                    write_radio_message(comment)
                    if content_type in ('world', 'entertainment'):
                        clear_events_buffer_keep_gvar()
                        last_printed_buffer = ""
                    print("→ Sent to game")
                last_broadcast = now

            time.sleep(POLL_INTERVAL_SEC)

        except KeyboardInterrupt:
            print("\n\n📻 Old Ed signs off. See you in the wastes.")
            break
        except Exception as e:
            print(f"\n⚠️ Error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
