/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
// letitedit #231: the bridge's request queue and the person's open step.

#include "dialogs/longuitask.h"
#include "letitedit/bridge/bridgerequestqueue.h"

#include <QElapsedTimer>
#include <QEventLoop>
#include <QtTest>

namespace {

// Runs the event loop until done() or the time is up.
template<class Done>
bool spinUntil(Done done, int ms = 1000)
{
    QElapsedTimer clock;
    clock.start();
    while (!done() && clock.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
    return done();
}

void spinFor(int ms)
{
    QElapsedTimer clock;
    clock.start();
    while (clock.elapsed() < ms)
        QCoreApplication::processEvents(QEventLoop::AllEvents, 10);
}

// A step that counts its undo and redo calls and sets a value, like a real edit.
class SetValue : public QUndoCommand
{
public:
    SetValue(int &value, int to, int *undos = nullptr, const QString &text = QString())
        : QUndoCommand(text)
        , m_value(value)
        , m_to(to)
        , m_undos(undos)
    {}
    void redo() override
    {
        m_from = m_value;
        m_value = m_to;
    }
    void undo() override
    {
        m_value = m_from;
        if (m_undos)
            ++*m_undos;
    }

private:
    int &m_value;
    int m_to, m_from = 0;
    int *m_undos;
};

} // namespace

class TestBridgeRequestQueue : public QObject
{
    Q_OBJECT

private slots:
    void runsInOrderOneAtATime()
    {
        QObject context, a, b;
        BridgeRequestQueue queue(&context, [] { return false; });
        QStringList ran;
        bool insideFirst = false;
        queue.enqueue(&a, [&] {
            insideFirst = true;
            spinFor(
                40); // a request that pumps events (an Undo's long task) never lets the next one in
            ran << "1";
            insideFirst = false;
        });
        queue.enqueue(&b, [&] {
            QVERIFY(!insideFirst);
            ran << "2";
        });
        queue.enqueue(&a, [&] { ran << "3"; });
        QVERIFY(spinUntil([&] { return ran.size() == 3; }));
        QCOMPARE(ran, QStringList({"1", "2", "3"}));
    }

    void waitsWhileThePersonsStepRuns()
    {
        QObject context, client;
        bool personBusy = true;
        BridgeRequestQueue queue(&context, [&] { return personBusy; });
        bool ran = false;
        queue.enqueue(&client, [&] { ran = true; });
        spinFor(150);
        QVERIFY(!ran);
        QVERIFY(queue.held());
        personBusy = false;
        QVERIFY(spinUntil([&] { return ran; }, 500));
        QVERIFY(!queue.held());
    }

    void aSuspendedQueueWaitsForItsResume()
    {
        QObject context, a, b;
        BridgeRequestQueue queue(&context, [] { return false; });
        QStringList ran;
        queue.enqueue(&a, [&] {
            ran << "prepare";
            queue.suspend(&a);
        });
        queue.enqueue(&b, [&] { ran << "other"; });
        QVERIFY(spinUntil([&] { return !ran.isEmpty(); }));
        spinFor(80);
        QCOMPARE(ran, QStringList({"prepare"}));
        QVERIFY(queue.held());
        queue.resume(&a, [&] { ran << "commit"; });
        QVERIFY(spinUntil([&] { return ran.size() == 3; }));
        QCOMPARE(ran, QStringList({"prepare", "commit", "other"}));
    }

    void busyWithKeepsOneConnectionsOrder()
    {
        QObject context, a, b;
        bool personBusy = true;
        BridgeRequestQueue queue(&context, [&] { return personBusy; });
        QVERIFY(!queue.busyWith(&a));
        queue.enqueue(&a, [] {});
        QVERIFY(queue.busyWith(&a));  // a's ping waits behind a's request
        QVERIFY(!queue.busyWith(&b)); // b's ping is answered at once although the queue is held
        personBusy = false;
        bool seenRunning = false;
        queue.enqueue(&b, [&] { seenRunning = queue.busyWith(&b); });
        QVERIFY(spinUntil([&] { return !queue.busyWith(&a) && !queue.busyWith(&b); }));
        QVERIFY(seenRunning);
        queue.suspend(&a);
        QVERIFY(queue.busyWith(&a));
        QVERIFY(!queue.busyWith(&b));
        queue.resume(&a, [] {});
        QVERIFY(spinUntil([&] { return !queue.busyWith(&a); }));
    }

    void aYieldingRequestLetsTheNextOneRun()
    {
        // A test click that opens a menu waits in the menu's event loop. The key that closes it is the next request.
        QObject context, a, b;
        BridgeRequestQueue queue(&context, [] { return false; });
        bool closed = false, closedInside = false;
        queue.enqueue(&a, [&] {
            const BridgeRequestQueue::Yield yield(queue);
            closedInside = spinUntil([&] { return closed; }, 1000);
        });
        queue.enqueue(&b, [&] { closed = true; });
        QVERIFY(spinUntil([&] { return closed; }, 2000));
        QVERIFY(closedInside);
        // and once it ends, requests are one at a time again
        bool insideFirst = false, overlapped = false;
        queue.enqueue(&a, [&] {
            insideFirst = true;
            spinFor(40);
            insideFirst = false;
        });
        queue.enqueue(&b, [&] { overlapped = insideFirst; });
        QVERIFY(spinUntil([&] { return !queue.busyWith(&b); }));
        QVERIFY(!overlapped);
    }

    void pingLinesAreRecognized()
    {
        QVERIFY(bridgeLineIsPing(R"({"id":1,"method":"ping"})"));
        QVERIFY(bridgeLineIsPing(R"({"method":"ping","params":{}})"));
        QVERIFY(!bridgeLineIsPing(R"({"id":1,"method":"state"})"));
        QVERIFY(!bridgeLineIsPing(R"({"id":1,"method":"pingx"})"));
        QVERIFY(!bridgeLineIsPing("not json"));
    }

    void aPersonsOpenStepHoldsTheQueue()
    {
        // Remove pauses keeps its step open while Add music's progress dialog fits the music again.
        QUndoStack stack;
        int value = 0;
        QVERIFY(!bridgeHeldByPerson(false, &stack));
        stack.beginMacro("Remove pauses"); // the very first step
        QVERIFY(bridgeHeldByPerson(false, &stack));
        stack.push(new SetValue(value, 1));
        QVERIFY(bridgeHeldByPerson(false, &stack));
        stack.endMacro();
        QVERIFY(!bridgeHeldByPerson(false, &stack));
        stack.push(new SetValue(value, 2));
        stack.undo(); // Redo is offered: no open step
        QVERIFY(stack.canRedo());
        QVERIFY(!bridgeHeldByPerson(false, &stack));
        stack.beginMacro("Add music");
        QVERIFY(bridgeHeldByPerson(false, &stack));
        stack.endMacro();
        QVERIFY(!bridgeHeldByPerson(false, &stack));
        QVERIFY(bridgeHeldByPerson(true, &stack)); // a long task's dialog
    }

    void aProgressDialogStepCountsAsALongTask()
    {
        QVERIFY(!LongUiTask::processingEvents());
        {
            const LongUiTask::Busy busy;
            QVERIFY(LongUiTask::processingEvents());
            {
                const LongUiTask::Busy inner; // Remove pauses fitting its music through Add music
                QVERIFY(LongUiTask::processingEvents());
            }
            QVERIFY(LongUiTask::processingEvents());
        }
        QVERIFY(!LongUiTask::processingEvents());
    }
};

QTEST_GUILESS_MAIN(TestBridgeRequestQueue)
#include "test_bridge_request_queue.moc"
