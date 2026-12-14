/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "letitedit/home/setupfolder.h"

#include <QtTest>

// #237: Windows setup asks where finished videos and new projects go and keeps the answer in settings.json
// (output_folder). The editor used Documents/letitedit/Projects whatever the answer was.
class TestSetupProjectsFolder : public QObject
{
    Q_OBJECT

private:
    QTemporaryDir temp;
    QString settings;
    QString fallback;

    void write(const QByteArray &json)
    {
        QFile file(settings);
        QVERIFY(file.open(QIODevice::WriteOnly | QIODevice::Truncate));
        file.write(json);
    }

private slots:
    void init()
    {
        QVERIFY(temp.isValid());
        settings = temp.filePath(QStringLiteral("settings.json"));
        fallback = temp.filePath(QStringLiteral("Documents/letitedit/Projects"));
        QFile::remove(settings);
        QDir(fallback).removeRecursively();
    }

    void theSetupChoiceIsTheFirstProjectsFolder()
    {
        const QString chosen = temp.filePath(QStringLiteral("D-drive/Videos/letitedit"));
        QString escaped = QDir::toNativeSeparators(chosen);
        escaped.replace(QStringLiteral("\\"), QStringLiteral("\\\\")); // as JSON writes a Windows path
        write(QByteArray("\xEF\xBB\xBF{\"output_folder\": \"") + escaped.toUtf8() + QByteArray("\"}"));
        QCOMPARE(setupProjectsFolder(settings, fallback), QDir::cleanPath(chosen));
        QVERIFY(QDir().mkpath(fallback)); // an empty default folder (an earlier start made it) changes nothing
        QCOMPARE(setupProjectsFolder(settings, fallback), QDir::cleanPath(chosen));
    }

    void videosAlreadyInTheDefaultStayFound()
    {
        write("{\"output_folder\": \"/somewhere/else\"}");
        QVERIFY(QDir().mkpath(fallback + QStringLiteral("/My first video")));
        QCOMPARE(setupProjectsFolder(settings, fallback), QString());
    }

    void noChoiceOrNoFileIsTheDefault()
    {
        QCOMPARE(setupProjectsFolder(settings, fallback), QString());
        write("{\"output_folder\": null, \"model_downloads\": \"auto\"}");
        QCOMPARE(setupProjectsFolder(settings, fallback), QString());
        write("{\"output_folder\": \"relative/folder\"}");
        QCOMPARE(setupProjectsFolder(settings, fallback), QString());
    }

    void aFolderThatCantBeMadeIsntKept()
    {
        // review A5: a drive that's unplugged (here: a file where the folder would go) isn't adopted or saved
        QFile blocker(temp.filePath(QStringLiteral("blocked")));
        QVERIFY(blocker.open(QIODevice::WriteOnly));
        blocker.close();
        write(QByteArray("{\"output_folder\": \"") + temp.filePath(QStringLiteral("blocked/letitedit")).toUtf8()
              + QByteArray("\"}"));
        QCOMPARE(setupProjectsFolderToKeep(settings, fallback), QString());
        const QString chosen = temp.filePath(QStringLiteral("Videos/letitedit"));
        write(QByteArray("{\"output_folder\": \"") + chosen.toUtf8() + QByteArray("\"}"));
        QCOMPARE(setupProjectsFolderToKeep(settings, fallback), QDir::cleanPath(chosen));
        QVERIFY(QFileInfo(chosen).isDir());
    }

    void learningStaysInLetiteditsOwnFolder()
    {
        // review A5: Learn's jobs went to <Projects>/../Learning: with setup's default that is the person's own Videos
        // folder (or a drive's root for D:\letitedit)
        const QString work = QStringLiteral("/home/p/Documents");
        QCOMPARE(learnJobsFolder(work, QStringLiteral("/home/p/.local/share/appdata"), false),
                 QStringLiteral("/home/p/Documents/letitedit/Learning"));
        QCOMPARE(learnJobsFolder(work, QStringLiteral("/tmp/test-window"), true),
                 QStringLiteral("/tmp/test-window/Learning")); // a test window keeps its own
    }
};

QTEST_GUILESS_MAIN(TestSetupProjectsFolder)
#include "test_setup_projects_folder.moc"
