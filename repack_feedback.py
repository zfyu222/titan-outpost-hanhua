"""Stage the character-creation and door-prompt hotfix over a verified v1.0 install."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import subprocess

from PIL import ImageFont
import UnityPy

from repack_fonts import required_characters, updated_font
from repack_textures import sha256
from survey_assets import DATA, PROJECT, WORK, save_json, text_environment


def change_trait(asset, path_id, font):
    obj = asset.objects[path_id]
    head = obj.parse_monobehaviour_head()
    go = head.m_GameObject.read()
    reference, = [c.component.deref() for c in go.m_Component if c.component.type.name == 'RectTransform']
    rect = reference.read()
    row = rect.m_Father.read()
    if (go.m_Name != 'Explanation' or head.m_Script.read().m_ClassName != 'Text'
            or row.m_Father.read().m_GameObject.read().m_Name != 'TraitsList' or row.m_SizeDelta.x != 900):
        raise ValueError(f'Unexpected trait hierarchy at {asset.name}#{path_id}')
    tree = obj.read_typetree()
    style = tree['m_FontData']
    if (style['m_FontSize'], style['m_BestFit'], style['m_MinSize'], style['m_HorizontalOverflow'],
            rect.m_SizeDelta.x, rect.m_AnchoredPosition.x) != (24, 1, 1, 0, -235, 62.5):
        raise ValueError(f'Unexpected original trait style at {asset.name}#{path_id}')
    if obj.save_typetree(tree) != obj.get_raw_data():
        raise ValueError('Trait serialization changed')
    style.update(m_FontSize=20, m_BestFit=0)
    rect_tree = reference.read_typetree()
    raw_rect = reference.get_raw_data()
    if reference.save_typetree(rect_tree) != raw_rect:
        raise ValueError('Trait rectangle serialization changed')
    # Keep the left edge fixed and give the long descriptions more room on the right.
    rect_tree['m_SizeDelta'].update(x=-195, y=row.m_SizeDelta.y - 10)
    rect_tree['m_AnchoredPosition']['x'] = 82.5

    # Measure actual glyph advances with a slightly narrower line than the Unity rectangle.
    # Unity's line breaking and perspective scaling are still checked in game.
    ascent, descent = font.getmetrics()
    lines = 0
    for paragraph in tree['m_Text'].splitlines():
        line = ''
        for char in paragraph:
            if line and font.getlength(line + char) > 680:
                lines += 1
                line = ''
            line += char
        lines += 1
    if lines * (ascent + descent + 2) > rect_tree['m_SizeDelta']['y']:
        raise ValueError(f'Trait description does not fit at {asset.name}#{path_id}: {lines} lines')
    return {path_id: obj.save_typetree(tree), reference.path_id: reference.save_typetree(rect_tree)}, lines


def change_door(asset, spec):
    path_id, event_index, target, source, translated = spec
    obj = asset.objects[path_id]
    tree = obj.read_typetree()
    call, = tree['m_Delegates'][event_index]['callback']['m_PersistentCalls']['m_Calls']
    argument = call['m_Arguments']
    if (call['m_MethodName'] != 'ShowLine' or call['m_Target'] != {'m_FileID': 0, 'm_PathID': target}
            or argument['m_StringArgument'] != source or obj.save_typetree(tree) != obj.get_raw_data()):
        raise ValueError(f'Unexpected door event at {asset.name}#{path_id}')
    argument['m_StringArgument'] = translated
    return {path_id: obj.save_typetree(tree)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(WORK.resolve()):
        raise ValueError('Stage under the project Work directory')
    out.mkdir(parents=True, exist_ok=False)
    spec = json.loads((PROJECT / 'feedback_ui.json').read_bytes())
    release = json.loads((PROJECT / 'Dispatch/PATCH_MANIFEST.json').read_bytes())
    base_hashes = {row['path']: row['sha256'] for row in release['files']}
    font_asset = 'sharedassets0.assets'
    names = set(spec['door_prompts']) | set(spec['trait_text_ids']) | {font_asset}
    assembly = 'Managed/Assembly-CSharp.dll'
    for name in names | {assembly}:
        if sha256(DATA / name) != base_hashes['TitanOutpost_Data/' + name]:
            raise ValueError(f'Expected v1.0 bytes at {name}')

    env = text_environment()
    assets = {Path(asset.name).name: asset for asset in list(env.files.values())}
    font_obj = assets[font_asset].objects[14]
    font_tree = font_obj.read_typetree()
    if font_tree['m_Name'] != 'Jupiter' or font_obj.save_typetree(font_tree) != font_obj.get_raw_data():
        raise ValueError('Expected original patched Jupiter font')
    codes = required_characters([*spec['avatar_labels'].values(), *(row[-1] for row in spec['door_prompts'].values())])
    changes = {}
    if updated_font(font_tree, codes):
        changes[font_asset] = {14: font_obj.save_typetree(font_tree)}
    font = ImageFont.truetype(BytesIO(bytes(font_tree['m_FontData'])), 20)
    layout = {}
    for name, ids in spec['trait_text_ids'].items():
        layout[name] = {}
        for path_id in ids:
            edited, lines = change_trait(assets[name], path_id, font)
            changes.setdefault(name, {}).update(edited)
            layout[name][path_id] = lines
    for name, row in spec['door_prompts'].items():
        changes[name] = change_door(assets[name], row)

    data_dir = out / 'TitanOutpost_Data'
    data_dir.mkdir()
    checksums = {}
    for name, updates in sorted(changes.items()):
        asset = assets[name]
        target = data_dir / name
        target.write_bytes(asset.save())
        reopened = next(iter(UnityPy.load(str(target)).files.values()))
        if set(reopened.objects) != set(asset.objects):
            raise ValueError(f'Serialized objects changed in {name}')
        for path_id, obj in reopened.objects.items():
            old = asset.objects[path_id].get_raw_data()
            if obj.get_raw_data() != updates.get(path_id, old):
                raise ValueError(f'Readback differs at {name}#{path_id}')
        checksums[name] = dict(original=base_hashes['TitanOutpost_Data/' + name], staged=sha256(target))
    save_json(out / 'unity-text-report.json', dict(assets=checksums, trait_layout_estimated_lines=layout))

    target = data_dir / assembly
    target.parent.mkdir()
    subprocess.run(['pwsh', '-NoProfile', '-File', str(PROJECT / 'repack_feedback_avatar.ps1'),
                    '-Source', str(DATA / assembly), '-Destination', str(target)], check=True)
    save_json(out / 'managed-text-report.json', dict(fingerprints={target.name: {
        'original': base_hashes['TitanOutpost_Data/' + assembly], 'staged': sha256(target)}}))
    print(f'Staged {sum(map(len, changes.values()))} changed Unity objects across {len(changes)} files')


if __name__ == '__main__':
    main()
