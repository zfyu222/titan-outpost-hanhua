"""Inventory Titan Outpost display text and export candidate image assets."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import UnityPy
from UnityPy.helpers.TypeTreeGenerator import TypeTreeGenerator
from UnityPy.helpers.TypeTreeNode import TypeTreeNode

PROJECT = Path(__file__).resolve().parent
DATA = PROJECT / "Game" / "TitanOutpost_Data"
WORK = PROJECT / "Work"
ASSETS = sorted(
    f for f in DATA.iterdir()
    if f.suffix == ".assets" or re.fullmatch(r"level\d+", f.name)
)
GENERATED_TEXTURE = re.compile(
    r"^(?:Lightmap-|ReflectionProbe-|unity_builtin|Font Texture)|(?:_normal|_nrm|_normalmap)$",
    re.IGNORECASE,
)


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def walk_strings(value, path=()):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk_strings(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_strings(child, (*path, index))
    elif isinstance(value, str) and re.search(r"[A-Za-z]", value):
        yield path, value


class TitanTypeTreeGenerator(TypeTreeGenerator):
    def get_nodes_up(self, assembly, fullname):
        key = (assembly, fullname)
        if key in self.cache:
            return self.cache[key]
        root = super().get_nodes_up(assembly, fullname)
        # The generator labels managed string[] as string, although its Array
        # element is itself a string. Unity stores these as counted vectors.
        corrected = False
        for node in root.traverse():
            if node.m_Type != "string" or len(node.m_Children) != 1:
                continue
            array = node.m_Children[0]
            if array.m_Type == "Array" and len(array.m_Children) == 2 and array.m_Children[1].m_Type == "string":
                node.m_Type = "vector"
                corrected = True
        if corrected:
            # Rebuild the native reader's tables after changing a node type.
            self.cache[key] = TypeTreeNode.from_list([
                TypeTreeNode(n.m_Level, n.m_Type, n.m_Name, n.m_ByteSize, n.m_Version, m_MetaFlag=n.m_MetaFlag)
                for n in root.traverse()
            ])
        return self.cache[key]


def text_environment():
    env = UnityPy.load(*(str(path) for path in ASSETS))
    env.typetree_generator = TitanTypeTreeGenerator("2017.4.40f1")
    env.typetree_generator.load_local_dll_folder(str(DATA / "Managed"))
    return env


def survey_text():
    env = text_environment()
    fields = defaultdict(dict)
    errors = Counter()
    classes = Counter()
    for asset in list(env.files.values()):
        for obj in asset.objects.values():
            if obj.type.name != "MonoBehaviour":
                continue
            cls = "unresolved"
            try:
                script_ref = obj.parse_monobehaviour_head().m_Script
                if not script_ref.path_id:
                    continue
                script = script_ref.read()
                cls = ".".join(filter(None, (script.m_Namespace, script.m_ClassName)))
                classes[cls] += 1
                if classes[cls] > 12:
                    continue
                if script.m_AssemblyName not in (
                    "Assembly-CSharp.dll", "Assembly-CSharp-firstpass.dll",
                    "Assembly-UnityScript.dll", "UnityEngine.UI.dll",
                ):
                    continue
                tree = obj.read_typetree()
                for path, sample in walk_strings(tree):
                    pattern = ".".join("*" if isinstance(key, int) else key for key in path)
                    row = fields[cls].setdefault(pattern, [0, []])
                    row[0] += 1
                    if len(row[1]) < 4 and sample not in row[1]:
                        row[1].append(sample[:300])
            except Exception as exc:
                errors[(cls, type(exc).__name__, str(exc)[:160])] += 1
    save_json(WORK / "serialized-fields.json", {
        "classes": dict(classes), "fields": fields,
        "errors": [[*key, count] for key, count in errors.most_common()],
    })
    print(f"{len(classes)} classes, {sum(errors.values())} parse failures")


def export_images():
    out = WORK / "exported-images"
    out.mkdir(exist_ok=True)
    provenance = {}
    errors = []
    excluded = []
    for path in ASSETS:
        env = UnityPy.load(str(path))
        for obj in env.objects:
            if obj.type.name != "Texture2D":
                continue
            name = ""
            try:
                texture = obj.read()
                name = texture.m_Name
                if min(texture.m_Width, texture.m_Height) < 8 or GENERATED_TEXTURE.search(name):
                    excluded.append([path.name, obj.path_id, name, texture.m_Width, texture.m_Height])
                    continue
                image = texture.image
                relative = f"{path.name}/{obj.path_id}.png"
                target = out / relative
                target.parent.mkdir(exist_ok=True)
                image.save(target)
                provenance[relative] = {
                    "asset_file": path.name, "path_id": obj.path_id, "name": name,
                    "width": image.width, "height": image.height,
                }
            except Exception as exc:
                errors.append([path.name, obj.path_id, name, str(exc)])
    save_json(WORK / "image-provenance.json", provenance)
    save_json(WORK / "image-export-report.json", {
        "exported": len(provenance), "excluded": excluded, "errors": errors,
    })
    print(f"{len(provenance)} exported, {len(excluded)} excluded, {len(errors)} failures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("text", "images"))
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True)
    if args.mode == "text":
        survey_text()
    else:
        export_images()
