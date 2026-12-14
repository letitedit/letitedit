/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#pragma once

#include <functional>
#include <QJsonDocument>
#include <QJsonObject>
#include <QList>
#include <QObject>
#include <QPointer>
#include <QQueue>
#include <QScopedValueRollback>
#include <QTimer>
#include <QUndoStack>

// #231: the bridge serves its requests one at a time on the UI thread, in the order they arrived. Nothing is
// served while the person's own step is running (held(), checked again every 50 ms) or while an AI change is
// being prepared off the UI thread (suspend() until resume()). A request that waits in a nested event loop on
// purpose, such as a test input that opens a menu or a dialog, lets later requests run inside it (Yield).
class BridgeRequestQueue
{
public:
    using Task = std::function<void()>;

    BridgeRequestQueue(QObject *context, std::function<bool()> held)
        : m_context(context)
        , m_held(std::move(held))
    {}

    void enqueue(QObject *client, Task task)
    {
        m_entries.enqueue({client, std::move(task)});
        schedule();
    }

    // The next part of a request already started: it runs ahead of later requests.
    void prepend(QObject *client, Task task)
    {
        m_entries.prepend({client, std::move(task)});
        schedule();
    }

    // An AI change for client is being prepared off the UI thread: nothing else runs until resume().
    void suspend(QObject *client)
    {
        m_suspended = true;
        m_suspendedFor = client;
    }

    void resume(QObject *client, Task next)
    {
        m_suspended = false;
        m_suspendedFor = nullptr;
        prepend(client, std::move(next));
    }

    bool suspended() const { return m_suspended; }

    // The person's step is running or an AI change is being prepared: requests wait.
    bool held() const { return m_suspended || m_held(); }

    // Whether client has a request waiting, running or being prepared. Its next request must wait its turn,
    // so the replies on one connection keep the order of its requests.
    bool busyWith(const QObject *client) const
    {
        if (m_suspended && m_suspendedFor == client)
            return true;
        for (const auto &running : m_running)
            if (running == client)
                return true;
        for (const auto &entry : m_entries)
            if (entry.client == client)
                return true;
        return false;
    }

    // While it lives, the running request waits in a nested event loop and later requests may run inside it.
    class Yield
    {
    public:
        explicit Yield(BridgeRequestQueue &queue)
            : m_yielding(queue.m_yielding, true)
        {
            queue.schedule();
        }

    private:
        QScopedValueRollback<bool> m_yielding;
    };

    void schedule()
    {
        if (m_timer || m_entries.isEmpty() || m_suspended || (!m_running.isEmpty() && !m_yielding))
            return;
        // Leave the caller first (readyRead cannot fire recursively for the same socket). While the person's
        // step runs, look again every 50 ms: it may also have started after this was scheduled.
        m_timer = true;
        QTimer::singleShot(m_held() ? 50 : 0, m_context, [this] {
            m_timer = false;
            if (m_entries.isEmpty() || m_suspended || (!m_running.isEmpty() && !m_yielding))
                return; // whatever holds the queue schedules it again when it ends
            if (m_held()) {
                schedule();
                return;
            }
            run(m_entries.dequeue());
            schedule();
        });
    }

private:
    struct Entry
    {
        QPointer<QObject> client;
        Task task;
    };

    void run(Entry entry)
    {
        struct Running
        {
            BridgeRequestQueue &queue;
            QScopedValueRollback<bool> yielding;
            Running(BridgeRequestQueue &q, QObject *client)
                : queue(q)
                , yielding(q.m_yielding, false)
            {
                queue.m_running.append(client);
            }
            ~Running() { queue.m_running.removeLast(); }
        } running(*this, entry.client);
        entry.task();
    }

    QObject *m_context;
    std::function<bool()> m_held;
    QQueue<Entry> m_entries;
    QList<QPointer<QObject>> m_running;
    QPointer<QObject> m_suspendedFor;
    bool m_suspended = false;
    bool m_yielding = false;
    bool m_timer = false;
};

// A ping only says that the window is there and which project it shows: it is answered at once, even while
// requests wait, unless the same connection has a request before it.
inline bool bridgeLineIsPing(const QByteArray &line)
{
    const QJsonDocument doc = QJsonDocument::fromJson(line);
    return doc.isObject()
           && doc.object().value(QLatin1String("method")).toString() == QLatin1String("ping");
}

// An undo macro is open (a step that is still being built, such as Remove pauses while it fits the music).
// While it is open the stack can neither undo nor redo, and the open step is already counted.
inline bool undoMacroOpen(const QUndoStack *stack)
{
    return stack && !stack->canRedo() && stack->count() > stack->index();
}

// Whether the person's own step is running: a long task's dialog or a progress dialog of theirs is pumping
// events (longTask), or one of their undo macros is still open. AI requests then wait for it to finish.
inline bool bridgeHeldByPerson(bool longTask, const QUndoStack *stack)
{
    return longTask || undoMacroOpen(stack);
}
