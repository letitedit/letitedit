/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#pragma once

#include <QMap>
#include <QPersistentModelIndex>

// Track names are a request format. Qt follows the original row across the
// model's insert/remove signals, even when the default names are reassigned.
class AiTrackRows
{
    QMap<QString, QPersistentModelIndex> targets;

public:
    void bind(const QString &name, const QModelIndex &index) { targets.insert(name, index); }

    int row(const QString &name) const
    {
        const auto index = targets.value(name);
        return index.isValid() ? index.row() : -1;
    }

    template<class Locked>
    int writable(const QString &name, Locked locked) const
    {
        const int r = row(name);
        return r >= 0 && !locked(r) ? r : -1;
    }
};
