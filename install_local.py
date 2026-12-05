"""Install a verified Titan Outpost build into this project's Steam junction."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from repack_textures import sha256
from survey_assets import PROJECT, WORK, save_json


def verify_game_closed(game):
    executables = {path.name.casefold() for path in game.glob('*.exe')}
    if not executables:
        raise ValueError('No installed game executable was found')
    windows = Path(os.environ['SystemRoot']) / 'System32'
    powershell = windows / 'WindowsPowerShell/v1.0/powershell.exe'
    query = "Get-CimInstance Win32_Process -ErrorAction Stop | Select-Object -ExpandProperty Name"
    result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', query],
                            check=True, text=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    running = executables.intersection(line.strip().casefold() for line in result.stdout.splitlines())
    if running:
        raise ValueError('Exit the game before installing: ' + ', '.join(sorted(running)))


def copy_replace(source, destination, expected):
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.titan-localization-', delete=False) as out:
        temporary = Path(out.name)
    try:
        shutil.copy2(source, temporary)
        if sha256(temporary) != expected:
            raise ValueError(f'Copy checksum mismatch: {source.name}')
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def install(stage):
    stage = stage.resolve()
    if not stage.is_relative_to(WORK.resolve()):
        raise ValueError('Use a checked build under the project Work directory')
    game = (PROJECT / 'Game').resolve(strict=True)
    data = stage / 'TitanOutpost_Data'
    unity = json.loads((stage / 'unity-text-report.json').read_bytes())['assets']
    managed = json.loads((stage / 'managed-text-report.json').read_text(encoding='utf-8-sig'))['fingerprints']
    if not (unity or managed) or set(managed) - {'Assembly-CSharp.dll', 'Assembly-UnityScript.dll'}:
        raise ValueError('Stage is missing a verified payload or contains an unexpected assembly')
    paths = {data / name: checks for name, checks in unity.items()}
    paths.update({data / 'Managed' / name: checks for name, checks in managed.items()})
    if set(paths) != {p for p in data.rglob('*') if p.is_file()}:
        raise ValueError('Unexpected staged payload')

    verify_game_closed(game)
    backup = stage / 'original-installation'
    receipt = stage / 'local-install.json'
    original_index = backup / 'verify-originals.json'
    if backup.exists():
        originals = json.loads(original_index.read_bytes())
    else:
        originals = None
    entries = []
    for source in sorted(paths):
        relative = source.relative_to(stage)
        destination = (game / relative).resolve(strict=True)
        if not destination.is_relative_to(game) or not source.resolve().is_relative_to(stage) or not destination.is_file():
            raise ValueError(f'Installation path escaped the bound folders: {relative}')
        key = relative.as_posix()
        current_hash = sha256(destination)
        original_hash, patch_hash = paths[source]['original'], paths[source]['staged']
        if sha256(source) != patch_hash or current_hash not in {original_hash, patch_hash}:
            raise ValueError(f'Asset changed after verification: {relative}')
        previous = backup / relative
        if originals is not None and (originals[key] != original_hash or sha256(previous) != original_hash):
            raise ValueError(f'Installation or backup changed since staging: {relative}')
        entries.append((source, destination, previous, relative, original_hash, patch_hash))
    if originals is None:
        with tempfile.TemporaryDirectory(dir=stage, prefix='.backup-') as temporary:
            pending = Path(temporary) / 'originals'
            for _, destination, _, relative, original_hash, _ in entries:
                previous = pending / relative
                previous.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(destination, previous)
                if sha256(previous) != original_hash:
                    raise ValueError(f'Original changed during backup: {destination}')
            save_json(pending / original_index.name, {relative.as_posix(): original for _, _, _, relative, original, _ in entries})
            pending.rename(backup)
    verify_game_closed(game)
    replaced = []
    try:
        for source, destination, previous, relative, original_hash, patch_hash in entries:
            current_hash = sha256(destination)
            if current_hash == patch_hash:
                continue
            if current_hash != original_hash:
                raise ValueError(f'Game file changed during installation: {relative}')
            copy_replace(source, destination, patch_hash)
            replaced.append((destination, previous, original_hash))
        if any(sha256(destination) != digest for _, destination, _, _, _, digest in entries):
            raise ValueError('Installed game file checksum mismatch')
        save_json(receipt, dict(game=str(game), backup=str(backup), files=[
            dict(path=relative.as_posix(), original_sha256=original, installed_sha256=patched)
            for _, _, _, relative, original, patched in entries]))
    except Exception as install_error:
        rollback_failures = []
        for destination, previous, digest in reversed(replaced):
            try:
                copy_replace(previous, destination, digest)
            except Exception as rollback_error:
                rollback_failures.append(f'{destination}: {rollback_error}')
        if rollback_failures:
            raise RuntimeError('Installation failed and originals need restoration: ' + ', '.join(rollback_failures)) from install_error
        raise
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', type=Path, required=True)
    print(install(parser.parse_args().stage))
