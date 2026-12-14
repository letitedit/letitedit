/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef SETUPFOLDER_H
#define SETUPFOLDER_H

#include <QtCore>

// Windows setup asks where finished videos and new projects go and keeps the answer in settings.json (output_folder).
// While no Projects folder was chosen in the editor, that answer is the Projects folder, unless videos are already in
// the default one (an update: they stay where the person finds them). The folder to use, else an empty string.
inline QString setupProjectsFolder(const QString &settingsJson, const QString &defaultFolder)
{
    if (QFileInfo::exists(defaultFolder) && !QDir(defaultFolder).isEmpty())
        return {};
    QFile file(settingsJson);
    if (!file.open(QIODevice::ReadOnly))
        return {};
    QByteArray data = file.readAll();
    if (data.startsWith("\xEF\xBB\xBF"))
        data.remove(0, 3);
    const QString chosen = QJsonDocument::fromJson(data)
                               .object()
                               .value(QStringLiteral("output_folder"))
                               .toString()
                               .trimmed();
    if (chosen.isEmpty() || QDir::isRelativePath(QDir::fromNativeSeparators(chosen)))
        return {};
    return QDir::cleanPath(QDir::fromNativeSeparators(chosen));
}

// The folder to keep as the Projects folder from setup's answer: setupProjectsFolder's, made now. Empty when there is
// none or it can't be made (a drive that isn't there): the default stays, and nothing is saved.
inline QString setupProjectsFolderToKeep(const QString &settingsJson, const QString &defaultFolder)
{
    const QString chosen = setupProjectsFolder(settingsJson, defaultFolder);
    return !chosen.isEmpty() && QDir().mkpath(chosen) ? chosen : QString();
}

// Where Learn keeps its jobs: letitedit's own folder of the person's work (<Documents>/letitedit/Learning, beside My
// Looks), never beside a Projects folder the person chose, which can be their own Videos folder or a drive's root. A
// test window keeps its own, in its app data.
inline QString learnJobsFolder(const QString &workLocation, const QString &appData, bool testWindow)
{
    return QDir::cleanPath(testWindow
                               ? QDir(appData).filePath(QStringLiteral("Learning"))
                               : QDir(workLocation).filePath(QStringLiteral("letitedit/Learning")));
}

#endif // SETUPFOLDER_H
