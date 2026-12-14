import json
import os
import re
import subprocess
import sys
from pathlib import Path

import letitedit.core.quiet_subprocess as quiet_subprocess
from letitedit.core import host  # noqa: E402

# A line that starts with "Blocked:", also written in bold or as a list item ("**Blocked:** ...", "- Blocked: ...")
_STATED = re.compile(r'(?:[-*+]\s+|\d+[.)]\s+)?(?:\*\*|__)?Blocked(?:\*\*|__)?:(?:\*\*|__)?\s*(.*)$')
# What a status line says when nothing blocks ("Blocked: none")
_NO_REASON = re.compile(r'(?:none|no|nothing|n/?a|not blocked|-+|—)\W*$', re.I)


def plain_blocker(answer):
    """Return the first `Blocked:` line with a reason, or an empty string. "Blocked: none" has no reason."""
    for line in answer.splitlines():
        line = line.strip()
        stated = _STATED.match(line)
        if stated:
            reason = stated.group(1).strip().strip('*_').strip()
            if reason and not _NO_REASON.match(reason):
                return line
    return ''


def said_reason(line):
    """The reason after "Blocked:", for a note when the run goes on."""
    return line.split(':', 1)[1].strip(' *_')


from letitedit.core import paths as _paths  # noqa: E402  (the install folder and bridge\, wherever this file is)
_UNSUCCESSFUL = {'failed', 'error', 'cancelled', 'interrupted'}
_TERMINAL = _UNSUCCESSFUL | {'done'}


def _export_records(folder, project=None, since=0):
    from letitedit.timeline.render_queue import worker_status

    jobs = Path(os.environ.get('LETITEDIT_CACHE', str(_paths.CODE_ROOT / 'cache'))) / 'exports'
    records = []
    for spec_path in jobs.glob('*/spec.json'):
        try:
            spec = json.loads(spec_path.read_text(encoding='utf-8-sig'))
            if not spec.get('output'):
                continue
            output = Path(spec['output']).resolve()
            owner = Path(spec['project']).resolve() if spec.get('project') else None
            if project and owner and owner != Path(project).resolve():
                continue
            if not output.is_relative_to(folder.resolve()) and not (owner and owner.is_relative_to(folder.resolve())):
                continue
            created = spec_path.stat().st_mtime_ns
            if created < since * 1_000_000_000:
                continue
            status_path = spec_path.parent / 'status.json'
            try:
                status = worker_status(json.loads(status_path.read_text(encoding='utf-8-sig')), spec_path.parent)
            except (OSError, ValueError):
                status = {}    # unreadable work is unresolved, never a completed export
            records.append({'spec': spec, 'created': created,
                            'output': output, 'state': status.get('state'),
                            'job_id': spec.get('job_id') or spec_path.parent.name, 'error': status.get('error')})
        except (OSError, ValueError):
            continue
    return sorted(records, key=lambda record: (record['created'], record['job_id']))


def pending_exports(folder, *, project=None):
    """Only active/unresolved work; terminal failures have their own handoff gate below."""
    latest = {record['output']: record for record in _export_records(Path(folder), project)}
    return {output for output, record in latest.items() if record['state'] not in _TERMINAL}


def _optional_export(record):
    """Preview specs and the existing watched-rough marker identify non-delivery work."""
    if record['spec'].get('preview'):
        return True
    project = record['spec'].get('project')
    if project:
        from letitedit.app import phases
        # a job submitted after the rough was watched is new work under its name (a final at the default name)
        return any(path.resolve() == record['output'] and phases.still_watched(noted, record['created'] / 1e9)
                   for path, noted in phases.watched_renders(project))
    return False


def export_failures(folder, *, project=None, since=0):
    """Required final failures only. Later same-output done jobs reconcile them without new probing.
    A later same-output active retry defers failure while pending work keeps completion closed.
    Original attempts remain on disk and in public export status, including optional failures."""
    records = _export_records(Path(folder), project, since)
    latest = {record['output']: record for record in records}
    failures = []
    for record in records:
        if record['state'] not in _UNSUCCESSFUL or _optional_export(record):
            continue
        newer = latest[record['output']]
        if newer['created'] > record['created'] and (newer['state'] == 'done' or
                newer['state'] not in _TERMINAL):
            continue
        failures.append({'job_id': record['job_id'], 'state': record['state'],
                         'output': str(record['output']), 'error': record['error'] or record['state']})
    return failures


def export_failure_reason(failures):
    return 'Export did not complete: ' + '; '.join(
        f"{record['job_id']} ({record['state']}): {record['output']} - {record['error']}"
        for record in failures)


