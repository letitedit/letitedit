/*
 * Copyright (c) 2013-2026 Meltytech, LLC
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

#ifndef AUDIOLEVELSTASK_H
#define AUDIOLEVELSTASK_H

#include <MltProducer.h>
#include <MltProfile.h>
#include <QList>
#include <QPersistentModelIndex>
#include <QPointer>
#include <QRunnable>

#include <memory>

class AudioLevelsTask : public QRunnable
{
public:
    AudioLevelsTask(Mlt::Producer &producer, QObject *object, const QModelIndex &index);
    virtual ~AudioLevelsTask();
    static void start(Mlt::Producer &producer,
                      QObject *object,
                      const QModelIndex &index,
                      bool force = false);
    static void closeAll();
    bool operator==(AudioLevelsTask &b);

protected:
    void run();

private:
    Mlt::Producer *tempProducer();
    QString cacheKey();

    // letitedit (#258): the timeline's model keeps a list of every QPersistentModelIndex, without a lock. This task runs
    // on a worker thread, so it only carries the index: it is made, read and deleted on the window's thread.
    typedef std::shared_ptr<QPersistentModelIndex> Index;
    typedef QPair<Mlt::Producer *, Index> ProducerAndIndex;
    static Index windowIndex(const QModelIndex &index);
    void notifyQObjects(const Index &index);
    QList<ProducerAndIndex> producers() const;

    QPointer<QObject> m_object;
    QPointer<QObject> m_qmlProducer;
    QList<ProducerAndIndex>
        m_producers; // start() adds to it while the task runs: read a copy from producers()
    Mlt::Producer *const m_producer; // the first of them
    QScopedPointer<Mlt::Producer> m_tempProducer;
    bool m_isCanceled;
    bool m_isForce;
    Mlt::Profile m_profile;
};

#endif // AUDIOLEVELSTASK_H
