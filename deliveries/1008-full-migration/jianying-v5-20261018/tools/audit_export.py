"""Independent data/structure audit of the 1008 v5 Jianying export.

Expected text comes from the frozen source-v5 dynamic plan and native title XML,
not from converted-text.json or the export builder. This is not a Jianying
client, and passing this audit does not establish client import/render success.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

from jypack_io import Archive

WORK = Path(__file__).resolve().parents[1]
ORIGINAL = Path('/workspace/reference-materials/cross-cultural-animation/main-cf07899b/files/视频成片/1012/10月8日 (1).jypack')
ORIGINAL_TEMPLATE = WORK / 'source-original/Timelines/0BA88425-43CF-4389-9C3B-44844E167186/template.json'
PICTURE_ID = '08DB6809-BC5A-417c-A7CB-748E7422E96C'
FPS = 30
FRAME_COUNT = 12703


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def drafts(draft, address='root'):
    yield address, draft
    for material in draft.get('materials', {}).get('drafts', []):
        if isinstance(material.get('draft'), dict):
            yield from drafts(material['draft'], address + '/' + material['id'])


def segments(draft):
    for address, body in drafts(draft):
        for track in body.get('tracks', []):
            for segment in track.get('segments', []):
                yield address, track, segment


def flat_differences(before, after, path=''):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            at = path + '/' + key
            if key not in before or key not in after:
                yield at, before.get(key, '<absent>'), after.get(key, '<absent>')
            else:
                yield from flat_differences(before[key], after[key], at)
    elif before != after:
        yield path, before, after


def check_report(errors, **details):
    return {'passed': not errors, 'error_count': len(errors), 'errors': errors[:500], **details}


def native_application_resource(value):
    """Known original app/effect dependencies, distinct from project media."""
    value = value.replace('\\', '/')
    return ('/JianyingPro/Apps/' in value and any(x in value for x in
             ('/Resources/audiosami/', '/Resources/DefaultAdjustBundle/'))
            or '/JianyingPro/User Data/Cache/effect/' in value)


def application_dependencies(value, location='root'):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            at = location + '/' + key
            if isinstance(child, str) and child and (key == 'path' or key.endswith('_path')) and native_application_resource(child):
                found.append({'location': at, 'path': child, 'owner_object': value})
            elif isinstance(child, (dict, list)):
                found.extend(application_dependencies(child, at))
    elif isinstance(value, list):
        for i, child in enumerate(value):
            found.extend(application_dependencies(child, location + '/' + str(i)))
    return found


def sha_file(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def sha_entry(archive, name):
    result = hashlib.sha256()
    for block in archive.iter_bytes(name):
        result.update(block)
    return result.hexdigest()


def native_expected(source):
    """Read per-language intervals and each actual native item, including LF."""
    data = load(source / 'notes-v5/title_data.json')
    plan = load(source / 'notes-v5/dynamic-plan.json')
    original = {x['segment_id']: x for x in data['titles']}
    result = []
    for title in plan['titles']:
        native = original[title['segment_id']]
        items = ET.fromstring(native['native_title_xml']).findall('item')
        groups = {g['language']: g for g in native['language_groups']}
        for group in title['language_groups']:
            for index in groups[group['language']]['native_item_indices']:
                content = items[index].find('content')
                for interval in group['intervals']:
                    result.append({'source_segment_id': title['segment_id'],
                                   'native_item_index': index,
                                   'language': group['language'],
                                   'text': content.text or '',
                                   'start': interval['global_start_frame'],
                                   'end': interval['global_end_frame_exclusive'],
                                   'fill': interval['fill'],
                                   'outline': interval['outline']})
    return result, data


def frame(timecode):
    if ':' not in timecode:
        return int(timecode)
    h, m, s = timecode.split(':')
    return round((int(h) * 3600 + int(m) * 60 + float(s)) * FPS)


def properties(element):
    return {x.get('name'): x.text or '' for x in element.findall('property')}


def native_xml_records(source):
    """Independently inspect the actual active MLT sequence and merge cuts."""
    tree = ET.parse(source / '1008_双语字幕_v5.kdenlive').getroot()
    objects = {x.get('id'): x for x in tree if x.get('id')}
    uuid = properties(objects['main_bin'])['kdenlive:docproperties.activetimeline']
    active = next(x for x in tree.findall('tractor') if properties(x).get('kdenlive:uuid') == uuid)
    found = []
    audio = []
    visible_playlist_ids = set()
    for layer in active.findall('track'):
        child = objects[layer.get('producer')]
        if child.tag != 'tractor':
            continue
        for track in child.findall('track'):
            playlist = objects.get(track.get('producer'))
            if playlist is None or playlist.tag != 'playlist':
                continue
            if track.get('hide') not in ('video', 'both'):
                visible_playlist_ids.add(playlist.get('id'))
            if track.get('hide') == 'video' and layer.get('hide') != 'both':
                for entry in playlist.findall('entry'):
                    producer = objects[entry.get('producer')]
                    resource = properties(producer).get('resource')
                    if resource:
                        audio.append({'playlist': playlist.get('id'), 'resource': resource,
                                      'in': frame(entry.get('in', '0')),
                                      'end_exclusive': frame(entry.get('out', '0')) + 1})
    for ident in visible_playlist_ids:
        cursor = 0
        for cut in objects[ident]:
            if cut.tag == 'blank':
                cursor += frame(cut.get('length'))
            elif cut.tag == 'entry':
                duration = frame(cut.get('out', '0')) - frame(cut.get('in', '0')) + 1
                info = properties(objects[cut.get('producer')])
                if info.get('mlt_service') == 'kdenlivetitle':
                    sid = info.get('kdenlive:v5_source_segment_id') or info.get('kdenlive:original_clip_id')
                    for index, item in enumerate(ET.fromstring(info['xmldata']).findall('item')):
                        if item.get('type') != 'QGraphicsTextItem':
                            continue
                        content = item.find('content')
                        palette = {'0,0,0,255': 'black', '255,255,255,255': 'white'}
                        found.append({'source_segment_id': sid, 'native_item_index': index,
                                      'text': content.text or '', 'start': cursor, 'end': cursor + duration,
                                      'fill': palette.get(content.get('font-color'), content.get('font-color')),
                                      'outline': palette.get(content.get('font-outline-color'), content.get('font-outline-color'))})
                cursor += duration
    grouped = defaultdict(list)
    for row in found:
        grouped[tuple(row[k] for k in ('source_segment_id', 'native_item_index', 'text', 'fill', 'outline'))].append(row)
    merged = []
    for rows in grouped.values():
        for row in sorted(rows, key=lambda x: (x['start'], x['end'])):
            if merged and all(merged[-1][k] == row[k] for k in ('source_segment_id', 'native_item_index', 'text', 'fill', 'outline')) and merged[-1]['end'] == row['start']:
                merged[-1]['end'] = row['end']
            else:
                merged.append(dict(row))
    metadata = properties(active)
    return merged, {'visible_playlists': len(visible_playlist_ids), 'raw_title_item_cuts': len(found),
                    'maxduration': metadata.get('kdenlive:maxduration'),
                    'zoneout': metadata.get('kdenlive:sequenceproperties.zoneout'), 'audio_entries': audio,
                    'tractor_out_is_not_used_for_duration': True}


def record_key(row, provenance=False):
    keys = ('text', 'start', 'end', 'fill', 'outline')
    if provenance:
        keys = ('source_segment_id', 'native_item_index') + keys
    return tuple(row[k] for k in keys)


def audit(package, source, audio_source):
    archive = Archive(package)
    checks = {}
    checks['container_crc32'] = {'passed': True, **archive.verify()}
    checks['container_crc32']['passed'] = archive.signature in ('JY', 'PK')
    if archive.signature == 'PK':
        with zipfile.ZipFile(package) as standard:
            standard_names = standard.namelist()
        expected_names = [entry.name for entry in archive.entries]
        checks['standard_zip_filename_decoding'] = check_report(
            [] if standard_names == expected_names else ['Conventional ZIP filename decoding differs from exact project paths.'],
            filename_count=len(standard_names))
    old_archive = Archive(ORIGINAL)
    media_suffixes = {'.mp4', '.mov', '.mkv', '.avi', '.jpg', '.jpeg', '.png', '.webp',
                      '.bmp', '.gif', '.wav', '.mp3', '.aac', '.m4a', '.flac', '.ttf', '.otf', '.ttc'}
    media_errors, compared_media = [], 0
    for entry in old_archive.entries:
        if PurePosixPath(entry.name).suffix.lower() not in media_suffixes:
            continue
        if entry.name == 'draft_cover.jpg':
            continue
        compared_media += 1
        new_entry = archive.by_name.get(entry.name)
        if new_entry is None or (new_entry.size, new_entry.crc32) != (entry.size, entry.crc32):
            media_errors.append({'entry': entry.name, 'reason': 'Original media/font payload removed or size/CRC changed.'})
    checks['original_media_and_fonts_retained'] = check_report(media_errors, compared_original_media_files=compared_media,
                                                              comparison='Original uncompressed size and CRC32; all exported bytes independently decompressed and CRC-checked above.')
    cover_source = WORK / 'added-media/draft_cover.jpg'
    cover_source_hash = sha_file(cover_source)
    cover_package_hash = sha_entry(archive, 'draft_cover.jpg') if 'draft_cover.jpg' in archive.by_name else None
    checks['updated_project_cover'] = check_report(
        [] if cover_package_hash == cover_source_hash else ['New project cover is absent or differs from added-media source JPEG.'],
        source_jpeg_sha256=cover_source_hash, packaged_jpeg_sha256=cover_package_hash,
        purpose='Explicit new project thumbnail; excluded from unchanged original film media comparison.')
    body = json.loads(archive.read('draft_content.json'))
    original = load(ORIGINAL_TEMPLATE)
    all_drafts = list(drafts(body))
    all_segments = list(segments(body))
    expected, source_data = native_expected(source)
    xml_expected, native_evidence = native_xml_records(source)
    delta_a = Counter(record_key(x, True) for x in expected)
    delta_b = Counter(record_key(x, True) for x in xml_expected)
    source_errors = []
    if delta_a != delta_b or len(expected) != 363:
        source_errors.append('Plan/native XML item expectations differ from actual active source Kdenlive cuts.')
    if native_evidence['maxduration'] != str(FRAME_COUNT) or native_evidence['zoneout'] != str(FRAME_COUNT):
        source_errors.append('Actual active Kdenlive duration metadata differs from 12703.')
    if native_evidence['audio_entries'] != [{'playlist': 'playlist0', 'resource': 'media/1008-original-mix.wav', 'in': 0, 'end_exclusive': FRAME_COUNT}]:
        source_errors.append('Actual active Kdenlive audio differs from single untrimmed original mix.')
    checks['independent_source_agreement'] = check_report(
        source_errors,
        plan_expected_items=len(expected), actual_native_merged_items=len(xml_expected),
        native_sequence=native_evidence, source_title_data_sha256=sha_file(source / 'notes-v5/title_data.json'),
        source_dynamic_plan_sha256=sha_file(source / 'notes-v5/dynamic-plan.json'))

    errors = []
    content_names = [e.name for e in archive.entries if re.search(r'(^|/)draft_(?:content|info)\.json(?:\.bak)?$', e.name)]
    embedded_by_id = {d.get('id'): d for _, d in all_drafts}
    content_states = []
    for name in content_names:
        try:
            value = json.loads(archive.read(name))
            if not isinstance(value, dict) or not isinstance(value.get('tracks'), list) or not isinstance(value.get('materials'), dict):
                raise ValueError('not a draft schema')
            if name.startswith('subdraft/'):
                wanted = embedded_by_id.get(value.get('id'))
                if wanted != value:
                    errors.append({'entry': name, 'reason': 'Standalone nested draft differs from embedded draft with same id.'})
            elif value != body:
                errors.append({'entry': name, 'reason': 'Root/timeline/backup draft differs from root.'})
            content_states.append({'name': name, 'plaintext': True, 'id': value.get('id')})
        except (ValueError, UnicodeError, TypeError) as exc:
            errors.append({'entry': name, 'reason': str(exc)})
    for entry in archive.entries:
        if entry.name.endswith('/template.json'):
            if json.loads(archive.read(entry.name)) != body:
                errors.append({'entry': entry.name, 'reason': 'Timeline template differs from root.'})
    for _, parent in all_drafts:
        for material in parent.get('materials', {}).get('drafts', []):
            path = material.get('draft_file_path', '')
            if path and isinstance(material.get('draft'), dict):
                if path not in archive.by_name:
                    errors.append({'entry': path, 'reason': 'Embedded draft standalone path missing.'})
                elif json.loads(archive.read(path)) != material['draft']:
                    errors.append({'entry': path, 'reason': 'Embedded draft_file_path contents differ.'})
    for required in ('draft_content.json', 'draft_content.json.bak'):
        if required not in content_names:
            errors.append({'entry': required, 'reason': 'Required main draft/backup missing.'})
    if 'Timelines/project.json' in archive.by_name:
        project = json.loads(archive.read('Timelines/project.json'))
        if project.get('main_timeline_id') != body.get('id'):
            errors.append({'reason': 'Project main_timeline_id differs from root id.'})
        for name in ('Timelines/project.json.bak',):
            if name in archive.by_name and json.loads(archive.read(name)) != project:
                errors.append({'entry': name, 'reason': 'Timeline project backup differs from current project.'})
        metadata = json.loads(archive.read('draft_meta_info.json'))
        if metadata.get('draft_id') != project.get('id') or metadata.get('draft_name') != body.get('name') or metadata.get('tm_duration') != body.get('duration'):
            errors.append({'reason': 'Project metadata id/name/duration differ from current project.'})
    if 'timeline_layout.json' in archive.by_name:
        layout = json.loads(archive.read('timeline_layout.json'))
        active_id = layout.get('activeTimeline') or layout.get('activeTimelineId')
        if active_id and active_id != body.get('id'):
            errors.append({'reason': 'Active timeline layout id differs from root id.'})
    checks['plaintext_drafts_and_consistency'] = check_report(errors, draft_file_count=len(content_names),
                                                            embedded_draft_count=len(all_drafts) - 1, files=content_states)

    old_dependencies = application_dependencies(original)
    new_dependencies = application_dependencies(body)
    dependency_key = lambda x: (x['path'], json.dumps(x['owner_object'], sort_keys=True, ensure_ascii=False))
    old_dep_counts = Counter(dependency_key(x) for x in old_dependencies)
    new_dep_counts = Counter(dependency_key(x) for x in new_dependencies)
    dependency_errors = [] if old_dep_counts == new_dep_counts else ['Native application resource paths/owning parameters differ from source.']
    checks['unchanged_native_application_resources'] = check_report(
        dependency_errors, reference_count=len(new_dependencies),
        paths=[{'path': path, 'references': count} for path, count in Counter(x['path'] for x in new_dependencies).items()],
        locally_resolved_or_client_verified=False,
        scope='These unchanged original Jianying application/effect dependencies are external to the archive; local client resources are required. This check validates preservation, not successful effect rendering.')

    errors, paths = [], []
    def inspect_paths(value, location):
        if isinstance(value, dict):
            for key, child in value.items():
                at = location + '/' + key
                if isinstance(child, str) and child and (key == 'path' or key.endswith('_path')):
                    # URL references and material folder selectors are not media files.
                    if key not in ('folder_path', 'root_path') and not child.startswith(('http://', 'https://')) and not native_application_resource(child):
                        paths.append((at, child))
                if key in ('content', 'base_content') and isinstance(child, str) and child.startswith('{'):
                    try:
                        inspect_paths(json.loads(child), at + '(JSON)')
                    except ValueError:
                        pass
                else:
                    inspect_paths(child, at)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                inspect_paths(child, location + '/' + str(i))
    inspect_paths(body, 'root')
    for location, name in paths:
        if name not in archive.by_name and not any(e.name.startswith(name.rstrip('/') + '/') for e in archive.entries):
            errors.append({'location': location, 'path': name, 'reason': 'Nonempty project asset/font/draft path is not an exact packaged entry.'})
    checks['asset_and_font_paths'] = check_report(errors, checked_path_fields=len(paths), unique_paths=len({x[1] for x in paths}))

    errors = []
    registry = {}
    for _, draft in all_drafts:
        for material_list in draft.get('materials', {}).values():
            if isinstance(material_list, list):
                for material in material_list:
                    if isinstance(material, dict) and material.get('id'):
                        registry[material['id']] = material
    ids = [s.get('id') for _, _, s in all_segments]
    for ident, count in Counter(ids).items():
        if not ident or count > 1:
            errors.append({'segment_id': ident, 'reason': f'Empty or duplicate segment id ({count}).'})
    reference_count = 0
    for address, track, segment in all_segments:
        for key in ('material_id', 'extra_material_refs', 'keyframe_refs'):
            refs = segment.get(key, [])
            refs = [refs] if isinstance(refs, str) else refs
            for ident in refs:
                reference_count += 1
                if ident and ident not in registry:
                    errors.append({'draft': address, 'segment': segment.get('id'), 'field': key, 'missing_id': ident})
    checks['material_references'] = check_report(errors, checked_references=reference_count, global_material_ids=len(registry))

    # Original imported names carry a numeric import suffix. Resolve from the
    # original archive independently of the builder's material-path map.
    source_aliases = defaultdict(list)
    for entry in old_archive.entries:
        filename = PurePosixPath(entry.name).name
        source_aliases[re.sub(r'_\d+(?=\.[^.]+$)', '', filename)].append(entry.name)
    errors, comparisons, invalidated, freeze_comparisons = [], [], [], []
    for address, old_draft in drafts(original):
        for group in ('videos', 'audios'):
            for material in old_draft.get('materials', {}).get(group, []):
                freeze_path = material.get('freeze', {}).get('source_material_path', '')
                if freeze_path:
                    freeze_candidates = [freeze_path] if freeze_path in old_archive.by_name else source_aliases[PurePosixPath(freeze_path.replace('\\', '/')).name]
                    actual_freeze = registry.get(material['id'], {}).get('freeze', {}).get('source_material_path')
                    freeze_comparisons.append({'material_id': material['id'], 'old_source_path': freeze_path, 'new_path': actual_freeze})
                    if len(freeze_candidates) != 1 or actual_freeze != freeze_candidates[0]:
                        errors.append({'material_id': material['id'], 'reason': 'Freeze source media path does not identify its original packaged video.',
                                       'expected_candidates': freeze_candidates, 'actual_path': actual_freeze})
                old_path = material.get('path', '')
                if not old_path:
                    continue
                actual_path = registry.get(material['id'], {}).get('path')
                if old_path.startswith('Resources/combination/'):
                    invalidated.append({'material_id': material['id'], 'old_path': old_path, 'new_path': actual_path})
                    if actual_path != '':
                        errors.append({'material_id': material['id'], 'reason': 'Original compiled compound cache remains active; it may include removed titles or old layout.'})
                    continue
                candidates = [old_path] if old_path in old_archive.by_name else source_aliases[PurePosixPath(old_path.replace('\\', '/')).name]
                if len(candidates) != 1 or actual_path != candidates[0]:
                    errors.append({'material_id': material['id'], 'source_path': old_path, 'original_archive_candidates': candidates,
                                   'actual_path': actual_path, 'reason': 'Native media reference does not point to its uniquely identified original packaged asset.'})
                comparisons.append({'material_id': material['id'], 'source_path': old_path, 'packaged_path': actual_path})
    for _, draft in all_drafts:
        for composition in draft.get('materials', {}).get('drafts', []):
            if composition.get('precompile_combination') is not False:
                errors.append({'material_id': composition.get('id'), 'reason': 'Compound precompile flag must be false for editable nested drafts.'})
    checks['native_media_identity_and_compound_cache_invalidation'] = check_report(
        errors, original_media_references_checked=len(comparisons), invalidated_original_caches=invalidated,
        freeze_source_media_references=freeze_comparisons,
        cache_regeneration_in_client_verified=False)

    errors = []
    actual_text = []
    text_font_paths = set()
    colours = {'#000000': 'black', '#FFFFFF': 'white'}
    for address, track, segment in all_segments:
        if track.get('type') != 'text':
            continue
        material = registry[segment['material_id']]
        text_font_paths.add(material.get('font_path', ''))
        content = json.loads(material['content'])
        timerange = segment.get('target_timerange', {})
        start_us, duration_us = timerange.get('start', 0), timerange.get('duration', 0)
        start, end = round(start_us * FPS / 1e6), round((start_us + duration_us) * FPS / 1e6)
        if abs(start_us - start * 1e6 / FPS) > 1.01 or abs(start_us + duration_us - end * 1e6 / FPS) > 1.01 or end <= start:
            errors.append({'segment': segment['id'], 'reason': 'Text boundary not on source frame grid within 1 microsecond.', 'range': timerange})
        fill = colours.get(material.get('text_color', '').upper())
        outline = colours.get(material.get('border_color', '').upper())
        for style in content.get('styles', []):
            if style.get('font', {}).get('path') != material.get('font_path'):
                errors.append({'segment': segment['id'], 'reason': 'Rich text font path differs from material font path.'})
            solid = style.get('fill', {}).get('content', {}).get('solid', {})
            rgb = solid.get('color')
            expected_rgb = [0, 0, 0] if fill == 'black' else [1, 1, 1]
            if rgb != expected_rgb or solid.get('alpha', 1) != 1 or style.get('fill', {}).get('alpha', 1) != 1:
                errors.append({'segment': segment['id'], 'reason': 'Rich text fill/alpha differs from text_color or is not opaque black/white.', 'rgb': rgb})
        if not fill or outline != ('white' if fill == 'black' else 'black'):
            errors.append({'segment': segment['id'], 'reason': 'Fill/outline must be exact opposite black and white.'})
        if material.get('border_alpha', 1) != 1 or material.get('border_width', 0) <= 0:
            errors.append({'segment': segment['id'], 'reason': 'Opposite outline must have positive width and full opacity.'})
        actual_text.append({'text': content.get('text', ''), 'start': start, 'end': end, 'fill': fill, 'outline': outline})
    wanted = Counter(record_key(x) for x in expected)
    got = Counter(record_key(x) for x in actual_text)
    for row, count in (wanted - got).items():
        errors.append({'missing_expected_text_interval': row, 'count': count})
    for row, count in (got - wanted).items():
        errors.append({'unexpected_text_interval': row, 'count': count})
    extra = [x for x in expected if x['native_item_index'] == 1 and x['language'] == 'ja'
             and x['source_segment_id'] in ('A1C9DFCC-CA7E-478b-9C75-4ADBE553C942', 'B84AD924-1D05-42d2-A8CD-50CD7934A93C')]
    checks['subtitle_text_frames_and_colours'] = check_report(errors, expected_count=len(expected), actual_count=len(actual_text),
                                                             actual_fill_counts=dict(Counter(x['fill'] for x in actual_text)),
                                                             two_native_extra_lines=extra,
                                                             genuine_trailing_lf_preserved=all(got[record_key(x)] == wanted[record_key(x)] for x in extra if x['text'].endswith('\n')))
    font_source = WORK / 'added-media/1008-SourceHanSansCN.ttf'
    font_source_hash = sha_file(font_source)
    font_hashes = {name: sha_entry(archive, name) if name in archive.by_name else None for name in sorted(text_font_paths)}
    checks['source_v5_font_file_identity'] = check_report(
        [] if font_hashes and all(value == font_source_hash for value in font_hashes.values()) else ['One or more text font files differ from the source-v5 Source Han font.'],
        source_font_sha256=font_source_hash, packaged_font_sha256=font_hashes)

    errors, allowed = [], []
    before = {s['id']: (t.get('type'), s) for _, t, s in segments(original) if t.get('type') != 'text'}
    after = {s['id']: (t.get('type'), s) for _, t, s in all_segments if t.get('type') != 'text'}
    original_root_track_order = [t for t in original.get('tracks', []) if t.get('type') != 'text']
    root_track_indexes = {s['id']: i for i, t in enumerate(original_root_track_order) for s in t.get('segments', [])}
    exported_root_original_order = [t.get('id') for t in body.get('tracks', []) if t.get('id') in {x.get('id') for x in original_root_track_order}]
    if exported_root_original_order != [t.get('id') for t in original_root_track_order]:
        errors.append({'reason': 'Original root nontext track order changed.'})
    for ident, (kind, old) in before.items():
        if ident not in after:
            errors.append({'segment': ident, 'reason': 'Original nontext segment removed.'})
            continue
        new_kind, new = after[ident]
        if new_kind != kind:
            errors.append({'segment': ident, 'reason': 'Track type changed.'})
        target = deepcopy(old)
        if kind in ('audio', 'video'):
            target['volume'] = 0
        if ident in root_track_indexes:
            # Removing the original two text tracks shifts list indexes. Only
            # root segments receive the index of their preserved nontext track.
            target['track_render_index'] = root_track_indexes[ident]
        if ident == PICTURE_ID:
            scale = old['clip']['scale']
            target['clip']['scale'] = {k: v * .92 for k, v in scale.items()}
            # Native v5 keeps the top and horizontal centre of its 1920x1080
            # picture plane fixed. Raising centre by half removed height gives:
            target['clip']['transform']['y'] = old['clip']['transform']['y'] + scale['y'] * (1 - .92)
        for path, old_value, new_value in flat_differences(target, new):
            if isinstance(old_value, (int, float)) and isinstance(new_value, (int, float)) and abs(old_value - new_value) < 1e-10:
                continue
            errors.append({'segment': ident, 'path': path, 'expected': old_value, 'actual': new_value})
        allowed.extend({'segment': ident, 'path': p, 'before': a, 'after': b} for p, a, b in flat_differences(old, target))
    added = sorted(after.keys() - before.keys())
    checks['original_nontext_segments_preserved'] = check_report(errors, original_nontext_segments=len(before),
                                                                exported_nontext_segments=len(after), added_segment_ids=added,
                                                                permitted_changes=allowed)

    errors = []
    duration = body.get('duration', 0)
    if source_data.get('native_duration_frames') != FRAME_COUNT or round(duration * FPS / 1e6) != FRAME_COUNT or abs(duration - FRAME_COUNT * 1e6 / FPS) > 1.01:
        errors.append({'reason': 'Project duration differs from 12703 source frames.', 'duration_us': duration})
    if body.get('fps') != FPS or body.get('canvas_config', {}).get('width') != 1920 or body.get('canvas_config', {}).get('height') != 1080:
        errors.append({'reason': 'Project profile differs from source 1920x1080 at 30fps.'})
    for row in actual_text:
        if row['start'] < 0 or row['end'] > FRAME_COUNT:
            errors.append({'reason': 'Text outside full movie interval.', 'text_interval': row})
    checks['full_movie_duration'] = check_report(errors, frames=round(duration * FPS / 1e6), duration_us=duration, fps=body.get('fps'))

    errors, mix = [], []
    for ident, (kind, segment) in after.items():
        if ident in before:
            if segment.get('volume') != 0:
                errors.append({'segment': ident, 'reason': 'Original source segment is not muted.'})
        else:
            material = registry.get(segment.get('material_id'), {})
            name = material.get('path', '')
            mix.append({'segment': ident, 'type': kind, 'path': name, 'volume': segment.get('volume'),
                        'target_timerange': segment.get('target_timerange'), 'source_timerange': segment.get('source_timerange')})
    source_hash = sha_file(audio_source)
    if len(mix) != 1 or mix[0]['type'] != 'audio' or mix[0]['volume'] != 1:
        errors.append({'reason': 'Exactly one new audio mix at volume 1 is required.', 'new_nontext_segments': mix})
    elif mix[0]['path'] not in archive.by_name:
        errors.append({'reason': 'New audio mix media absent.', 'path': mix[0]['path']})
    else:
        row = mix[0]
        target, source_range = row['target_timerange'], row['source_timerange']
        if target != {'start': 0, 'duration': duration} or source_range != {'start': 0, 'duration': duration}:
            errors.append({'reason': 'New mix must play from zero through exactly the movie duration.', 'mix': row})
        archive_hash = sha_entry(archive, row['path'])
        row['sha256'] = archive_hash
        if archive_hash != source_hash:
            errors.append({'reason': 'Packaged mix SHA256 differs from source WAV.', 'actual': archive_hash, 'expected': source_hash})
        if PurePosixPath(row['path']).name != '1008-original-mix.wav':
            errors.append({'reason': 'Mix basename does not match active Kdenlive source resource.'})
    checks['single_original_mix_and_mute_strategy'] = check_report(errors, source_wav=str(audio_source),
                                                                 source_wav_sha256=source_hash, new_mix=mix,
                                                                 original_segments_required_at_volume_zero=len(before))

    return {'package': str(Path(package).resolve()), 'package_sha256': sha_file(package),
            'structural_integrity_passed': all(x['passed'] for x in checks.values()),
            'client_import_tested': False, 'client_import_verified': False,
            'client_render_equivalence_verified': False, 'client_result': 'not_tested',
            'scope': 'Container CRC, project data, references and source-v5 agreement only; no Jianying client import or rendered visual equivalence claimed.',
            'checks': checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    parser.add_argument('--source-v5', type=Path, default=WORK / 'source-v5')
    parser.add_argument('--audio-source', type=Path, default=WORK / 'added-media/1008-original-mix.wav')
    parser.add_argument('--output', type=Path, default=WORK / 'research/independent-export-audit.json')
    args = parser.parse_args()
    try:
        report = audit(args.package, args.source_v5, args.audio_source)
    except Exception as exc:
        report = {'package': str(args.package), 'structural_integrity_passed': False,
                  'client_import_tested': False, 'client_import_verified': False,
                  'fatal_error': f'{type(exc).__name__}: {exc}'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    failures = {k: v.get('error_count', 0) for k, v in report.get('checks', {}).items() if not v['passed']}
    print(json.dumps({'output': str(args.output), 'structural_integrity_passed': report['structural_integrity_passed'],
                      'failed_checks': failures, 'fatal_error': report.get('fatal_error'),
                      'client_import_tested': False}, ensure_ascii=False))
    sys.exit(0 if report['structural_integrity_passed'] else 1)


if __name__ == '__main__':
    main()