def final_review(root, since):
    """The last review of this run, when one was made since `since`: a review bundle past its round limit
    (review_bundle.json says rounds.final). Its video is the one handed over; nothing restarts the run after it."""
    found = []
    for bundle in list(root.glob('* review/review_bundle.json')) + list(root.glob('*/* review/review_bundle.json')):
        try:
            if bundle.stat().st_mtime < since:
                continue
            data = json.loads(bundle.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        if (data.get('rounds') or {}).get('final'):
            video = (data.get('video') or {}).get('file') if isinstance(data.get('video'), dict) else data.get('video')
            found.append((bundle.stat().st_mtime, video, data))
    if not found:
        return None
    _, video, report = max(found, key=lambda item: item[0])
    owner = (report.get('brief') or {}).get('ask_project')
    if owner:
        from letitedit.timeline import asks
        if Path(owner).name != owner or not asks.current(root / owner, report):
            return {'decision': 'unfinished', 'reason': 'Review the current requests before delivery.'}
    return {'decision': 'finished', 'reason': 'the review rounds are used up: the last review was made',
            'video': str(video or '')}


def _done_despite(folder, since, request, live):
    """A phase whose outputs check out in code is done: its "Blocked:" line was about one request. A real stop
    returns in the next phase, where nothing checks out. The older stage notes are the AI's own word: they never count."""
    import letitedit.app.new_video_stages as new_video_stages
    root = Path(folder) if folder else None
    active = (live or {}).get('project')              # scoped as inspect() reads them: this project, this run
    if request is None or not root or not root.is_dir() or not new_video_stages.phases_on() or \
            export_failures(root, project=active, since=since) or pending_exports(root, project=active) or \
            new_video_stages.stopped(folder, since):
        return None
    found = new_video_stages.next_session(folder, since, request, live=live)
    return found if found and found.get('decision') == 'next_stage' else None


def inspect(folder, since, answer, probe=None, stage_request=None, stage_state=None):
    """stage_request: the New video request, when the app runs one conversation per stage (new_video_stages.py):
    a stage handed over gives {'decision': 'next_stage', 'request': ...} for a fresh conversation."""
    blocker = plain_blocker(answer)
    if blocker:
        carried = _done_despite(folder, since, stage_request, stage_state)
        return dict(carried, note=said_reason(blocker)) if carried else {'decision': 'blocked', 'reason': blocker}
    root = Path(folder)
    if not folder or not root.is_dir():
        return {'decision': 'unfinished'}
    active = (stage_state or {}).get('project')
    failures = export_failures(root, project=active, since=since)
    if failures:
        return {'decision': 'blocked', 'reason': export_failure_reason(failures), 'exports': failures}
    if pending_exports(root, project=active):
        return {'decision': 'unfinished', 'reason': 'Collect pending exports before handing over.'}
    from letitedit.app import new_video_stages, phases
    phased = (stage_request is not None and new_video_stages.phases_on()
              and phases._field(stage_request, 'turbo') != 'on')
    if not phased:
        final = final_review(root, since)
        if final:
            return final
    if stage_request is not None and new_video_stages.lean_enabled() and pending_exports(root):
        return {'decision': 'unfinished', 'reason': 'Collect pending exports before a lean stage handoff.'}
    if new_video_stages.stopped(folder, since):          # a run that stops after a stage (a Studio preview)
        if new_video_stages.lean_enabled():
            checkpoint = new_video_stages.next_session(folder, since, stage_request, live=stage_state,
                                                       checkpoint_only=True)
            if not checkpoint or checkpoint.get('decision') != 'stage_checkpoint':
                return checkpoint or {'decision': 'unfinished', 'reason': 'Repair the lean preview checkpoint.'}
        done = {'decision': 'finished', 'reason': f'stopped after the {new_video_stages.stop_after()} stage, as asked'}
        books = new_video_stages.bookkeep_stopped(folder, since, stage_request)   # T331 P8, on by default; off: {}
        if books:
            done['bookkeeping'] = books
        return done
    if phased:
        # Check before starting another conversation. A last-round preview can name a final job
        # while the full file still has no review of its own.
        for work in root.glob('*.letitedit'):
            project = new_video_stages._project_of(work)
            if not project.is_file() or not (work / 'exports.json').is_file():
                continue
            if active and Path(active).resolve() != project.resolve():
                continue
            video = phases.done('review_export', project, stage_request).get('export')
            modified = phases._mtime(video) if video else None
            if modified is not None and modified >= since:
                return {'decision': 'finished', 'video': video}
    if stage_request is not None:
        # the install's switch (settings.json new_video_stage_sessions, on by default): off, the run stays one conversation
        # phases (settings.json new_video_phases, on by default): the next phase starts when this one's outputs check out
        fresh = (new_video_stages.lean_enabled() or new_video_stages.enabled() or new_video_stages.phases_on()) and \
            new_video_stages.next_session(folder, since, stage_request, live=stage_state)
        if fresh:
            return fresh
        if phased:
            return {'decision': 'unfinished'}  # never search for any playable file in a phased run
    probe = probe or host.app_program('ffprobe', _paths.CODE_ROOT / 'app')
    pending = pending_exports(root)
    candidates = list(root.glob('*'))[:200]
    for directory in list(candidates):
        if directory.is_dir() and not directory.name.endswith('.letitedit') and directory.name.lower() not in {'cache', 'checks', 'review', 'made', 'source-check', 'takes', 'poster-still'}:
            candidates.extend(list(directory.glob('*'))[:200])
    for path in candidates:
        if path.suffix.lower() not in {'.mp4', '.mov', '.mkv', '.webm'} or not path.is_file():
            continue
        stat = path.stat()
        if stat.st_size == 0 or stat.st_mtime < since or path.resolve() in pending:
            continue
        try:
            result = subprocess.run([str(probe), '-v', 'error', '-show_entries',
                                     'format=duration:stream=codec_type,width,height', '-of', 'json', str(path)],
                                    capture_output=True, text=True, timeout=4)
            data = json.loads(result.stdout)
            after = path.stat()
            stable = (stat.st_size, stat.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
            if stable and result.returncode == 0 and float(data.get('format', {}).get('duration', 0)) > 0 and any(
                    stream.get('codec_type') == 'video' and stream.get('width', 0) > 0
                    for stream in data.get('streams', [])):
                return {'decision': 'finished', 'video': str(path)}
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    return {'decision': 'unfinished'}


def dispatch(request):
    """Internal editor JSON protocol, not an MCP tool or tool-contract extension."""
    action = request.get('action', 'inspect')
    if action == 'stage_start':
        from letitedit.app import new_video_stages
        options = {key: request[key] for key in ('handover', 'timeline', 'look', 'skills', 'evidence', 'input_record', 'max_bytes')
                   if key in request}
        ai = request['ai']
        options['ai'] = ai['engine'] if isinstance(ai, dict) else ai
        try:
            startup = new_video_stages.start_request(request['request'], request['stage'], request['project'], **options)
        except (OSError, ValueError, KeyError, TypeError) as error:
            return {'decision': 'unfinished', 'reason': f'Complete stage startup needs repair: {error}'}
        return dict(startup, decision='stage_ready')
    if action == 'stage_start_verify':
        from letitedit.app import stage_start
        stage_start.verify(request['startup'], request['delivered'])
        return {'decision': 'stage_verified'}
    if action in ('stage_begin', 'stage_ack'):
        from letitedit.app import new_video_stages, stage_handoff
        if not new_video_stages.lean_enabled():
            return {'decision': 'unfinished', 'reason': 'Lean stage handoffs are disabled.'}
        if action == 'stage_begin':
            config = stage_handoff.begin_run(request['project'], request['run_id'], request['request'],
                                            request['ai'], request['sources'], request['look'],
                                            request['review_limit'], request.get('skills'))
            return {'decision': 'stage_ready', 'run_id': config['run_id']}
        stage_handoff.acknowledge(Path(request['project']).with_suffix('.letitedit'), request['run_id'],
                                  request['transition_id'], request['session_id'])
        return {'decision': 'stage_started', 'transition_id': request['transition_id']}
    if action != 'inspect':
        raise ValueError('Unknown internal carry action.')
    return inspect(request['folder'], request['since'], request.get('answer', ''),
                   stage_request=request.get('request', '') if request.get('stage_sessions') else None,
                   stage_state=request.get('stage_state'))


if __name__ == '__main__':
    try:
        request = json.load(sys.stdin)
        if request.get('action', 'inspect') == 'inspect':
            decision = inspect(request['folder'], request['since'], request.get('answer', ''),
                               stage_request=request.get('request', '') if request.get('stage_sessions') else None,
                               stage_state=request.get('stage_state'))
        else:
            decision = dispatch(request)
        if decision.get('decision') == 'finished' and request.get('folder') and request.get('cost'):
            # the run's cost line (run_cost.py): tokens and steps per stage, written beside the project, in its own
            # process; an app that asks for it sends cost: true (and its sessions' ids)
            try:
                import letitedit.app.run_cost as run_cost
                run_cost.start_detached(request['folder'], request['since'], request.get('sessions'))
            except Exception:  # noqa: BLE001 - a measurement never changes the decision
                pass
        print(json.dumps(decision))
    except Exception as error:
        print(json.dumps({'decision': 'unknown', 'reason': str(error)}))
