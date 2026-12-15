#!/usr/bin/env python3
"""Verify that copied core files remain identical to the validated source archive."""
from pathlib import Path
import json, hashlib, sys
root=Path(__file__).resolve().parents[1]
manifest=json.loads((root/'baseline_archive'/'SOURCE_HASHES.json').read_text(encoding='utf8'))
errors=[]
for row in manifest['files']:
    path=root/row['path']
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:
        errors.append(row['path'])
print(f"Reference verification: {len(manifest['files']) - len(errors)}/{len(manifest['files'])} original files unchanged")
if errors:
    for path in errors: print('MISMATCH:',path)
    sys.exit(1)
