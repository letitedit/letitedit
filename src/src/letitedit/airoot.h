/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * letitedit: where letitedit is installed (the folder holding bridge/letitedit_mcp.py, chat/, instances/, appdata/,
 * command-reference.json). LETITEDIT_ROOT when it names such a folder; else the editor's own folder or one of the
 * two above it (an install keeps the editor in <root>/app); on macOS up to four above it, as the program sits in
 * <root>/app/letitedit.app/Contents/MacOS; else C:/LetItEdit (the build PC) on Windows, on Linux the per-user
 * install folder, $XDG_DATA_HOME/letitedit (~/.local/share/letitedit), and on macOS
 * ~/Library/Application Support/letitedit. On macOS LETITEDIT_ROOT counts even before that folder is set up, as the
 * editor's own setup step then fills it (mac/macletitedit.h). The value found is put into LETITEDIT_ROOT for every
 * process the editor starts (the tool server reads it too). release/linux/LAYOUT.md, release/macos/LAYOUT.md.
 */
#ifndef AIROOT_H
#define AIROOT_H

#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QStandardPaths>
#include <QString>

inline QString aiRoot()
{
    static const QString root = []() {
        const auto isRoot = [](const QString &d) {
            return QFileInfo::exists(d + QStringLiteral("/bridge/letitedit_mcp.py"));
        };
        QString found;
        const QString env = QDir::cleanPath(QDir::fromNativeSeparators(qEnvironmentVariable("LETITEDIT_ROOT")));
#ifdef Q_OS_MAC
        if (!qEnvironmentVariable("LETITEDIT_ROOT").isEmpty())
#else
        if (!qEnvironmentVariable("LETITEDIT_ROOT").isEmpty() && isRoot(env))
#endif
            found = env;
        if (found.isEmpty() && QCoreApplication::instance()) {
            QDir d(QCoreApplication::applicationDirPath());
#ifdef Q_OS_MAC
            const int levels = 5; // MacOS, Contents, letitedit.app, app, the root
#else
            const int levels = 3;
#endif
            for (int i = 0; i < levels && found.isEmpty(); ++i) {
                if (isRoot(d.absolutePath()))
                    found = d.absolutePath();
                else if (!d.cdUp())
                    break;
            }
        }
        if (found.isEmpty()) {
#if defined(Q_OS_WIN)
            found = QStringLiteral("C:/LetItEdit");
#elif defined(Q_OS_MAC)
            found = QDir::cleanPath(QDir::homePath()
                                    + QStringLiteral("/Library/Application Support/letitedit"));
#else
            const QString data = qEnvironmentVariable("XDG_DATA_HOME");
            found = QDir::cleanPath((data.isEmpty() ? QDir::homePath() + QStringLiteral("/.local/share") : data)
                                    + QStringLiteral("/letitedit"));
#endif
        }
        qputenv("LETITEDIT_ROOT", QDir::toNativeSeparators(found).toUtf8());
        return found;
    }();
    return root;
}

// <root>/<relative>, with forward slashes (Qt accepts them everywhere).
inline QString aiRootPath(const QString &relative)
{
    return aiRoot() + QLatin1Char('/') + relative;
}

// A program in <root>/app: <name>.exe on Windows; on Linux the wrapper <name> (release/linux/LAYOUT.md); on macOS
// the program in the editor's own bundle, Contents/MacOS/<name> (release/macos/LAYOUT.md).
inline QString aiAppProgram(const QString &name)
{
#if defined(Q_OS_WIN)
    return aiRootPath(QStringLiteral("app/") + name + QStringLiteral(".exe"));
#elif defined(Q_OS_MAC)
    return QCoreApplication::applicationDirPath() + QLatin1Char('/') + name;
#else
    return aiRootPath(QStringLiteral("app/") + name);
#endif
}

// The tool files that come inside letitedit.app (macOS; release/macos/package/SETUP.md). A build without them, and
// every other system, has no such folder.
inline QString aiMacPayload()
{
#ifdef Q_OS_MAC
    return QDir::cleanPath(QCoreApplication::applicationDirPath()
                           + QStringLiteral("/../Resources/payload"));
#else
    return QString();
#endif
}

// <root>/<relative>; on a Mac the payload's copy while the first setup hasn't made the root's yet, for what the
// editor reads once while it starts.
inline QString aiRootOrPayload(const QString &relative)
{
    const QString own = aiRootPath(relative);
    if (!aiMacPayload().isEmpty() && !QFileInfo::exists(own)) {
        const QString inside = aiMacPayload() + QLatin1Char('/') + relative;
        if (QFileInfo::exists(inside))
            return inside;
    }
    return own;
}

// Where the person's own work goes (its letitedit folder holds Projects and My Looks, on macOS My assets too, which
// the tools place): Documents; on macOS Movies,
// which is never synced to iCloud and needs no permission question (the tools: bridge/letitedit/core/host.py).
inline QString aiWorkLocation()
{
#ifdef Q_OS_MAC
    return QStandardPaths::writableLocation(QStandardPaths::MoviesLocation);
#else
    return QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation);
#endif
}

#endif // AIROOT_H
