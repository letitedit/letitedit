/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
// letitedit #78 review (B1, C1, C2) and its live check of 12 Dec: a long task's wait drops the person's keys and
// clicks, never runs them inside the step nor later (on Windows a held Ctrl+S came back as S and split a clip).
// Typing in the chat still arrives, and a message box opened meanwhile still takes its keys.

#include "dialogs/longuitask.h"

#include <QCloseEvent>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QGuiApplication>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QShortcutEvent>
#include <QTimer>
#include <QWindow>
#include <QtTest>
#include <qpa/qwindowsysteminterface.h>

namespace {

class KeyWindow : public QWindow
{
public:
    int keys = 0;
    int releases = 0;
    int clicks = 0;
    int shortcuts = 0;
    int closes = 0;

protected:
    bool event(QEvent *event) override
    {
        if (event->type() == QEvent::Shortcut)
            ++shortcuts;
        if (event->type() == QEvent::Close)
            ++closes;
        return QWindow::event(event);
    }
    void keyReleaseEvent(QKeyEvent *) override { ++releases; }
    void mousePressEvent(QMouseEvent *) override { ++clicks; }
    void keyPressEvent(QKeyEvent *event) override
    {
        ++keys;
        event->accept();
    }
};

void pressKey(QWindow *window, int key, Qt::KeyboardModifiers modifiers, const QString &text = QString())
{
    QWindowSystemInterface::handleKeyEvent(window, QEvent::KeyPress, key, modifiers, text);
}

void waitFor(int ms)
{
    QElapsedTimer clock;
    clock.start();
    while (clock.elapsed() < ms)
        LongUiTask::pumpWhileWaiting(false); // before the dialog shows
}

} // namespace

class TestLongUiTask : public QObject
{
    Q_OBJECT

private slots:
    void aWaitDropsThePersonsKeysAndClicks()
    {
        KeyWindow window;
        window.resize(200, 100);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        bool timerRan = false;
        QTimer::singleShot(0, this, [&timerRan] { timerRan = true; });
        // Ctrl+S and a click while an Undo's track restore waits
        pressKey(&window, Qt::Key_S, Qt::ControlModifier);
        QWindowSystemInterface::handleKeyEvent(&window, QEvent::KeyRelease, Qt::Key_K, Qt::NoModifier);
        QWindowSystemInterface::handleMouseEvent(&window,
                                                 QPointF(10, 10),
                                                 window.mapToGlobal(QPointF(10, 10)),
                                                 Qt::LeftButton,
                                                 Qt::LeftButton,
                                                 QEvent::MouseButtonPress);
        QWindowSystemInterface::handleCloseEvent(&window);
        waitFor(100);
        QVERIFY(timerRan); // the wait still serves timers, sockets and painting
        QTest::qWait(200); // and nothing arrives once it ends
        QCOMPARE(window.keys, 0);
        QCOMPARE(window.clicks, 0);
        QCOMPARE(window.closes, 0);
        QVERIFY(window.isVisible());
        QCOMPARE(window.releases, 1); // a key held before the wait doesn't stay "down"
        // the next key, pressed after the wait, works
        pressKey(&window, Qt::Key_S, Qt::ControlModifier);
        QTRY_COMPARE(window.keys, 1);
    }

    void aWaitStartsNoShortcut()
    {
        KeyWindow window;
        QTimer::singleShot(0, &window, [&window] {
            QShortcutEvent shortcut(QKeySequence(Qt::CTRL | Qt::Key_S), 1);
            QCoreApplication::sendEvent(&window, &shortcut);
        });
        waitFor(60);
        QCOMPARE(window.shortcuts, 0);
        QShortcutEvent shortcut(QKeySequence(Qt::CTRL | Qt::Key_S), 1);
        QCoreApplication::sendEvent(&window, &shortcut);
        QCOMPARE(window.shortcuts, 1);
    }

    void typingInTheChatStillArrivesButEnterDoesNot()
    {
        KeyWindow window;
        window.setProperty(LongUiTask::kTypingWhileWaiting, true);
        window.resize(200, 100);
        window.show();
        window.requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(&window));
        QCOMPARE(QGuiApplication::focusObject(), &window);
        pressKey(&window, Qt::Key_A, Qt::ShiftModifier, QStringLiteral("A"));
        pressKey(&window, Qt::Key_Return, Qt::NoModifier);
        waitFor(60);
        QTest::qWait(100);
        QCOMPARE(window.keys, 1);
    }

    void aMessageBoxOpenedDuringAWaitStillTakesItsKeys()
    {
        KeyWindow window;
        window.resize(200, 100);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        int keysInTheBox = -1;
        QTimer::singleShot(0, &window, [&] {
            QEventLoop box;
            QTimer::singleShot(100, &box, &QEventLoop::quit);
            pressKey(&window, Qt::Key_Escape, Qt::NoModifier);
            box.exec();
            keysInTheBox = window.keys;
        });
        waitFor(60);
        QCOMPARE(keysInTheBox, 1);
    }

    void inputWhileTheDialogShowsIsDroppedAsBefore()
    {
        // C1: a click on the toolbar's Undo while the long task's (application-modal) dialog shows must not run
        // once it closes
        KeyWindow window;
        window.resize(200, 100);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        QWindow dialog;
        dialog.setModality(Qt::ApplicationModal);
        dialog.resize(100, 50);
        dialog.show();
        QVERIFY(QTest::qWaitForWindowExposed(&dialog));
        QWindowSystemInterface::handleKeyEvent(&window,
                                               QEvent::KeyPress,
                                               Qt::Key_Z,
                                               Qt::ControlModifier);
        QElapsedTimer clock;
        clock.start();
        while (clock.elapsed() < 100)
            LongUiTask::pumpWhileWaiting(true);
        dialog.hide(); // the wait ends
        QTest::qWait(200);
        QCOMPARE(window.keys, 0);
    }

    void aTimedPumpDropsInputToo()
    {
        // C2: finishing a file drop, and drawing the export's scenes, pump without input as well
        KeyWindow window;
        window.resize(200, 100);
        window.show();
        QVERIFY(QTest::qWaitForWindowExposed(&window));
        pressKey(&window, Qt::Key_Delete, Qt::NoModifier);
        LongUiTask::processEventsWithoutInput(25);
        QTest::qWait(200);
        QCOMPARE(window.keys, 0);
    }
};

int main(int argc, char *argv[])
{
    if (!qEnvironmentVariableIsSet("QT_QPA_PLATFORM"))
        qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    TestLongUiTask test;
    return QTest::qExec(&test, argc, argv);
}

#include "test_long_ui_task.moc"
