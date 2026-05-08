"""
Fallout 2 DAT2 extractor.
Usage: python extract_dat2.py <dat_file> <search_pattern> [out_dir]

DAT2 format (Fallout 2):
  - File data stored first (zlib-compressed or raw)
  - Footer at end of file:
      tree_data (variable)
      tree_size  uint32 LE  — size of tree_data in bytes
      dat_size   uint32 LE  — total .dat file size
  Each file entry in tree:
      filename_len  uint32 LE
      filename      bytes (no null terminator)
      flags         uint32 LE  (bit 0 = zlib compressed)
      uncompressed  uint32 LE
      packed_size   uint32 LE
      offset        uint32 LE
"""
import struct
import zlib
import sys
import os

def read_uint32(data, pos):
    return struct.unpack_from('<I', data, pos)[0]

def extract(dat_path, search, out_dir='.'):
    print(f"Opening {dat_path} ...")
    with open(dat_path, 'rb') as f:
        raw = f.read()

    total = len(raw)
    # Footer: last 8 bytes = tree_size, dat_size
    tree_size = read_uint32(raw, total - 8)
    dat_size  = read_uint32(raw, total - 4)

    if dat_size != total:
        print(f"[WARN] dat_size={dat_size} != actual={total}, proceeding anyway")

    tree_start = total - 8 - tree_size
    print(f"Tree: offset={tree_start}, size={tree_size}")

    pos = tree_start
    file_count = read_uint32(raw, pos); pos += 4
    print(f"Files in archive: {file_count}")

    found = 0
    for _ in range(file_count):
        fn_len = read_uint32(raw, pos); pos += 4
        filename = raw[pos:pos+fn_len].decode('latin-1', errors='replace'); pos += fn_len
        flags    = read_uint32(raw, pos); pos += 4
        un_size  = read_uint32(raw, pos); pos += 4
        pk_size  = read_uint32(raw, pos); pos += 4
        offset   = read_uint32(raw, pos); pos += 4

        if search.lower() not in filename.lower():
            continue

        compressed = bool(flags & 1)
        print(f"\nFOUND: {filename}")
        print(f"  offset={offset}, packed={pk_size}, unpacked={un_size}, compressed={compressed}")

        data = raw[offset:offset+pk_size]
        if compressed:
            data = zlib.decompress(data)

        # Flatten to output filename (use only last part of path)
        base = filename.replace('\\', '/').split('/')[-1]
        out_path = os.path.join(out_dir, base)
        os.makedirs(out_dir, exist_ok=True)
        with open(out_path, 'wb') as out:
            out.write(data)
        print(f"  -> saved to {out_path}")
        found += 1

    if found == 0:
        print(f"\nNo files matching '{search}' found.")
    else:
        print(f"\nExtracted {found} file(s) to '{out_dir}'")

if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("Usage: python extract_dat2.py <dat_file> <search> [out_dir]")
        sys.exit(1)
    dat   = sys.argv[1]
    srch  = sys.argv[2]
    outd  = sys.argv[3] if len(sys.argv) > 3 else '.'
    extract(dat, srch, outd)
