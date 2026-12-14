/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef MEDIASCAN_H
#define MEDIASCAN_H

#include <QJsonObject>
#include <QString>
#include <QStringList>

namespace NewVideo {

// The video files New video takes as footage, as the tools list them (bridge/letitedit/app/what_was_filmed.py VIDEO),
// without the dot.
inline const QStringList &videoSuffixes()
{
    static const QStringList suffixes{QStringLiteral("mp4"),
                                      QStringLiteral("mov"),
                                      QStringLiteral("m4v"),
                                      QStringLiteral("mkv"),
                                      QStringLiteral("avi"),
                                      QStringLiteral("mts"),
                                      QStringLiteral("m2ts"),
                                      QStringLiteral("webm"),
                                      QStringLiteral("mxf"),
                                      QStringLiteral("wmv"),
                                      QStringLiteral("3gp"),
                                      QStringLiteral("mpg"),
                                      QStringLiteral("mpeg")};
    return suffixes;
}

// What New video's folder scan (bridge/new_video_media.py) said about the folder besides its files: how many media
// files it holds (its first line; -1 until then) and why it couldn't list it. The scan's end never clears either.
struct MediaScan
{
    int count = -1;
    QString error;

    void reset()
    {
        count = -1;
        error.clear();
    }
    void read(const QJsonObject &line)
    {
        if (line.contains(QStringLiteral("count")))
            count = line.value(QStringLiteral("count")).toInt();
        if (line.contains(QStringLiteral("error")))
            error = line.value(QStringLiteral("error")).toString();
    }
    // With no files ticked, New video uses the whole folder: it can't when the folder couldn't be listed ('u') or
    // holds no media ('e'); else 0 (a scan still running doesn't stop it).
    char problem(int ticked) const
    {
        if (ticked > 0)
            return 0;
        if (!error.isEmpty())
            return 'u';
        return count == 0 ? 'e' : 0;
    }
};

} // namespace NewVideo

#endif // MEDIASCAN_H
