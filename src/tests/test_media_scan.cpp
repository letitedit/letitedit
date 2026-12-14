/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "letitedit/newvideo/mediascan.h"

#include <QJsonDocument>
#include <QtTest>

// #237: a folder New video can't list showed "0 media files shown" (the scan's end wrote over its error), and an
// empty folder passed Make my video. The scan's lines, as bridge/new_video_media.py writes them.
class TestMediaScan : public QObject
{
    Q_OBJECT

    static QJsonObject line(const char *json) { return QJsonDocument::fromJson(json).object(); }

private slots:
    void anUnreadableFolderStaysUnreadable()
    {
        NewVideo::MediaScan scan;
        scan.read(line("{\"error\": \"[Errno 13] Permission denied: '/media/clips'\"}"));
        QCOMPARE(scan.problem(0), 'u');
        QVERIFY(scan.error.contains(QStringLiteral("Permission denied")));
        QCOMPARE(scan.problem(2), char(0)); // files the person ticked are what the AI uses
    }

    void anEmptyFolderCantBeUsedWhole()
    {
        NewVideo::MediaScan scan;
        QCOMPARE(scan.problem(0), char(0)); // not scanned yet
        scan.read(line("{\"count\": 0}"));
        QCOMPARE(scan.problem(0), 'e');
        scan.reset();
        scan.read(line("{\"count\": 3}"));
        scan.read(line("{\"file\": {\"name\": \"a.mp4\"}}"));
        QCOMPARE(scan.problem(0), char(0));
    }

    void everyVideoNewVideoTakes()
    {
        // review A3: camcorder .m2ts, old phones' .3gp, .mpg and .wmv are footage too (what_was_filmed.VIDEO)
        for (const char *suffix : {"mp4", "mov", "mts", "m2ts", "wmv", "3gp", "mpg", "mpeg", "mxf", "webm"})
            QVERIFY2(NewVideo::videoSuffixes().contains(QLatin1String(suffix)), suffix);
        QCOMPARE(NewVideo::videoSuffixes().size(), 13);
    }
};

QTEST_GUILESS_MAIN(TestMediaScan)
#include "test_media_scan.moc"
