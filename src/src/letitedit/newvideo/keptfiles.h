/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef KEPTFILES_H
#define KEPTFILES_H

#include <QDir>
#include <QFileInfo>
#include <QStringList>

namespace NewVideo {

// The clips ticked when New video was last cancelled, for the folder it opens with again: those still in that
// folder. *lost is true when clips were ticked there and none of them is left, so New video asks before it uses the
// whole folder instead.
inline QStringList keptFiles(const QStringList &saved, const QString &folder, bool *lost)
{
    QStringList kept;
    bool there = false;
    const QString in = QDir::cleanPath(QFileInfo(folder).absoluteFilePath());
    for (const QString &file : saved) {
        if (QDir::cleanPath(QFileInfo(file).absolutePath()) != in)
            continue;
        there = true;
        if (QFileInfo(file).isFile())
            kept << file;
    }
    if (lost)
        *lost = there && kept.isEmpty();
    return kept;
}

} // namespace NewVideo

#endif // KEPTFILES_H
