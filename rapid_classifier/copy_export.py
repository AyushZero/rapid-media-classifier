"""Copy a reviewed selection without changing originals or overwriting outputs."""
import csv
import json
from pathlib import Path


def selection(catalog, rows):
    names = catalog.tag_paths()
    return [dict(id=row['id'], original_path=row['path'],
                 tags=[names[t] for t in catalog.assigned(row['id'])]) for row in rows]


def reserve(folder, name):
    path = folder / name
    for n in range(100000):
        candidate = path if n == 0 else path.with_name(f'{path.stem} ({n}){path.suffix}')
        try:
            return candidate, candidate.open('xb')
        except FileExistsError:
            continue
    raise OSError('Too many conflicting filenames')


def copy_selection(records, destination, cancel, progress=lambda *args: None):
    folder = Path(destination); folder.mkdir(parents=True, exist_ok=True)
    results = []
    for n, record in enumerate(records):
        if cancel.is_set(): break
        result = dict(record, exported_path='', error='')
        target = None
        try:
            source = Path(record['original_path'])
            with source.open('rb') as src:
                target, output = reserve(folder, source.name)
                with output:
                    while chunk := src.read(1024 * 1024):
                        if cancel.is_set(): raise InterruptedError('Cancelled')
                        output.write(chunk)
            result['exported_path'] = str(target)
        except Exception as exc:
            if target is not None: target.unlink(missing_ok=True)
            result['error'] = str(exc)
        results.append(result)
        progress(n + 1, len(records), Path(record['original_path']).name, 0)
    manifest, stream = reserve(folder, 'manifest.json')
    with stream:
        stream.write(json.dumps({'cancelled': cancel.is_set(), 'files': results}, ensure_ascii=False, indent=2).encode('utf-8'))
    csv_path, stream = reserve(folder, 'manifest.csv')
    import io
    with io.TextIOWrapper(stream, encoding='utf-8-sig', newline='') as text:
        writer = csv.DictWriter(text, fieldnames=['id', 'original_path', 'exported_path', 'tags', 'error'])
        writer.writeheader()
        writer.writerows(dict(r, tags=json.dumps(r['tags'], ensure_ascii=False)) for r in results)
    return results, str(manifest)
