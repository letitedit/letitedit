/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "letitedit/chat/runnerstart.h"

#include <QJsonDocument>
#include <QtTest>

// #237 review A2: the runner's "no media" stop came before "started"; the chat ignored it, and when the runner ended it
// sent the video to the window's AI, which made it from the same empty folder.
class TestRunnerStart : public QObject
{
    Q_OBJECT

    static QJsonObject line(const char *json) { return QJsonDocument::fromJson(json).object(); }

private slots:
    void aStopBeforeTheStartEndsTheVideo()
    {
        QCOMPARE(aiRunnerBeforeStart(line("{\"event\": \"stopped\", \"code\": \"no_media\", \"message\": \"none\"}")),
                 'r');
        QCOMPARE(aiRunnerBeforeStart(line("{\"event\": \"stopped\", \"code\": \"cancelled\"}")), 'r');
    }

    void theRunnersOwnTroubleLeavesTheVideoToTheWindow()
    {
        QCOMPARE(aiRunnerBeforeStart(line("{\"event\": \"stopped\", \"code\": \"error\", \"message\": \"x\"}")),
                 char(0));
    }

    void aFallbackStillGoesToTheWindow()
    {
        QCOMPARE(aiRunnerBeforeStart(line("{\"event\": \"fallback\", \"reason\": \"Turbo\"}")), 'f');
        QCOMPARE(aiRunnerBeforeStart(line("{\"event\": \"started\", \"project\": \"/p/v.mlt\"}")), 's');
        QCOMPARE(aiRunnerBeforeStart(line("{\"event\": \"progress\", \"message\": \"Part 1\"}")), char(0));
    }
};

QTEST_GUILESS_MAIN(TestRunnerStart)
#include "test_runner_start.moc"
