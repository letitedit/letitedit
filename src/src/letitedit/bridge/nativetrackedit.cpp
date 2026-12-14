/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: an op list made on a live track as one undoable change (nativetrackedit.h).
 */
#include "nativetrackedit.h"

namespace NativeTrackEdit {

using PlaylistDiff::Op;

bool matches(const Target &target, const PlaylistDiff::Playlist &base, QString *why)
{
    const auto fail = [why](const QString &text) {
        if (why)
            *why = text;
        return false;
    };
    if (!base.ok())
        return fail(base.error);
    if (target.count() != base.entries.size())
        return fail(QStringLiteral("the track has %1 entries, the diff read %2")
                        .arg(target.count())
                        .arg(base.entries.size()));
    qint64 frames = 0;
    for (int i = 0; i < base.entries.size(); ++i) {
        const Held live = target.at(i);
        const auto &e = base.entries.at(i);
        frames += e.length();
        if (live.blank != e.blank || live.in != e.in || live.out != e.out)
            return fail(QStringLiteral("entry %1 is %2 %3-%4, the diff read %5 %6-%7")
                            .arg(i)
                            .arg(live.blank ? "a gap" : "a clip")
                            .arg(live.in)
                            .arg(live.out)
                            .arg(e.blank ? "a gap" : "a clip")
                            .arg(e.in)
                            .arg(e.out));
    }
    // A live repeat changes the playlist duration without changing cut bounds.
    const int duration = target.duration();
    if (duration >= 0 && frames != duration)
        return fail(QStringLiteral("the live duration differs from the sum of its cuts"));
    return true;
}

Edit::Edit(const QList<Op> &ops, const QMap<int, Held> &prepared)
    : m_prepared(prepared)
{
    for (const auto &op : ops)
        m_steps.append(Step{op, {}, {}, 0, -1, {}});
}

bool Edit::isValid(QString *why) const
{
    for (const auto &step : m_steps)
        if (step.op.kind == Op::Insert)
            for (const auto &item : step.op.items)
                if (!item.blank
                    && (!m_prepared.contains(item.afterIndex)
                        || !m_prepared.value(item.afterIndex).clip)) {
                    if (why)
                        *why = QStringLiteral("entry %1 of the AI's track was not prepared")
                                   .arg(item.afterIndex);
                    return false;
                }
    return true;
}

Edit::Shape Edit::shapeOf(const Target &target)
{
    Shape shape;
    shape.duration = target.duration();
    for (int i = 0; i < target.count(); ++i) {
        Held entry = target.at(i);
        entry.clip.reset();
        shape.entries << entry;
    }
    return shape;
}

bool Edit::sameShape(const Target &target, const Shape &shape, QString *why)
{
    const auto fail = [why](const QString &text) {
        if (why)
            *why = text;
        return false;
    };
    if (target.count() != shape.entries.size())
        return fail(QStringLiteral("the track has %1 entries, this step left %2")
                        .arg(target.count())
                        .arg(shape.entries.size()));
    for (int i = 0; i < shape.entries.size(); ++i) {
        const Held live = target.at(i);
        const Held &was = shape.entries.at(i);
        if (live.blank != was.blank || live.in != was.in || live.out != was.out)
            return fail(QStringLiteral("entry %1 is %2 %3-%4, this step left %5 %6-%7")
                            .arg(i)
                            .arg(live.blank ? "a gap" : "a clip")
                            .arg(live.in)
                            .arg(live.out)
                            .arg(was.blank ? "a gap" : "a clip")
                            .arg(was.in)
                            .arg(was.out));
    }
    if (shape.duration >= 0 && target.duration() != shape.duration)
        return fail(QStringLiteral("the track's duration changed since this step"));
    return true;
}

bool Edit::redo(Target &target, QString *why)
{
    // The first redo follows matches() against the diff's base; a later one replays onto what undo left.
    if (m_applied && !sameShape(target, m_before, why))
        return false;
    if (!m_applied)
        m_before = shapeOf(target);
    for (auto &step : m_steps) {
        const Op &op = step.op;
        switch (op.kind) {
        case Op::Remove:
            step.taken = target.take(op.index, op.count);
            break;
        case Op::Insert: {
            if (!step.put.isEmpty()) {
                target.put(op.index, step.put);
                break;
            }
            QList<Held> entries;
            for (const auto &item : op.items) {
                if (item.blank) {
                    Held gap;
                    gap.blank = true;
                    gap.in = 0;
                    gap.out = item.out - item.in;
                    entries << gap;
                } else {
                    entries << m_prepared.value(item.afterIndex);
                }
            }
            target.put(op.index, entries);
            step.put = entries;
            break;
        }
        case Op::Trim:
        case Op::Blank: {
            const Held now = target.at(op.index);
            step.oldIn = now.in;
            step.oldOut = now.out;
            target.resize(op.index, op.in, op.out);
            break;
        }
        case Op::Labels: {
            const auto now = target.labels(op.index);
            step.oldLabels.clear();
            for (auto it = op.labels.cbegin(); it != op.labels.cend(); ++it)
                step.oldLabels.insert(it.key(), now.value(it.key()));
            target.setLabels(op.index, op.labels);
            break;
        }
        }
    }
    target.finish();
    m_after = shapeOf(target);
    m_applied = true;
    return true;
}

bool Edit::undo(Target &target, QString *why)
{
    if (!m_applied || !sameShape(target, m_after, why))
        return false;
    for (int s = m_steps.size() - 1; s >= 0; --s) {
        Step &step = m_steps[s];
        const Op &op = step.op;
        switch (op.kind) {
        case Op::Remove:
            target.put(op.index, step.taken);
            break;
        case Op::Insert:
            // A later hand edit may have assigned an identity to an inserted gap.
            step.put = target.take(op.index, step.put.size());
            break;
        case Op::Trim:
        case Op::Blank:
            target.resize(op.index, step.oldIn, step.oldOut);
            break;
        case Op::Labels:
            target.setLabels(op.index, step.oldLabels);
            break;
        }
    }
    target.finish();
    m_before = shapeOf(target);
    return true;
}

} // namespace NativeTrackEdit
