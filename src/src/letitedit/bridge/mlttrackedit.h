/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: NativeTrackEdit's Target on the engine's own playlist (mlt++ only). The timeline model is told through hooks
 * (rows removed, inserted, changed), so the same code runs in the editor and in tests without a window.
 */
#ifndef MLTTRACKEDIT_H
#define MLTTRACKEDIT_H

#include "nativetrackedit.h"

#include <MltPlaylist.h>
#include <MltProducer.h>
#include <functional>

namespace NativeTrackEdit {

class MltPlaylistTarget : public Target
{
public:
    struct Hooks
    {
        std::function<void(int first, int last)> beginRemove;
        std::function<void()> endRemove;
        std::function<void(int first, int last)> beginInsert;
        std::function<void()> endInsert;
        std::function<void(int index)> changed; // its in, out, length or labels
        std::function<void(int index, Mlt::Producer &clip)> inserted; // a clip put in (not a gap)
        std::function<void()> finished;
    };
    explicit MltPlaylistTarget(Mlt::Playlist &playlist, Hooks hooks = Hooks());
    int count() const override;
    int duration() const override { return m_playlist.get_length(); }
    Held at(int index) const override;
    QList<Held> take(int index, int count) override;
    void put(int index, const QList<Held> &entries) override;
    void resize(int index, int in, int out) override;
    QMap<QString, QString> labels(int index) const override;
    void setLabels(int index, const QMap<QString, QString> &labels) override;
    void finish() override;

private:
    Mlt::Playlist &m_playlist;
    Hooks m_hooks;
};

// The prepared clips of a parsed subset playlist (PlaylistDiff::Document::subset): its entry k is the AI playlist's
// entry afterIndexes[k]. Empty when the playlist doesn't hold exactly those clips.
QMap<int, Held> preparedClips(Mlt::Playlist &subset, const QList<int> &afterIndexes);

} // namespace NativeTrackEdit

#endif // MLTTRACKEDIT_H
