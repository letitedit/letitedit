/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "letitedit/chat/aiplaces.h"

#include <QtTest>

// #237: on a Mac with only the Codex app (its codex inside Codex.app, not on PATH), the editor offered Install while
// the tools found it; on Linux the tools missed the folders the editor looked in.
class TestAiPlaces : public QObject
{
    Q_OBJECT

private slots:
    void theCodexAppsOwnCopyOnAMac()
    {
        const QStringList mac = codexFolders(QStringLiteral("/Users/p"), true);
        QVERIFY(mac.contains(QStringLiteral("/Applications/Codex.app/Contents/Resources")));
        QVERIFY(mac.contains(QStringLiteral("/Users/p/Applications/Codex.app/Contents/Resources")));
        QVERIFY(mac.contains(QStringLiteral("/opt/homebrew/bin")));
    }

    void npmsFoldersOnLinux()
    {
        const QStringList onLinux = codexFolders(QStringLiteral("/home/p"), false);
        QCOMPARE(onLinux, (QStringList{QStringLiteral("/home/p/.local/bin"), QStringLiteral("/home/p/.npm-global/bin")}));
    }
};

QTEST_GUILESS_MAIN(TestAiPlaces)
#include "test_ai_places.moc"
