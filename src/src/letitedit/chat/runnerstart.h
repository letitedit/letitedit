/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef RUNNERSTART_H
#define RUNNERSTART_H

#include <QJsonObject>
#include <QString>

// What New video's runner (bridge/new_video_runner.py) said while it was getting ready, as the chat acts on it:
// 'f' the window's AI makes the video instead (fallback), 'r' the video doesn't start at all (a footage folder with
// nothing to use, or Stop: the window's AI must not make it either), 's' it started, 0 nothing to act on yet. Any other
// stop before the start is the runner's own trouble (a work folder it can't write): the runner ends, and the window's AI
// makes the video as before.
inline char aiRunnerBeforeStart(const QJsonObject &event)
{
    const QString kind = event.value(QStringLiteral("event")).toString();
    if (kind == QLatin1String("fallback"))
        return 'f';
    if (kind == QLatin1String("stopped")) {
        const QString code = event.value(QStringLiteral("code")).toString();
        return code == QLatin1String("no_media") || code == QLatin1String("cancelled") ? 'r'
                                                                                       : char(0);
    }
    if (kind == QLatin1String("started"))
        return 's';
    return 0;
}

#endif // RUNNERSTART_H
