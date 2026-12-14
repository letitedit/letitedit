/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#pragma once

#include "shotcut_mlt_properties.h"

#include <MltFilter.h>
#include <memory>
#include <vector>
#include <QScopedValueRollback>
#include <QUndoCommand>

// A cut reference cannot protect the playlist entry that the consumer reads.
// Keep the consumer stopped until the model has adjusted the background and
// pinned filters for the final duration, including during history replay.
template<class Model, class Hold>
class AiEditBatch final : public QUndoCommand
{
    Model &model;
    std::vector<std::unique_ptr<QUndoCommand>> steps;
    bool first = true;
    // #78 review (B1): QUndoStack moves its index only after undo() or redo() returns. A nested event loop
    // inside a step (a whole-track restore's wait) must never run this batch again from the top.
    bool running = false;

    // A bounded effect may happen to end exactly on the new last frame.
    // Restore both the original ranges and the model's previous end marker
    // before it decides which filters follow the end during Undo.
    struct Range
    {
        QByteArray service;
        int in, out;
    };
    std::vector<Range> bounds;
    int previousEnd = -1;

    void rememberBounds()
    {
        auto *master = model.tractor();
        if (!master || !master->get(kFilterOutProperty))
            return;
        previousEnd = master->get_int(kFilterOutProperty);
        for (int i = 0; i < master->filter_count(); ++i) {
            std::unique_ptr<Mlt::Filter> f(master->filter(i));
            if (f && !f->get_int("_loader") && !f->get_int(kShotcutHiddenProperty))
                bounds.push_back({QByteArray(f->get("mlt_service")), f->get_in(), f->get_out()});
        }
    }

    void restoreBounds()
    {
        auto *master = model.tractor();
        if (!master || previousEnd < 0 || master->get_int(kFilterOutProperty) == previousEnd)
            return;
        auto range = bounds.cbegin();
        for (int i = 0; i < master->filter_count() && range != bounds.cend(); ++i) {
            std::unique_ptr<Mlt::Filter> f(master->filter(i));
            if (!f || f->get_int("_loader") || f->get_int(kShotcutHiddenProperty))
                continue;
            if (range->service == f->get("mlt_service")
                && (range->in != f->get_in() || range->out != f->get_out()))
                f->set_in_and_out(range->in, range->out);
            ++range;
        }
        master->set(kFilterOutProperty, previousEnd);
    }

    struct Mutation
    {
        Hold hold;
        Model &model;
        explicit Mutation(Model &m)
            : model(m)
        {
            model.beginBulkUpdate();
        }
        ~Mutation() { model.endBulkUpdate(); }
    };

    void reverse()
    {
        for (auto it = steps.rbegin(); it != steps.rend(); ++it)
            (*it)->undo();
        restoreBounds();
    }

public:
    AiEditBatch(Model &m, const QString &label)
        : QUndoCommand(label)
        , model(m)
    {}

    // Commands have to be constructed in sequence (a later one can address
    // a newly inserted track). Publish one history item only after success.
    template<class Build>
    void apply(Build build)
    {
        Mutation mutation(model);
        rememberBounds();
        try {
            build([this](QUndoCommand *step) {
                steps.emplace_back(step);
                step->redo();
            });
        } catch (...) {
            reverse();
            throw;
        }
    }

    void redo() override
    {
        if (first) {
            first = false; // QUndoStack::push after apply()
            return;
        }
        if (running)
            return;
        const QScopedValueRollback<bool> once(running, true);
        Mutation mutation(model);
        for (const auto &step : steps)
            step->redo();
    }

    void undo() override
    {
        if (running)
            return;
        const QScopedValueRollback<bool> once(running, true);
        Mutation mutation(model);
        reverse();
    }
};
