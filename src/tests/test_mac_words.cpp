/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * letitedit: a Mac's words for the person's computer (src/letitedit/mac/macwords.h).
 */
#include "letitedit/mac/macwords.h"

#include <QCoreApplication>
#include <QtTest>

class TestMacWords : public QObject
{
    Q_OBJECT

private slots:
    void words_data()
    {
        QTest::addColumn<QString>("text");
        QTest::addColumn<QString>("mac");
        QTest::newRow("this") << "None is on this PC yet." << "None is on this Mac yet.";
        QTest::newRow("start") << "This PC" << "This Mac";
        QTest::newRow("the") << "waiting for the PC to be free" << "waiting for the Mac to be free";
        QTest::newRow("possessive") << "the PC's Edge or Chrome" << "the Mac's Edge or Chrome";
        QTest::newRow("windows") << "letitedit's version, Windows and your PC" << "letitedit's version, macOS and your Mac";
        QTest::newRow("twice") << "on this PC, from this PC" << "on this Mac, from this Mac";
        QTest::newRow("inside a word") << "PCM audio, UPC, PCs" << "PCM audio, UPC, PCs";
        QTest::newRow("none") << "Nothing to change" << "Nothing to change";
    }
    void words()
    {
        QFETCH(QString, text);
        QFETCH(QString, mac);
        QCOMPARE(letitedit::macWords(text), mac);
    }

    void onThisComputer()
    {
#ifdef Q_OS_MAC
        QCOMPARE(letitedit::onThisComputer("on this PC"), QStringLiteral("on this Mac"));
#else
        QCOMPARE(letitedit::onThisComputer("on this PC"), QStringLiteral("on this PC"));
#endif
    }

    void translator()
    {
        letitedit::MacWordsTranslator mac;
        QCoreApplication::installTranslator(&mac);
        QCOMPARE(QCoreApplication::translate("Ctx", "None is on this PC yet."), QStringLiteral("None is on this Mac yet."));
        QCOMPARE(QCoreApplication::translate("Ctx", "%n file(s) on this PC", nullptr, 2),
                 QStringLiteral("2 file(s) on this Mac"));
        QCOMPARE(QCoreApplication::translate("Ctx", "Nothing to change"), QStringLiteral("Nothing to change"));
        QCoreApplication::removeTranslator(&mac);
        QCOMPARE(QCoreApplication::translate("Ctx", "None is on this PC yet."), QStringLiteral("None is on this PC yet."));
    }
};

QTEST_GUILESS_MAIN(TestMacWords)
#include "test_mac_words.moc"
