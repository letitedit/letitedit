/*
 * Copyright (c) 2020-2026 Meltytech, LLC
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 */

#ifndef LONGUITASK_H
#define LONGUITASK_H

#include <QCloseEvent>
#include <QFuture>
#include <QGuiApplication>
#include <QKeyEvent>
#include <QProgressDialog>
#include <QScopedValueRollback>
#include <QThread>
#include <QtConcurrent/QtConcurrent>
#include <qpa/qwindowsysteminterface.h>

class LongUiTask : public QProgressDialog
{
public:
    explicit LongUiTask(QString title);
    ~LongUiTask();

    template<class Ret>
    Ret wait(QString text, const QFuture<Ret> &future)
    {
        QScopedValueRollback<bool> guard(s_processingEvents, true);
        setLabelText(text);
        setRange(0, 0);
        while (!future.isFinished()) {
            setValue(0);
            pumpWhileWaiting(isVisible());
            QThread::msleep(20);
        }
        return future.result();
    }

    template<class Ret, class Func, class... Args>
    Ret runAsync(QString text, Func &&f, Args &&...args)
    {
        QFuture<Ret> future = QtConcurrent::run(f, std::forward<Args>(args)...);
        return wait<Ret>(text, future);
    }

    void reportProgress(QString text, int value, int max);
    static void cancel();
    static bool processingEvents() { return s_processingEvents; }

    // letitedit (#78 review, B1 and C1): a wait's pump. The person's keys and clicks never run inside the step being
    // undone (a second Ctrl+Z would undo it twice, Space would restart playback under it). Once the dialog shows it
    // is application-modal, and Qt drops the input aimed at the blocked windows; before that (its minimum duration)
    // processEventsWithoutInput() drops it the same way.
    static void pumpWhileWaiting(bool dialogShown)
    {
        if (dialogShown)
            QCoreApplication::processEvents();
        else
            processEventsWithoutInput();
    }

    // letitedit (#78, C2 and the live check of 12 Dec): pumps everything but the person's input, which is dropped.
    // It isn't kept for later with QEventLoop::ExcludeUserInputEvents: on Windows Qt then reads Ctrl, Shift and Alt
    // when it hands the key over, after they were let go, so Ctrl+S during a short Undo arrived as S and split a
    // clip. A lost key is harmless, a changed one is not. Typing in the chat still arrives (kTypingWhileWaiting).
    // maxtime as QCoreApplication::processEvents takes it (0: once).
    static void processEventsWithoutInput(int maxtime = 0)
    {
        const InputDropper dropper;
        if (maxtime > 0)
            QCoreApplication::processEvents(QEventLoop::AllEvents, maxtime);
        else
            QCoreApplication::processEvents();
        // what the pump took from the system but hasn't handed over yet belongs to the wait too
        QWindowSystemInterface::sendWindowSystemEvents(QEventLoop::AllEvents);
    }

    // A widget with this property set to true (the chat's message box and terminal) still gets what is typed into it
    // during a wait, while the AI edits. Enter is dropped there too: sending a message is a step of its own.
    static constexpr const char *kTypingWhileWaiting = "letiteditTypingWhileWaiting";

protected:
    // letitedit (#78 live check): Escape or the window's X hid the dialog while the wait went on
    void reject() override {}
    void closeEvent(QCloseEvent *event) override { event->ignore(); }

private:
    // While one lives, the person's input is dropped, except inside an event loop started meanwhile (a message box
    // opened by a timer must still take its click).
    class InputDropper : public QObject
    {
    public:
        InputDropper()
            : m_level(QThread::currentThread()->loopLevel())
        {
            qApp->installEventFilter(this);
        }

    protected:
        bool eventFilter(QObject *, QEvent *event) override
        {
            if (QThread::currentThread()->loopLevel() != m_level)
                return false;
            switch (event->type()) {
            case QEvent::ShortcutOverride:
                if (typingAllowed(event))
                    return false;
                event->accept(); // so it comes as a key press, dropped below, and starts no shortcut
                return true;
            case QEvent::KeyPress:
                return !typingAllowed(event);
            case QEvent::Close: // the main window's X or Alt+F4
                if (!event->spontaneous())
                    return false;
                event->ignore();
                return true;
            case QEvent::Shortcut:
            case QEvent::MouseButtonPress:
            case QEvent::MouseButtonRelease:
            case QEvent::MouseButtonDblClick:
            case QEvent::MouseMove:
            case QEvent::Wheel:
            case QEvent::ContextMenu:
            case QEvent::TouchBegin:
            case QEvent::TouchUpdate:
            case QEvent::TouchEnd:
            case QEvent::TabletPress:
            case QEvent::TabletMove:
            case QEvent::TabletRelease:
            case QEvent::NativeGesture:
                return true;
            default: // key releases too: they start nothing, and a key held before the wait must not stay "down"
                return false;
            }
        }

    private:
        static bool typingAllowed(QEvent *event)
        {
            const int key = static_cast<QKeyEvent *>(event)->key();
            const QObject *focus = QGuiApplication::focusObject();
            return key != Qt::Key_Return && key != Qt::Key_Enter && focus
                   && focus->property(kTypingWhileWaiting).toBool();
        }
        const int m_level;
    };

public:
    // letitedit #231: while one lives, a step of the person's that pumps events through a progress dialog of its
    // own (Add music, Remove pauses) counts as a long task, so the AI's requests wait for it as they do for wait().
    class Busy
    {
    public:
        Busy()
            : m_guard(s_processingEvents, true)
        {}

    private:
        QScopedValueRollback<bool> m_guard;
    };

private:
    inline static bool s_processingEvents = false;
};

#endif // LONGUITASK_H
