/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: the smallest change between two MLT playlists, worked out from their XML text alone (no engine, any thread):
 * what an AI edit changed on a track, as entry operations an open timeline can make in place (trim, remove, insert,
 * a gap's length, a clip's labels) instead of rebuilding the whole track. Also the smallest change between two
 * caption lists. Pure functions: tests/test_playlist_diff.cpp.
 */
#ifndef PLAYLISTDIFF_H
#define PLAYLISTDIFF_H

#include <QByteArray>
#include <QHash>
#include <QList>
#include <QMap>
#include <QPair>
#include <QSet>
#include <QString>
#include <QStringList>

namespace PlaylistDiff {

// Properties the AI's compiler stamps on a clip that change nothing seen or heard (its id, its name): set on the live
// clip, never a reason to replace it.
const QStringList &labelNames();

// A time or frame count as MLT reads it ("00:00:01.500", "00:00:01:15", "45") in frames at fps (mlt_property.c).
int framesOf(const QString &value, double fps);
QByteArray revisionText(const QString &xml, double fps);

struct Entry
{
    bool blank = false;
    bool transition = false; // a tractor: a transition between its neighbours (or a nested timeline)
    int in = 0;
    int out = -1;          // a blank: in 0, out its length - 1
    int sourceLength = -1; // frames the clip's producer has (its length property); -1 not known
    QByteArray signature; // what it plays, canonical, without its in, out and labels; empty for a blank
    QMap<QString, QString> labels;
    bool sharedSource
        = false; // another entry plays the same element: its labels are both entries' (a split clip)
    int length() const { return out - in + 1; }
};

struct Playlist
{
    QList<Entry> entries;
    QString error; // could not be read: why
    bool ok() const { return error.isEmpty(); }
};

// An MLT XML document, read once: its playlists' entries, and a smaller document holding some of them.
class Document
{
public:
    explicit Document(const QString &xml);
    bool isValid() const { return m_error.isEmpty(); }
    QString error() const { return m_error; }
    QString rootId() const;                    // what <mlt producer=...> names
    QString trackPlaylist(int mltIndex) const; // the playlist on this track of the main tractor
    QString playlistName(const QString &playlistId) const; // its shotcut:name
    Playlist playlist(const QString &playlistId, double fps) const;
    // A document whose root playlist holds just these entries (indexes as playlist() counts them) and the elements
    // they need, copied as they are. Empty when it can't be made (the caller parses the whole playlist instead).
    QString subset(const QString &playlistId,
                   const QList<int> &entries,
                   const QString &rootId) const;

private:
    struct Node
    {
        QString tag;
        QList<QPair<QString, QString>> attributes;
        QString text; // a property's value
        QList<int> children;
        int parent = -1;
        qint64 begin = -1, end = -1;
        QString attribute(const QString &name) const;
    };
    QList<Node> m_nodes;
    QHash<QString, int> m_byId; // the document's top-level elements by id
    QHash<QString, int> m_uses; // references across all playlists, bin and tractor tracks
    QList<int> m_top;
    int m_root = -1;
    QString m_text;
    QString m_error;
    QString property(int node, const QString &name) const;
    QList<int> entryNodes(int playlist) const;
    void canonical(int node,
                   QByteArray &out,
                   QHash<QString, QString> &ids,
                   QSet<int> &seen,
                   bool clip,
                   double fps) const;
    void needs(int node, QSet<int> &top) const;
    QString raw(int node) const;
    int mainTractor() const;
};

struct InsertItem
{
    int afterIndex = -1; // the entry of the AI's playlist
    bool blank = false;
    int in = 0, out = -1;
};

// One change to a playlist. Ops run in order; index is the entry's place in the playlist as it is when the op runs.
struct Op
{
    enum Kind { Remove, Insert, Trim, Blank, Labels };
    Kind kind = Remove;
    int index = 0;
    int count = 0;           // Remove: how many entries
    QList<InsertItem> items; // Insert: the entries put in, in order
    int in = 0, out = -1;    // Trim: the clip's new in and out; Blank: 0 and the new length - 1
    QMap<QString, QString> labels; // Labels: name -> value; an empty value removes it
};

struct Limits
{
    int minimum = 16; // changed entries always allowed natively
    double share
        = 0.5; // or up to this share of the track's entries; more is a rewrite: rebuild the track
    qint64 cells = 4000000; // the largest comparison table worked out (entries x entries)
};

struct Plan
{
    bool native = false;
    QString reason; // why the track is rebuilt instead
    QList<Op> ops;
    QList<int> parse; // the AI playlist's clips the Insert ops put in (to be parsed), ascending
    int changed = 0;  // entries removed, inserted, trimmed or resized
    int removed = 0, inserted = 0, trimmed = 0, resized = 0, labelled = 0;
};

Plan diff(const Playlist &base, const Playlist &after, const Limits &limits = Limits());

// The entries the ops give, applied to base (a reference model for tests and for checking a plan).
QList<Entry> applied(const QList<Entry> &base, const QList<Op> &ops, const Playlist &after);
bool sameEntries(const QList<Entry> &a, const QList<Entry> &b, QString *why = nullptr);

// Matched pairs (index in a, index in b) of a longest common subsequence of two key lists, common prefix and suffix
// first. tooBig: the middle needed more than maxCells comparisons (nothing matched there).
QList<QPair<int, int>> commonSubsequence(const QList<int> &a,
                                         const QList<int> &b,
                                         qint64 maxCells,
                                         bool *tooBig = nullptr);

// Captions: the smallest change from one cue list to another, as runs. Ops run in order on the list as it is then.
struct Cue
{
    qint64 start = 0, end = 0;
    QByteArray text;
    bool operator==(const Cue &o) const
    {
        return start == o.start && end == o.end && text == o.text;
    }
};
struct CueOp
{
    enum Kind { Remove, Insert, Change };
    Kind kind = Remove;
    int index = 0;
    int count = 0; // Remove
    QList<int>
        next; // Insert: the new cues put in; Change: the one new cue that replaces the cue at index
};
QList<CueOp> cueOps(const QList<Cue> &now,
                    const QList<Cue> &next,
                    qint64 maxCells = 4000000,
                    bool *tooBig = nullptr);
QList<Cue> appliedCues(const QList<Cue> &now, const QList<CueOp> &ops, const QList<Cue> &next);

} // namespace PlaylistDiff

#endif // PLAYLISTDIFF_H
