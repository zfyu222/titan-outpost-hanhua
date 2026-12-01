"""Stage translated Unity assets and a managed-string patch plan."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

import UnityPy

from repack_fonts import FONT_ASSETS, font_changes, required_characters
from repack_textures import replace_texture, sha256, texture_plan
from survey_assets import DATA, PROJECT, save_json, text_environment

sys.path.insert(0, str(PROJECT.parents[1] / "Tools" / "localization"))
from workflow_resource_occurrences import ResourceResolver


def with_id(items, record_id):
    return next(item for item in items if str(item["id"]) == record_id)


def database_field(tree, path):
    collection, record_id, *parts = path
    record = with_id(tree[collection], record_id)
    if collection == "conversations":
        entry_tag, entry_id, title = parts
        if entry_tag != "entries":
            raise ValueError(f"Invalid conversation field path: {path}")
        record = with_id(record["dialogueEntries"], entry_id)
    else:
        title, = parts
    fields = record["fields"]
    # Location fields enter the Lua table in order. The last declaration of
    # Polelya Macula's ExploredDescription is the one used by the map UI.
    candidates = reversed(fields) if collection == "locations" else iter(fields)
    field = next(field for field in candidates if field["title"] == title)
    return collection, fields, field


def serialized_field(tree, path):
    parent = tree
    for part in path[:-1]:
        if isinstance(parent, list):
            parent = parent[int(part)]
        else:
            parent = parent[part.replace("~1", "/").replace("~0", "~")]
    last = int(path[-1]) if isinstance(parent, list) else path[-1].replace("~1", "/").replace("~0", "~")
    return parent, last


def checked_target(resolver, resource, source):
    if source != resolver.sources[resolver.mapping[resource]]:
        raise ValueError(f"Unexpected source at {resource}")
    target = resolver.resolve(resource, source)
    if not target.strip():
        raise ValueError(f"Empty translation at {resource}")
    return target


def apply_field(tree, resource, path, resolver, aliases):
    if path[0] in ("conversations", "actors", "items", "locations"):
        collection, fields, field = database_field(tree, path)
        source = field["value"]
        target = checked_target(resolver, resource, source)
        if field["title"] != "Name":
            field["value"] = target
        elif collection in ("actors", "items"):
            existing = [candidate for candidate in fields if candidate["title"] == "Display Name"]
            if len(existing) > 1 or (existing and existing[0]["value"]):
                raise ValueError(f"Conflicting existing display name at {resource}")
            if target != source:
                if existing:
                    existing[0]["value"] = target
                else:
                    fields.append({**field, "title": "Display Name", "value": target})
        else:
            aliases["locations"].append({"resource": resource, "source": source, "target": target})
        return
    parent, key = serialized_field(tree, path)
    source = parent[key]
    target = checked_target(resolver, resource, source)
    if key == "m_Name":
        aliases["items"].append({"resource": resource, "source": source, "target": target})
    else:
        parent[key] = target


def stage_unity(resolver, changes, destination, font_codes=frozenset(), textures=None):
    env = text_environment()
    assets = {Path(asset.name).name: asset for asset in env.files.values()}
    aliases = defaultdict(list)
    staged = {}
    textures = textures or {}
    texture_report = {}
    affected_names = set(changes) | set(textures)
    if font_codes:
        affected_names.update(FONT_ASSETS)
    for name in sorted(affected_names):
        asset = assets[name]
        expected = font_changes(asset, name, font_codes)
        by_id = changes.get(name, {})
        for path_id, fields in by_id.items():
            obj = asset.objects[path_id]
            tree = obj.read_typetree()
            original = obj.get_raw_data()
            if obj.save_typetree(tree) != original:
                raise ValueError(f"Preflight serialization mismatch for {name}#{path_id}")
            for resource, path in fields:
                apply_field(tree, resource, path, resolver, aliases)
            data = obj.save_typetree(tree)
            if data != original:
                expected[path_id] = data
        for path_id, item in textures.get(name, {}).items():
            if path_id in expected:
                raise ValueError(f"Conflicting resource edits at {name}#{path_id}")
            expected[path_id], details = replace_texture(asset.objects[path_id], item)
            texture_report.setdefault(name, []).append(details)
        if not expected:
            continue
        target = destination / "TitanOutpost_Data" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(asset.save())
        reopened = next(iter(UnityPy.load(str(target)).files.values()))
        if set(reopened.objects) != set(asset.objects):
            raise ValueError(f"Object identity changed in {name}")
        for path_id, obj in reopened.objects.items():
            expected_data = expected.get(path_id)
            if expected_data is None:
                expected_data = asset.objects[path_id].get_raw_data()
            if obj.get_raw_data() != expected_data:
                raise ValueError(f"Written asset differs at {name}#{path_id}")
        staged[name] = len(expected)
        for item in texture_report.get(name, []):
            written = reopened.objects[item['path_id']].read()
            if (list(written.image.size) != item['size'] or (written.m_MipCount or 1) != item['mip_count']
                    or len(written.get_image_data()) != item['bytes']):
                raise ValueError(f"Encoded texture failed decoded verification at {name}#{item['path_id']}")
    if texture_report:
        save_json(destination / 'unity-texture-report.json', texture_report)
    return staged, aliases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--textures", type=Path, help="Collected visual-approved image patch manifest")
    args = parser.parse_args()
    source = PROJECT / "titan-outpost_text.csv"
    translated = PROJECT / "titan-outpost_text_translated.csv"
    resolver = ResourceResolver(source, translated, mapping_path=source.with_suffix(".mapping.json"))
    changes = defaultdict(lambda: defaultdict(list))
    managed = []
    for resource, index in resolver.mapping.items():
        asset, address = resource.split("#", 1)
        if asset.endswith(".dll"):
            managed.append({
                "resource": resource, "source": resolver.sources[index], "target": resolver.targets[index],
            })
            continue
        path_id, *path = address.split("/")
        changes[Path(asset).name][int(path_id)].append((resource, path))
    destination = args.out.resolve()
    if not destination.is_relative_to(PROJECT / "Work"):
        raise ValueError("Stage the build in a new project Work directory")
    destination.mkdir(parents=True, exist_ok=False)
    textures = texture_plan(args.textures)
    font_codes = required_characters(resolver.targets)
    original_hashes = {name: sha256(DATA / name) for name in set(changes) | set(textures) | set(FONT_ASSETS)}
    staged, aliases = stage_unity(resolver, changes, destination, font_codes, textures)
    assets = {}
    for name in staged:
        if sha256(DATA / name) != original_hashes[name]:
            raise ValueError(f"Installed asset changed while building: {name}")
        assets[name] = {"original": original_hashes[name], "staged": sha256(destination / "TitanOutpost_Data" / name)}
    unhandled = set(resolver.mapping) - resolver.seen
    if unhandled != {row["resource"] for row in managed}:
        raise ValueError("Serialized text occurrences are missing")
    save_json(destination / "managed-plan.json", managed)
    save_json(destination / "display-aliases.json", dict(aliases))
    save_json(destination / "unity-text-report.json", {
        "asset_objects": staged, "assets": assets, "managed_pending": len(managed),
        "display_aliases_pending": {kind: len(values) for kind, values in aliases.items()},
    })
    print(f"Staged {sum(staged.values())} changed Unity objects across {len(staged)} asset files")


if __name__ == "__main__":
    main()
