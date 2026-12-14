/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: NativeTrackEdit's Target on the engine's playlist (mlttrackedit.h).
 */
#include "mlttrackedit.h"

#include "playlistdiff.h"
#include "shotcut_mlt_properties.h"

namespace NativeTrackEdit {

MltPlaylistTarget::MltPlaylistTarget(Mlt::Playlist &playlist, Hooks hooks)
    : m_playlist(playlist)
    , m_hooks(std::move(hooks))
{}

int MltPlaylistTarget::count() const
{
    return m_playlist.count();
}

Held MltPlaylistTarget::at(int index) const
{
    Held held;
    // clip_info also sums all preceding lengths for the start position.
    // The caller holds playback. These reads walk the playlist only once.
    const auto cut = mlt_playlist_get_clip(m_playlist.get_playlist(), index);
    if (!cut)
        return held;
    const int in = mlt_producer_get_in(cut);
    const int out = mlt_producer_get_out(cut);
    held.blank = mlt_producer_is_blank(cut);
    held.in = held.blank ? 0 : in;
    held.out = held.blank ? out - in : out;
    return held;
}

QList<Held> MltPlaylistTarget::take(int index, int count)
{
    QList<Held> out;
    if (count <= 0)
        return out;
    if (m_hooks.beginRemove)
        m_hooks.beginRemove(index, index + count - 1);
    for (int k = 0; k < count; ++k) {
        Held held = at(index);
        // Keep the cut (including a gap) for Undo. The caller holds playback.
        held.clip = std::shared_ptr<Mlt::Producer>(m_playlist.get_clip(index));
        m_playlist.remove(index);
        out << held;
    }
    if (m_hooks.endRemove)
        m_hooks.endRemove();
    return out;
}

void MltPlaylistTarget::put(int index, const QList<Held> &entries)
{
    if (entries.isEmpty())
        return;
    if (m_hooks.beginInsert)
        m_hooks.beginInsert(index, index + entries.size() - 1);
    for (int k = 0; k < entries.size(); ++k) {
        const Held &held = entries.at(k);
        if (held.blank) {
            m_playlist.insert_blank(index + k, held.out - held.in);
            // UndoHelper identifies a hand Lift by the UUID on its blank cut.
            const auto old = std::static_pointer_cast<Mlt::Producer>(held.clip);
            if (old && old->get(kUuidProperty)) {
                std::unique_ptr<Mlt::Producer> gap(m_playlist.get_clip(index + k));
                gap->set(kUuidProperty, old->get(kUuidProperty));
            }
        } else
            m_playlist.insert(*std::static_pointer_cast<Mlt::Producer>(held.clip),
                              index + k,
                              held.in,
                              held.out);
    }
    if (m_hooks.endInsert)
        m_hooks.endInsert();
    if (m_hooks.inserted)
        for (int k = 0; k < entries.size(); ++k)
            if (!entries.at(k).blank) {
                std::unique_ptr<Mlt::Producer> clip(m_playlist.get_clip(index + k));
                if (clip && clip->is_valid())
                    m_hooks.inserted(index + k, *clip);
            }
}

void MltPlaylistTarget::resize(int index, int in, int out)
{
    m_playlist.resize_clip(index, in, out);
    if (m_hooks.changed)
        m_hooks.changed(index);
}

QMap<QString, QString> MltPlaylistTarget::labels(int index) const
{
    QMap<QString, QString> out;
    std::unique_ptr<Mlt::Producer> clip(m_playlist.get_clip(index));
    if (!clip || !clip->is_valid() || m_playlist.is_blank(index))
        return out;
    Mlt::Producer parent(clip->parent());
    for (const QString &name : PlaylistDiff::labelNames()) {
        const char *value = parent.get(name.toUtf8().constData());
        if (value && *value)
            out.insert(name, QString::fromUtf8(value));
    }
    return out;
}

void MltPlaylistTarget::setLabels(int index, const QMap<QString, QString> &labels)
{
    std::unique_ptr<Mlt::Producer> clip(m_playlist.get_clip(index));
    if (!clip || !clip->is_valid() || m_playlist.is_blank(index))
        return;
    Mlt::Producer parent(clip->parent());
    for (auto it = labels.cbegin(); it != labels.cend(); ++it) {
        const QByteArray name = it.key().toUtf8();
        if (it.value().isEmpty())
            static_cast<Mlt::Properties &>(parent).clear(
                name.constData()); // Producer::clear() hides it
        else
            parent.set(name.constData(), it.value().toUtf8().constData());
    }
    if (m_hooks.changed)
        m_hooks.changed(index);
}

void MltPlaylistTarget::finish()
{
    if (m_hooks.finished)
        m_hooks.finished();
}

QMap<int, Held> preparedClips(Mlt::Playlist &subset, const QList<int> &afterIndexes)
{
    QMap<int, Held> out;
    if (!subset.is_valid() || subset.count() != afterIndexes.size())
        return out;
    for (int k = 0; k < afterIndexes.size(); ++k) {
        Mlt::ClipInfo info;
        if (subset.is_blank(k) || !subset.clip_info(k, &info))
            return {};
        Held held;
        held.clip = std::shared_ptr<Mlt::Producer>(subset.get_clip(k));
        held.in = info.frame_in;
        held.out = info.frame_out;
        out.insert(afterIndexes.at(k), held);
    }
    return out;
}

} // namespace NativeTrackEdit
