# -*- coding: utf-8 -*-
"""
Build a single encounter reference JSON from WORLDMAP.TXT and WORLDMAP.MSG.

Usage: python build_encounter_json.py [path/to/WORLDMAP.TXT] [path/to/WORLDMAP.MSG]
Defaults: both files on the user's Desktop.
Output: FalloutAI/encounters.json — keyed by table_index and grouped by encounter id.
"""

import re
import json
import os
import sys

def parse_enc_line(line):
    """Parse enc_XX=Chance:...,Enc:... into (index, encounter_id, scenario, is_special)."""
    line = line.strip()
    if not line.startswith('enc_'):
        return None
    m = re.match(r'enc_(\d+)\s*=', line)
    if not m:
        return None
    idx = int(m.group(1))
    is_special = 'Special,' in line or ',Special,' in line or 'Enc:Special1' in line
    scenario = None
    enc_id = None
    # Enc:(2-5) Raiders AMBUSH Player | Enc:Special1 | Enc:(2-4) A AND B FIGHTING Player
    enc_m = re.search(r'Enc:(?:\(\d+-\d+\)\s*)?([A-Za-z0-9_]+)(?:\s+AND.*?)?\s+(AMBUSH|FIGHTING)\s+', line, re.I)
    if enc_m:
        enc_id = enc_m.group(1)
        scenario = enc_m.group(2).upper()
    else:
        spec = re.search(r'Enc:Special1', line)
        if spec:
            enc_id = 'Special1'
            scenario = 'Special'
        else:
            enc_m2 = re.search(r'Enc:(?:\(\d+-\d+\)\s*)?([A-Za-z0-9_]+)', line)
            if enc_m2:
                enc_id = enc_m2.group(1)
                if 'AMBUSH' in line.upper():
                    scenario = 'AMBUSH'
                elif 'FIGHTING' in line.upper():
                    scenario = 'FIGHTING'
    if enc_id is None and is_special:
        enc_id = 'Special'
    return (idx, enc_id or 'Unknown', scenario or 'Unknown', is_special)

def parse_txt_encounter_tables(path_txt):
    """Parse [Encounter Table N] and enc_XX lines from WORLDMAP.TXT; returns {(table_num, index): {...}}."""
    with open(path_txt, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()
    result = {}
    table_blocks = re.findall(r'\[Encounter Table (\d+)\](.*?)(?=\[Encounter Table \d+\]|\[Encounter:|\Z)', content, re.DOTALL)
    for table_str, block in table_blocks:
        table_num = int(table_str)
        for line in block.splitlines():
            parsed = parse_enc_line(line)
            if parsed:
                idx, enc_id, scenario, is_special = parsed
                result[(table_num, idx)] = {
                    'id': enc_id,
                    'scenario': scenario,
                    'is_special': is_special,
                }
    return result

def parse_msg_encounter_tables(path_msg):
    """Parse # Encounter Table N and {num}{}{text} lines from WORLDMAP.MSG; returns {(table_num, index): description}."""
    with open(path_msg, 'r', encoding='cp1251', errors='replace') as f:
        lines = f.readlines()
    result = {}
    current_table = None
    current_index = 0
    for line in lines:
        line = line.strip()
        table_m = re.match(r'# Encounter Table (\d+)', line)
        if table_m:
            current_table = int(table_m.group(1))
            current_index = 0
            continue
        msg_m = re.match(r'\{(\d+)\}\{\}\{(.*)\}', line)
        if msg_m and current_table is not None:
            text = msg_m.group(2).strip()
            if text == '<Special>':
                text = 'Special encounter'
            result[(current_table, current_index)] = text
            current_index += 1
    return result

def build_json(txt_path, msg_path, out_path):
    txt_data = parse_txt_encounter_tables(txt_path)
    msg_data = parse_msg_encounter_tables(msg_path)
    by_table_index = {}
    by_id = {}
    for (t, i), info in txt_data.items():
        desc = msg_data.get((t, i), '')
        key = f"{t}_{i}"
        entry = {
            'id': info['id'],
            'description': desc,
            'scenario': info['scenario'],
            'is_special': info['is_special'],
            'table': t,
            'index': i,
        }
        by_table_index[key] = entry
        eid = info['id']
        if eid not in by_id:
            by_id[eid] = []
        by_id[eid].append(entry)
    out = {
        'by_table_index': by_table_index,
        'by_id': by_id,
    }
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"Written {len(by_table_index)} entries to {out_path}")
    return out_path

def main():
    desktop = os.path.join(os.path.expanduser('~'), 'Desktop')
    default_txt = os.path.join(desktop, 'WORLDMAP.TXT')
    default_msg = os.path.join(desktop, 'WORLDMAP.MSG')
    txt_path = sys.argv[1] if len(sys.argv) > 1 else default_txt
    msg_path = sys.argv[2] if len(sys.argv) > 2 else default_msg
    base = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(base, 'encounters.json')
    if not os.path.exists(txt_path):
        print(f"TXT not found: {txt_path}")
        sys.exit(1)
    if not os.path.exists(msg_path):
        print(f"MSG not found: {msg_path}")
        sys.exit(1)
    build_json(txt_path, msg_path, out_path)

if __name__ == '__main__':
    main()
