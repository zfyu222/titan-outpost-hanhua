"""Apply final visual-approved textures at the original Unity Texture2D paths."""
import hashlib
import json
from pathlib import Path

from PIL import Image
from UnityPy.enums import TextureFormat
from UnityPy.export.Texture2DConverter import image_to_texture2d

from survey_assets import PROJECT, WORK


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def texture_plan(manifest_path):
    if manifest_path is None:
        return {}
    manifest_path = manifest_path.resolve()
    manifest = json.loads(manifest_path.read_bytes())
    if (manifest['status'] != 'ready_for_engine_adapter' or manifest['mode'] != 'texture'
            or manifest['visual_review']['status'] != 'static_pass' or not manifest['files']):
        raise ValueError('Apply only a collected visual-approved texture manifest')
    targets = PROJECT / 'titan-outpost_images_text_translated.csv'
    if sha256(targets) != manifest['translation_csv_sha256']:
        raise ValueError('Formal image translation changed after visual approval')
    mapping = json.loads((PROJECT / 'titan-outpost_images_text.mapping.json').read_bytes())
    sources = {}
    for region in mapping['regions']:
        for source in region['sources']:
            sources.setdefault(region['image_id'], {})[source['path']] = source
    result = {}
    for file in manifest['files']:
        image_id = file['image_id']
        patch = (manifest_path.parent / file['path']).resolve()
        if (not patch.is_relative_to(manifest_path.parent) or sha256(patch) != file['sha256']
                or file['visual_evidence']['decision']['decision'] != 'pass'):
            raise ValueError('Visual-approved texture binding changed: ' + image_id)
        for relative, source in sources[image_id].items():
            provenance = source['provenance']
            asset, path_id = provenance['asset_file'], provenance['path_id']
            if relative != f'{asset}/{path_id}.png' or Path(asset).name != asset:
                raise ValueError('Invalid Texture2D source identity: ' + relative)
            original = WORK / 'exported-images' / relative
            if sha256(original) != source['file_sha256']:
                raise ValueError('Original image snapshot changed: ' + relative)
            changes = result.setdefault(asset, {})
            if path_id in changes:
                raise ValueError('Multiple edits to the same Texture2D: ' + relative)
            changes[path_id] = dict(original=original, patch=patch, provenance=provenance, image_id=image_id)
    return result


def replace_texture(obj, item):
    texture = obj.read()
    provenance = item['provenance']
    size = (provenance['width'], provenance['height'])
    if obj.type.name != 'Texture2D' or (texture.m_Width, texture.m_Height) != size or texture.m_Name != provenance['name']:
        raise ValueError(f'Texture identity changed at {obj.path_id}')
    source = texture.image.convert('RGBA')
    with Image.open(item['original']) as original:
        if source.size != original.size or source.tobytes() != original.convert('RGBA').tobytes():
            raise ValueError(f'Installed texture differs from the original snapshot at {obj.path_id}')
    with Image.open(item['patch']) as patch_file:
        image = patch_file.convert('RGBA')
    if image.size != size:
        raise ValueError('Patched image dimensions changed')

    original_format = TextureFormat(texture.m_TextureFormat)
    mips = texture.m_MipCount or 1
    encoded = []
    for level in range(mips):
        dimensions = (max(1, size[0] >> level), max(1, size[1] >> level))
        mip = image if level == 0 else image.resize(dimensions, Image.Resampling.LANCZOS)
        data, fmt = image_to_texture2d(mip, original_format, obj.platform, texture.m_PlatformBlob)
        if fmt != original_format and (original_format.name, fmt.name) not in {
            ('DXT1Crunched', 'DXT1'), ('DXT5Crunched', 'DXT5'),
        }:
            raise ValueError(f'Unsupported texture conversion {original_format.name} to {fmt.name}')
        encoded.append(data)
    texture.image_data = b''.join(encoded)
    texture.m_CompleteImageSize = len(texture.image_data)
    texture.m_TextureFormat = int(fmt)
    if texture.m_StreamData is not None:
        texture.m_StreamData.path = ''
        texture.m_StreamData.offset = texture.m_StreamData.size = 0
    data = obj.save_typetree(texture)
    return data, dict(path_id=obj.path_id, image_id=item['image_id'], size=list(size),
        mip_count=mips, original_format=original_format.name, format=fmt.name, bytes=len(texture.image_data))
