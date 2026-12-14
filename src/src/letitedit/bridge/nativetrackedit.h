/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: a PlaylistDiff op list made on a live track as one undoable change. Redo runs the ops in order and keeps what
 * it took out (the engine's own clip objects, never a copy, with playback stopped by the caller);
 * Undo runs their inverses last to first; Redo again puts the same prepared clips back. The track itself is reached
 * through Target: the engine's playlist in the editor (mlttrackedit.h), a list in tests.
 */
#ifndef NATIVETRACKEDIT_H
#define NATIVETRACKEDIT_H

#include "playlistdiff.h"

#include <memory>
#include <QList>
#include <QMap>
#include <QString>

namespace NativeTrackEdit {

// An entry taken out of a playlist, or prepared to go in: the engine's clip (kept alive by this handle), or a gap.
struct Held
{
    std::shared_ptr<void> clip;
    bool blank = false;
    int in = 0, out = -1;
};

class Target
{
public:
    virtual ~Target() = default;
    virtual int count() const = 0;
    virtual int duration() const { return -1; }
    virtual Held at(int index) const = 0; // blank, in and out (clip may be left empty)
    virtual QList<Held> take(int index, int count) = 0;
    virtual void put(int index, const QList<Held> &entries) = 0;
    virtual void resize(int index, int in, int out) = 0;
    virtual QMap<QString, QString> labels(int index) const = 0;
    virtual void setLabels(int index, const QMap<QString, QString> &labels)
        = 0;                 // an empty value removes it
    virtual void finish() {} // once, after a redo or an undo
};

// The live track is the playlist the diff read: as many entries, the same gaps, the same in and out points.
bool matches(const Target &target, const PlaylistDiff::Playlist &base, QString *why = nullptr);

class Edit
{
public:
    // prepared: the clips the Insert ops put in, by their index in the AI's playlist
    Edit(const QList<PlaylistDiff::Op> &ops, const QMap<int, Held> &prepared);
    bool isValid(QString *why = nullptr) const;
    // Undo, and Redo after it, replay the ops by position. Each first checks that the track is entry for entry the
    // one the last run left (a later step's Undo that didn't restore it exactly, a proxy swap): if not, it leaves
    // the track alone and returns false with why.
    bool redo(Target &target, QString *why = nullptr);
    bool undo(Target &target, QString *why = nullptr);
    int opCount() const { return m_steps.size(); }

private:
    struct Shape
    {
        QList<Held> entries; // blank, in and out of each entry (clip left empty)
        int duration = -1;
    };
    static Shape shapeOf(const Target &target);
    static bool sameShape(const Target &target, const Shape &shape, QString *why);
    Shape m_before, m_after; // the track before the first redo, and after the last redo
    bool m_applied = false;  // redone at least once

    struct Step
    {
        PlaylistDiff::Op op;
        QList<Held> taken; // Remove: what it took out
        QList<Held> put;   // Insert: what it put in
        int oldIn = 0, oldOut = -1;
        QMap<QString, QString> oldLabels;
    };
    QList<Step> m_steps;
    QMap<int, Held> m_prepared;
};

} // namespace NativeTrackEdit

#endif // NATIVETRACKEDIT_H
