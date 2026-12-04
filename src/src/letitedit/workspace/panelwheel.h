/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#pragma once
#include <QApplication>
#include <QEvent>
#include <QLineEdit>
#include <QWidget>

// A wheel over a closed value control belongs to its scroll area until the user clicks
// the control. Popup viewports keep receiving wheel events directly from Qt.
class PanelWheel final : public QObject
{
public:
    template<class T>
    static T *protect(T *control)
    {
        new PanelWheel(control);
        return control;
    }

private:
    explicit PanelWheel(QWidget *control) : QObject(control), m_control(control)
    {
        if (control->focusPolicy() == Qt::WheelFocus)
            control->setFocusPolicy(Qt::StrongFocus);
        // Opening a combo changes keyboard focus to its popup; on Windows its
        // FocusOut reason varies with the Qt style. Reset only on a real move away.
        connect(qApp, &QApplication::focusChanged, this, [this](QWidget *, QWidget *now) {
            if (now && now != m_control && !m_control->isAncestorOf(now)
                && now->window()->windowType() != Qt::Popup)
                m_clicked = false;
        });
        control->installEventFilter(this);
        for (auto *edit : control->findChildren<QLineEdit *>(Qt::FindDirectChildrenOnly))
            edit->installEventFilter(this);
    }

    bool eventFilter(QObject *, QEvent *event) override
    {
        switch (event->type()) {
        case QEvent::MouseButtonPress:
            m_clicked = true;
            break;
        case QEvent::Wheel:
            if (!m_clicked || !m_control->hasFocus()) {
                event->ignore();
                return true;
            }
            break;
        default:
            break;
        }
        return false;
    }

    QWidget *m_control;
    bool m_clicked = false;
};
