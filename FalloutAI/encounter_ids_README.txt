=== Where encounter IDs come from (for Old Ed) ===

The event log can emit:
  ENCOUNTER: map_id,table,index
  ENCOUNTER_SPECIAL: map_id,table,index
  ENCOUNTER_VOLUNTARY: map_id,table,index      — player chose “Yes” (e.g. “want to see a pack of geckos?”)
  ENCOUNTER_VOLUNTARY_SPECIAL: map_id,table,index

• map_id — map ID from MAPS.TXT (same scheme as fixed locations). Each encounter map has its own map_id.
• table and index — encounter table and row (engine); may be -1.

How to find encounter names:
1) Game data:
   - worldmap.txt — inside master.dat (use a DAT tool) or in data if unpacked.
     Sections like [Random Maps: Desert], [Random Maps: Mountain] with entries map_00=MapName.
     Names tie back to MAPS.TXT → map_id.
   - worldmap.msg — prompt strings (data/text/english/game or data/text/russian/game).
     Line numbers can be correlated with encounter tables in worldmap.txt.

2) Online:
   - Fallout Wiki: “WORLDMAP.TXT”, “Fallout 2 random encounters”.
   - Community lists / parsers.

3) Empirical:
   - Run with the bot on the world map and trigger encounters (or accept prompts).
   - Console shows e.g. ENCOUNTER: 141,2,5 → 141 is that encounter’s map_id.
   - Repeat and read the prompt text (“geckos”, “raiders”, etc.).
   - Add to ENCOUNTER_MAP_ID_TO_NAME in ai_characters.py: 141: "Gecko pack", etc.

Voluntary encounters (“see geckos?” → Yes):
  The engine fires HOOK_ENCOUNTER with event type 1 and the same map_id (and table, index).
  Log line: ENCOUNTER_VOLUNTARY: map_id,...
  Ed can comment separately (“walked into the gecko show on purpose”).
