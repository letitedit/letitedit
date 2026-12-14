/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "letitedit/newvideo/keptfiles.h"

#include <QtTest>

// #237: tick one clip, Cancel, open New video again: the brief was kept, the ticked clip wasn't, and the video was made
// from the whole folder.
class TestKeptFiles : public QObject
{
    Q_OBJECT

    QTemporaryDir temp;

    QString file(const QString &name)
    {
        const QString path = temp.filePath(name);
        QDir().mkpath(QFileInfo(path).absolutePath());
        QFile f(path);
        return f.open(QIODevice::WriteOnly) ? path : QString();
    }

private slots:
    void theTickedClipComesBack()
    {
        const QString chosen = file(QStringLiteral("clips/chosen.mp4"));
        file(QStringLiteral("clips/other.mp4"));
        bool lost = true;
        QCOMPARE(NewVideo::keptFiles({chosen}, temp.filePath(QStringLiteral("clips")), &lost), QStringList{chosen});
        QVERIFY(!lost);
    }

    void anotherFoldersClipsDontCount()
    {
        const QString elsewhere = file(QStringLiteral("old/a.mp4"));
        bool lost = true;
        QCOMPARE(NewVideo::keptFiles({elsewhere}, temp.filePath(QStringLiteral("clips")), &lost), QStringList());
        QVERIFY(!lost); // nothing was ticked in this folder: the whole folder is what the person had
    }

    void clipsThatAreGoneAskFirst()
    {
        const QString chosen = file(QStringLiteral("clips/gone.mp4"));
        QVERIFY(QFile::remove(chosen));
        bool lost = false;
        QCOMPARE(NewVideo::keptFiles({chosen}, temp.filePath(QStringLiteral("clips")), &lost), QStringList());
        QVERIFY(lost);
    }
};

QTEST_GUILESS_MAIN(TestKeptFiles)
#include "test_kept_files.moc"
