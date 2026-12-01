"""Export display strings with asset, field and IL instruction identities."""
import json
from pathlib import Path
import re
import sys
from collections import Counter

from survey_assets import PROJECT, WORK, save_json, text_environment, walk_strings

sys.path.insert(0, str(PROJECT.parents[1] / "Tools" / "localization"))
from workflow_resource_occurrences import export_occurrences

EDITOR_PLACEHOLDERS = {
    "Alert Message", "NPC Name", "NPC Subtitle", "Quest Entry Descriptions", "Quest Description",
}


def displayable(row):
    source = row["source"]
    if not re.search(r"[A-Za-z]", source):
        return False
    if row.get("text_type") == "UnityEngine.UI.Text.m_Text":
        return source.strip() not in EDITOR_PLACEHOLDERS and not source.startswith("This is the mail body, let's check out")
    return True


def fields(asset):
    return {field["title"]: field["value"] for field in asset["fields"]}


def dialogue_records(database, resource):
    actors = {str(actor["id"]): fields(actor).get("Name", "") for actor in database["actors"]}
    for conversation in database["conversations"]:
        scene = fields(conversation)["Title"]
        for entry in conversation["dialogueEntries"]:
            values = fields(entry)
            for title, kind in (("Dialogue Text", "对白"), ("Menu Text", "对话选项")):
                yield {
                    "resource": f"{resource}/conversations/{conversation['id']}/entries/{entry['id']}/{title}",
                    "source": values.get(title, ""),
                    "group": "对话库",
                    "scene": scene,
                    "speaker": actors.get(values.get("Actor"), ""),
                    "text_type": kind,
                }
    for section, kind in (("actors", "角色"), ("items", "任务或物品"), ("locations", "地点")):
        for item in database[section]:
            values = fields(item)
            for title, value in values.items():
                if title in ("Name", "Description", "Success Description", "Failure Description", "ExploredDescription") or (
                    section == "items" and re.fullmatch(r"Entry \d+", title)
                ):
                    yield {
                        "resource": f"{resource}/{section}/{item['id']}/{title}",
                        "source": value,
                        "group": kind,
                        "scene": values.get("Name", ""),
                        "text_type": title,
                        "note": "Name 也是运行时查找键，回填必须保留原键并在展示端应用译名。" if title == "Name" else "",
                    }


def serialized_records(report):
    config = json.loads((PROJECT / "serialized_display_fields.json").read_text(encoding="utf-8"))
    env = text_environment()
    for asset in list(env.files.values()):
        for obj in asset.objects.values():
            kind = obj.type.name
            if kind not in ("MonoBehaviour", "TextMesh"):
                continue
            resource = f"TitanOutpost_Data/{Path(asset.name).name}#{obj.path_id}"
            cls = kind
            try:
                game_object = None
                if kind == "MonoBehaviour":
                    head = obj.parse_monobehaviour_head()
                    game_object = head.m_GameObject
                    if not head.m_Script.path_id:
                        continue
                    script = head.m_Script.read()
                    cls = ".".join(filter(None, (script.m_Namespace, script.m_ClassName)))
                if cls == "PixelCrushers.DialogueSystem.DialogueDatabase":
                    yield from dialogue_records(obj.read_typetree(), resource)
                    continue
                allowed = config.get(cls)
                if not allowed:
                    continue
                tree = obj.read_typetree()
                name = tree.get("m_Name", "")
                if game_object is not None and game_object.path_id:
                    try:
                        name = game_object.read().m_Name
                    except (KeyError, ValueError):
                        pass
                for path, value in walk_strings(tree):
                    pattern = ".".join("*" if isinstance(key, int) else key for key in path)
                    if pattern not in allowed:
                        continue
                    locator = "/".join(str(key).replace("~", "~0").replace("/", "~1") for key in path)
                    yield {
                        "resource": f"{resource}/{locator}", "source": value,
                        "group": "界面和场景组件", "scene": name,
                        "text_type": f"{cls}.{pattern}",
                        "note": "物品名也用于查找和存档。只在界面展示时应用译名。" if cls == "Item" and pattern == "m_Name" else "",
                    }
            except Exception as exc:
                report[(cls, type(exc).__name__, str(exc)[:160])] += 1


def main():
    failures = Counter()
    rows = list(serialized_records(failures))
    rows.extend(json.loads((WORK / "display-literals.json").read_text(encoding="utf-8-sig")))
    rows = [row for row in rows if displayable(row)]
    count = export_occurrences(rows, PROJECT / "titan-outpost_text.csv", PROJECT / "titan-outpost_text.mapping.json")
    context = {index: {k: v for k, v in row.items() if k != "source" and v} for index, row in enumerate(rows, 1)}
    save_json(PROJECT / "text_context.json", context)
    save_json(WORK / "extraction-report.json", {
        "records": count,
        "groups": Counter(row["group"] if ".dll#" not in row["resource"] else "托管代码直接界面文字" for row in rows),
        "failures": [[*key, value] for key, value in failures.most_common()],
    })
    print(f"{count} text occurrences, {sum(failures.values())} parse failures")


if __name__ == "__main__":
    main()
