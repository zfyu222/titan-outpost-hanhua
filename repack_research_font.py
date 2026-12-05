"""Enlarge the research description and stage the edited Unity scene."""
import argparse
from io import BytesIO
import json
from pathlib import Path

from PIL import ImageFont
import UnityPy

from repack_textures import sha256
from survey_assets import DATA, PROJECT, WORK, save_json, text_environment


def line_count(content, font, width):
    lines = 0
    for paragraph in content.split('\n'):
        line = ''
        for char in paragraph:
            if line and font.getlength(line + char) > width:
                lines += 1
                line = ''
            line += char
        lines += 1
    return lines


def build(out):
    out = out.resolve()
    if not out.is_relative_to(WORK.resolve()):
        raise ValueError('Stage under the project Work directory')
    names = ('level1', 'sharedassets0.assets', 'sharedassets1.assets')
    manifest = json.loads((PROJECT / 'Dispatch/PATCH_MANIFEST.json').read_bytes())
    hashes = {row['path']: row['sha256'] for row in manifest['files']}
    for stage in ('feedback-2026-12-05', 'runtime-feedback-2026-12-05', 'gameplay-ui-sweep-final'):
        receipt = json.loads((WORK / stage / 'local-install.json').read_bytes())
        for row in receipt['files']:
            if hashes[row['path']] != row['original_sha256']:
                raise ValueError(f"Unexpected baseline preimage at {row['path']}")
            hashes[row['path']] = row['installed_sha256']
    for name in names:
        if sha256(DATA / name) != hashes[f'{DATA.name}/{name}']:
            raise ValueError(f'Unexpected baseline hash for {name}')

    env = text_environment()
    assets = {Path(asset.name).name: asset for asset in list(env.files.values())}
    scene = assets['level1']
    controller = scene.objects[28061]
    text = scene.objects[22754]
    rect = scene.objects[15159]
    if (controller.parse_monobehaviour_head().m_Script.read().m_ClassName != 'ResearchGUI'
            or controller.read_typetree()['textField'] != {'m_FileID': 0, 'm_PathID': text.path_id}):
        raise ValueError('Research description binding changed')
    tree = text.read_typetree()
    style = tree['m_FontData']
    bounds = rect.read_typetree()
    if (style['m_FontSize'], style['m_BestFit'], style['m_Font'],
            bounds['m_SizeDelta'], bounds['m_AnchoredPosition']) != (
            32, 1, {'m_FileID': 5, 'm_PathID': 14},
            {'x': 780.0, 'y': 400.0}, {'x': 0.0, 'y': 99.0}):
        raise ValueError('Research description style or bounds changed')
    if text.save_typetree(tree) != text.get_raw_data() or rect.save_typetree(bounds) != rect.get_raw_data():
        raise ValueError('Research scene fields did not round-trip')

    size = 26
    inset_width = 740
    height = 240
    style.update(m_FontSize=size, m_BestFit=0)
    bounds['m_SizeDelta']['y'] = height
    # Preserve the original top edge, and keep the bottom above the statistics block.
    bounds['m_AnchoredPosition']['y'] += (400 - height) / 2
    font_tree = assets['sharedassets0.assets'].objects[14].read_typetree()
    font = ImageFont.truetype(BytesIO(bytes(font_tree['m_FontData'])), size)
    ascent, descent = font.getmetrics()
    measurements = []
    for path_id in range(3983, 4007):
        item = assets['sharedassets1.assets'].objects[path_id]
        if item.parse_monobehaviour_head().m_Script.read().m_ClassName != 'Researchable':
            raise ValueError(f'Unexpected research data object {path_id}')
        entry = item.read_typetree()
        # ResearchGUI appends the completion label after finishedDescription.
        for field, suffix in (('description', ''), ('finishedDescription', '\n\n研究完成')):
            lines = line_count(entry[field] + suffix, font, inset_width)
            required_height = lines * (ascent + descent + 2)
            if required_height > height:
                raise ValueError(f'Research text exceeds the description area: {path_id}/{field}')
            measurements.append(dict(path_id=path_id, title=entry['title'], field=field,
                                     estimated_lines=lines, estimated_height=required_height))

    changed = {text.path_id: text.save_typetree(tree), rect.path_id: rect.save_typetree(bounds)}
    data_dir = out / DATA.name
    data_dir.mkdir(parents=True, exist_ok=False)
    target = data_dir / 'level1'
    target.write_bytes(scene.save())
    reopened = next(iter(UnityPy.load(str(target)).files.values()))
    if set(reopened.objects) != set(scene.objects):
        raise ValueError('Scene object list changed')
    for path_id, obj in reopened.objects.items():
        if obj.get_raw_data() != changed.get(path_id, scene.objects[path_id].get_raw_data()):
            raise ValueError(f'Scene readback differs at object {path_id}')
    save_json(out / 'unity-text-report.json', dict(
        assets={'level1': dict(original=hashes[f'{DATA.name}/level1'], staged=sha256(target))},
        font_size=size, fit_width=inset_width, box_height=height, layout=measurements))
    save_json(out / 'managed-text-report.json', dict(fingerprints={}))
    print(f'Verified {len(measurements)} research text states and two scene objects')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    build(parser.parse_args().out)
