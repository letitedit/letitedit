"""The ordered sketch answers. A committed entry event is also its recovery checkpoint."""
from pathlib import Path

from letitedit.studio import files, state


def finished(folder):
    rows, outputs = [], []
    for event in files.read_events(folder):
        if event['type'] == 'sketch_entry' and event['index'] == len(rows):
            rows.append(event['entry'])
            outputs.extend(event['outputs'])
    return rows, outputs


def run(job, folder, make, check):
    folder = Path(folder)
    entries = job['inputs']['entries']
    rows, outputs = finished(folder)
    made = sum(row['status'] == 'made' for row in rows)

    def progress():
        state.write_status(folder, job, progress=len(rows) / len(entries),
                           outputs_so_far=[item['path'] for item in outputs],
                           counts=dict(stage='entries', files_done=len(rows), files_total=len(entries),
                                       made=made, refused=len(rows) - made, of=len(entries)))

    with state.attempt(folder):
        progress()
    for index in range(len(rows), len(entries)):
        check()
        row, artifacts = make(index, entries[index])
        with state.attempt(folder):
            state.event(folder, job, 'sketch_entry', index=index, entry=row, outputs=artifacts)
            rows.append(row)
            outputs.extend(artifacts)
            made += row['status'] == 'made'
            progress()
    return outputs, {'entries': rows}, {}
