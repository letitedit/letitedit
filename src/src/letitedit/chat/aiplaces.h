/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef AIPLACES_H
#define AIPLACES_H

#include <QString>
#include <QStringList>

// Where Codex's program is when it isn't on PATH (a desktop's PATH often lacks the person's own folders, and an app
// opened from Finder has none of Homebrew's): npm's per-user folders off Windows; on a Mac also Homebrew's, the folder
// other installers use and the Codex app's own copy. The same places as the tools' ai_clis._codex_places.
inline QStringList codexFolders(const QString &home, bool mac)
{
    QStringList folders{home + QStringLiteral("/.local/bin"),
                        home + QStringLiteral("/.npm-global/bin")};
    if (mac)
        folders << QStringLiteral("/opt/homebrew/bin") << QStringLiteral("/usr/local/bin")
                << QStringLiteral("/Applications/Codex.app/Contents/Resources")
                << home + QStringLiteral("/Applications/Codex.app/Contents/Resources");
    return folders;
}

#endif // AIPLACES_H
