"""Build the missing gameplay UI text over a verified local Titan Outpost installation."""
import argparse
import json
from pathlib import Path
import subprocess

import UnityPy

from repack_fonts import font_changes, required_characters
from repack_textures import sha256
from survey_assets import DATA, PROJECT, WORK, save_json, text_environment


def build(out, baselines, spec_path):
    out = out.resolve()
    if not out.is_relative_to(WORK.resolve()):
        raise ValueError('Stage under the project Work directory')
    spec = json.loads(spec_path.read_bytes())
    manifest = json.loads((PROJECT / 'Dispatch/PATCH_MANIFEST.json').read_bytes())
    known = {row['path']: row['sha256'] for row in manifest['files']}
    for baseline in baselines:
        receipt = json.loads(baseline.read_bytes())
        for row in receipt['files']:
            if known[row['path']] != row['original_sha256']:
                raise ValueError(f"Baseline receipt {baseline.name} has an unexpected preimage: {row['path']}")
            known[row['path']] = row['installed_sha256']

    data_dir = out / DATA.name
    assembly = 'Managed/Assembly-CSharp.dll'
    font_files = ('sharedassets0.assets', 'resources.assets')
    names = set(spec.get('scene_text', {})) | set(font_files) | {assembly}
    for name in sorted(names):
        if sha256(DATA / name) != known[f'{DATA.name}/{name}']:
            raise ValueError(f'Unexpected baseline hash for {name}')
    data_dir.mkdir(parents=True, exist_ok=False)

    env = text_environment()
    assets = {Path(asset.name).name: asset for asset in list(env.files.values())}
    changes = {}
    texts = []
    for name, fields in spec.get('scene_text', {}).items():
        for field, entries in fields.items():
            for path, (source, target) in entries.items():
                path_id = int(path)
                obj = assets[name].objects[path_id]
                tree = obj.read_typetree()
                if tree[field] != source or obj.save_typetree(tree) != obj.get_raw_data():
                    raise ValueError(f'Unexpected field {name}#{path_id}/{field}')
                tree[field] = target
                changes.setdefault(name, {})[path_id] = obj.save_typetree(tree)
                texts.append(target)
    for group in ('managed_text', 'logs'):
        texts.extend(value if isinstance(value, str) else value['target'] if isinstance(value, dict) else value[0]
                     for entries in spec.get(group, {}).values() for value in entries.values())
    texts.extend(spec.get('orbit_names', {}).values())
    if 'orbit_prefix' in spec:
        texts.append(spec['orbit_prefix']['target'])
    codes = required_characters(texts)
    for name in font_files:
        updates = font_changes(assets[name], name, codes)
        if updates:
            changes.setdefault(name, {}).update(updates)

    checksums = {}
    for name, updates in sorted(changes.items()):
        asset = assets[name]
        target = data_dir / name
        target.write_bytes(asset.save())
        reopened = next(iter(UnityPy.load(str(target)).files.values()))
        if set(reopened.objects) != set(asset.objects):
            raise ValueError(f'Serialized objects changed in {name}')
        for path_id, obj in reopened.objects.items():
            original = asset.objects[path_id].get_raw_data()
            if obj.get_raw_data() != updates.get(path_id, original):
                raise ValueError(f'Readback differs at {name}#{path_id}')
        checksums[name] = dict(original=known[f'{DATA.name}/{name}'], staged=sha256(target))
    save_json(out / 'unity-text-report.json', dict(assets=checksums,
              updated_path_ids={name: sorted(updates) for name, updates in changes.items()}))

    target = data_dir / assembly
    target.parent.mkdir()
    subprocess.run(['pwsh', '-NoProfile', '-File', str(PROJECT / 'repack_runtime_feedback.ps1'),
                    '-Source', str(DATA / assembly), '-Destination', str(target),
                    '-SpecPath', str(spec_path.resolve())], check=True)
    save_json(out / 'managed-text-report.json', dict(fingerprints={
        target.name: dict(original=known[f'{DATA.name}/{assembly}'], staged=sha256(target))}))
    print(f'Verified {sum(map(len, changes.values()))} changed objects across {len(changes)} Unity assets')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--baseline', action='append', required=True, type=Path)
    parser.add_argument('--spec', type=Path, default=PROJECT / 'runtime_feedback.json')
    args = parser.parse_args()
    build(args.out, args.baseline, args.spec)
