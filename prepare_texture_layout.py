"""Bind the selected texture layout regions to the formally checked image translation."""
import argparse
import re
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT.parents[1] / 'Tools/image_text'))
from core import digest, read_json, validate_box, write_json
from translation_bridge import validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--select', required=True, type=Path,
                        help='JSON priority list of Unity texture names or anchored patterns')
    args = parser.parse_args()
    work = PROJECT / 'Work/image-review'
    source = PROJECT / 'titan-outpost_images_text.csv'
    translated = PROJECT / 'titan-outpost_images_text_translated.csv'
    report = PROJECT / 'TranslateFiles/image-text/TranslateFiles/reports/final_validation.json'
    originals, targets, _ = validate(source, translated, report)
    mapping_path = source.with_suffix('.mapping.json')
    mapping = read_json(mapping_path)
    if mapping['csv_sha256'] != digest(source.read_bytes()) or mapping['records'] != len(targets):
        raise ValueError('Formal source and coordinate mapping do not match')
    manifest = read_json(work / 'manifest.json')
    images = {row['image_id']: row for row in manifest['images']}
    entries = {}
    for row in mapping['regions']:
        image = images[row['image_id']]
        if row['sources'] != image['sources'] or row['confirmation']['status'] not in (
                'agent_visual_confirmed', 'human_confirmed'):
            raise ValueError('Texture geometry has no bound visual confirmation')
        validate_box(row['box'], image['width'], image['height'])
        position = row['csv_row'] - 1
        if not 0 <= position < len(targets):
            raise ValueError('Image translation row is out of range')
        if originals[position] != targets[position]:
            entries.setdefault(row['image_id'], []).append(dict(row, text=targets[position]))

    selected = []
    for pattern in read_json(args.select):
        regex = re.compile(pattern, re.IGNORECASE)
        for key in entries:
            names = [source['provenance']['name'] for source in images[key]['sources']]
            if key not in selected and any(regex.fullmatch(name) for name in names):
                selected.append(key)
    if not 1 <= len(selected) <= 100:
        raise ValueError(f'Expected a named subset of at most 100 unique images, got {len(selected)}')
    result = dict(schema=1, mode='texture', look='matched', status='layout_input', installed=False,
        source_sha256=digest(source.read_bytes()), translation_sha256=digest(translated.read_bytes()),
        mapping_sha256=digest(mapping_path.read_bytes()),
        entries=[entry for key in selected for entry in entries[key]],
        selected=selected, deferred=[key for key in entries if key not in selected])
    args.out.mkdir(parents=True, exist_ok=False)
    write_json(args.out / 'IMAGE_PATCH_MANIFEST.json', result)
    print(f"{len(selected)} images and {len(result['entries'])} regions selected, "
          f"{len(result['deferred'])} images deferred")


if __name__ == '__main__':
    main()
