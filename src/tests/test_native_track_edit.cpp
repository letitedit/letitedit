/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: an AI edit made in place on the engine's own playlist. The window's track and the AI's track are MLT XML; the
 * diff's op list, applied to the live playlist (only the AI's new clips parsed), must leave it exactly as the engine
 * reads the AI's whole track; Undo must give back the very clips that were there; Redo the AI's again. Also: the
 * diff reads times exactly as the engine does.
 * Run with MLT_REPOSITORY (the engine's plugin folder) and MLT_PROFILES_PATH set when the engine is not installed.
 */
#include "letitedit/bridge/aieditbatch.h"
#include "letitedit/bridge/mlttrackedit.h"
#include "letitedit/bridge/aitrackrows.h"
#include "shotcut_mlt_properties.h"
#include <QStandardItemModel>
#include <QUndoStack>
#include "letitedit/bridge/playlistdiff.h"

#include <Mlt.h>
#include <functional>
#include <utility>
#include <QRandomGenerator>
#include <QtTest>

using namespace PlaylistDiff;

namespace {

// The command must hold playback through both mutations and the final flush.
int holds = 0;
struct ProbeHold
{
    ProbeHold() { ++holds; }
    ~ProbeHold() { --holds; }
};

struct DurationProbe
{
    Mlt::Tractor &timeline;
    Mlt::Tractor *tractor() { return &timeline; }
    int tracks[2] = {300, 180};
    int depth = 0, flushes = 0;
    bool unsafe = false;
    void beginBulkUpdate() { ++depth; }
    void modified()
    {
        unsafe |= holds == 0;
        if (depth)
            return;
        ++flushes;
        const int out = std::max(tracks[0], tracks[1]) - 1;
        for (int i = 0; i < timeline.filter_count(); ++i) {
            std::unique_ptr<Mlt::Filter> f(timeline.filter(i));
            if (f->get_out() == timeline.get_int(kFilterOutProperty))
                f->set_in_and_out(f->get_in(), out);
        }
        timeline.set(kFilterOutProperty, out);
    }
    void endBulkUpdate()
    {
        --depth;
        modified();
    }
};

class ChangeLength : public QUndoCommand
{
    DurationProbe &probe;
    int row, length;

public:
    ChangeLength(DurationProbe &p, int r, int n)
        : probe(p)
        , row(r)
        , length(n)
    {}
    void redo() override
    {
        std::swap(probe.tracks[row], length);
        probe.modified();
    }
    void undo() override { redo(); }
};

// A step that counts its calls and can run something inside its undo, as a nested event loop would.
class Counted : public QUndoCommand
{
public:
    int undos = 0, redos = 0;
    std::function<void()> inside;
    void redo() override { ++redos; }
    void undo() override
    {
        ++undos;
        if (auto run = std::exchange(inside, nullptr))
            run();
    }
};

struct Clip
{
    QString colour; // "" a gap
    int in = 0, out = 0;
    QString id;
    QString level;  // a brightness effect
    int share = -1; // the window's project: this entry plays clip share's element (a split clip)
};

Clip gap(int frames)
{
    Clip c;
    c.out = frames - 1;
    return c;
}

Clip clip(const QString &colour, int in, int out, const QString &id = QString())
{
    Clip c;
    c.colour = colour;
    c.in = in;
    c.out = out;
    c.id = id;
    return c;
}

QString clock(int frames, double fps)
{
    const double s = frames / fps;
    const int h = int(s / 3600), m = int((s - h * 3600) / 60);
    return QStringLiteral("%1:%2:%3")
        .arg(h, 2, 10, QLatin1Char('0'))
        .arg(m, 2, 10, QLatin1Char('0'))
        .arg(QString::number(s - h * 3600 - m * 60, 'f', 3).rightJustified(6, QLatin1Char('0')));
}

// window: the whole project as the editor writes it (times as clocks); else the AI's track (frames, root = playlist)
QString xmlOf(const QList<Clip> &clips, bool window, double fps = 30)
{
    QString producers, entries;
    for (int k = 0; k < clips.size(); ++k) {
        const Clip &c = clips.at(k);
        const auto t = [&](int f) { return window ? clock(f, fps) : QString::number(f); };
        if (c.colour.isEmpty()) {
            entries += QStringLiteral("<blank length=\"%1\"/>\n").arg(t(c.out + 1));
            continue;
        }
        if (window && c.share >= 0) {
            entries += QStringLiteral("<entry producer=\"producer%1\" in=\"%2\" out=\"%3\"/>\n")
                           .arg(c.share)
                           .arg(t(c.in), t(c.out));
            continue;
        }
        const QString id = (window ? QStringLiteral("producer") : QStringLiteral("p"))
                           + QString::number(window ? k : 500 - k);
        QString body = QStringLiteral("<property name=\"length\">5000</property><property "
                                      "name=\"mlt_service\">color</property>"
                                      "<property name=\"resource\">%1</property>")
                           .arg(c.colour);
        if (!c.id.isEmpty())
            body += QStringLiteral("<property name=\"letitedit_ai:id\">%1</property>").arg(c.id);
        if (!c.level.isEmpty())
            body += QStringLiteral("<filter><property name=\"mlt_service\">brightness</property>"
                                   "<property name=\"level\">%1</property></filter>")
                        .arg(c.level);
        producers += QStringLiteral("<producer id=\"%1\" in=\"0\" out=\"4999\">%2</producer>\n")
                         .arg(id, body);
        entries += QStringLiteral("<entry producer=\"%1\" in=\"%2\" out=\"%3\"/>\n")
                       .arg(id, t(c.in), t(c.out));
    }
    const QString head = QStringLiteral("<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<mlt "
                                        "LC_NUMERIC=\"C\" producer=\"%1\">\n")
                             .arg(window ? QStringLiteral("tractor0") : QStringLiteral("playlist1"));
    QString text = head + producers
                   + QStringLiteral(
                       "<playlist id=\"playlist1\"><property name=\"shotcut:name\">V1</property>\n")
                   + entries + QStringLiteral("</playlist>\n");
    if (window)
        text += QStringLiteral(
            "<producer id=\"black\" in=\"0\" out=\"99\"><property "
            "name=\"mlt_service\">color</property></producer>"
            "<playlist id=\"background\"><entry producer=\"black\" in=\"0\" out=\"99\"/></playlist>"
            "<tractor id=\"tractor0\"><property name=\"shotcut\">1</property>"
            "<track producer=\"background\"/><track producer=\"playlist1\"/></tractor>\n");
    return text + QStringLiteral("</mlt>\n");
}

// What a playlist plays, entry by entry, as the engine has it.
QStringList describe(Mlt::Playlist &p)
{
    QStringList out;
    for (int i = 0; i < p.count(); ++i) {
        Mlt::ClipInfo info;
        p.clip_info(i, &info);
        if (p.is_blank(i)) {
            out << QStringLiteral("gap %1").arg(info.frame_count);
            continue;
        }
        std::unique_ptr<Mlt::Producer> cut(p.get_clip(i));
        Mlt::Producer parent(cut->parent());
        QString line = QStringLiteral("%1 %2-%3")
                           .arg(QString::fromUtf8(parent.get("resource")))
                           .arg(info.frame_in)
                           .arg(info.frame_out);
        line += QStringLiteral(" x%1 frames=%2 length=%3")
                    .arg(info.repeat).arg(info.frame_count).arg(info.length);
        for (int f = 0; f < parent.filter_count(); ++f) {
            std::unique_ptr<Mlt::Filter> filter(parent.filter(f));
            if (filter && !filter->get_int("_loader"))
                line += QStringLiteral(" [%1 %2]")
                            .arg(QString::fromUtf8(filter->get("mlt_service")),
                                 QString::fromUtf8(filter->get("level")));
        }
        if (const char *id = parent.get("letitedit_ai:id"))
            line += QStringLiteral(" id=%1").arg(QString::fromUtf8(id));
        out << line;
    }
    return out;
}

QList<void *> objects(Mlt::Playlist &p)
{
    QList<void *> out;
    for (int i = 0; i < p.count(); ++i) {
        std::unique_ptr<Mlt::Producer> cut(p.get_clip(i));
        out << (p.is_blank(i) ? nullptr : static_cast<void *>(cut->get_producer()));
    }
    return out;
}

} // namespace

class TestNativeTrackEdit : public QObject
{
    Q_OBJECT
    std::unique_ptr<Mlt::Profile> m_profile;

    // The window's project loaded by the engine; returns its V1 playlist (the tractor kept alive in holder)
    std::unique_ptr<Mlt::Playlist> load(const QString &xml, std::unique_ptr<Mlt::Producer> &holder)
    {
        holder = std::make_unique<Mlt::Producer>(*m_profile, "xml-string", xml.toUtf8().constData());
        if (!holder->is_valid())
            return nullptr;
        Mlt::Tractor tractor(*holder);
        if (!tractor.is_valid())
            return nullptr;
        std::unique_ptr<Mlt::Producer> track(tractor.track(1));
        return track ? std::make_unique<Mlt::Playlist>(*track) : nullptr;
    }

    // Edit the window's track to the AI's in place; check Redo, Undo, Redo. Returns the plan (reason "checked").
    Plan run(const QList<Clip> &before, const QList<Clip> &after, double fps = 30)
    {
        Plan none;
        const QString window = xmlOf(before, true, fps), ai = xmlOf(after, false, fps);
        std::unique_ptr<Mlt::Producer> holder;
        auto live = load(window, holder);
        if (!live) {
            qWarning() << "the window's project didn't load";
            return none;
        }
        Mlt::Producer whole(*m_profile, "xml-string", ai.toUtf8().constData());
        Mlt::Playlist expected(whole);
        const QStringList want = describe(expected), was = describe(*live);
        const QList<void *> wasObjects = objects(*live);

        Document project(window), track(ai);
        const Playlist base = project.playlist(project.trackPlaylist(1), fps);
        const Playlist next = track.playlist(track.rootId(), fps);
        Plan plan = diff(base, next);
        if (!plan.native) {
            none.reason = plan.reason;
            return none;
        }
        QMap<int, NativeTrackEdit::Held> prepared;
        std::unique_ptr<Mlt::Producer> subsetProducer;
        if (!plan.parse.isEmpty()) {
            const QString subset = track.subset(track.rootId(),
                                                plan.parse,
                                                QStringLiteral("letitedit_native_subset"));
            subsetProducer = std::make_unique<Mlt::Producer>(*m_profile,
                                                             "xml-string",
                                                             subset.toUtf8().constData());
            Mlt::Playlist sub(*subsetProducer);
            prepared = NativeTrackEdit::preparedClips(sub, plan.parse);
            if (prepared.size() != plan.parse.size()) {
                qWarning() << "the subset didn't hold the new clips" << subset;
                return none;
            }
        }
        int rows = 0, changes = 0;
        NativeTrackEdit::MltPlaylistTarget::Hooks hooks;
        hooks.beginInsert = [&rows](int a, int b) { rows += b - a + 1; };
        hooks.beginRemove = [&rows](int a, int b) { rows += b - a + 1; };
        hooks.changed = [&changes](int) { ++changes; };
        NativeTrackEdit::MltPlaylistTarget target(*live, hooks);
        QString why;
        if (!NativeTrackEdit::matches(target, base, &why)) {
            qWarning() << "the engine's track isn't the one the diff read:" << why;
            return none;
        }
        NativeTrackEdit::Edit edit(plan.ops, prepared);
        if (!edit.isValid(&why)) {
            qWarning() << why;
            return none;
        }
        edit.redo(target);
        if (describe(*live) != want) {
            qWarning() << "redo:" << describe(*live) << "expected" << want;
            return none;
        }
        edit.undo(target);
        if (describe(*live) != was || objects(*live) != wasObjects) {
            qWarning() << "undo:" << describe(*live) << "expected" << was;
            return none;
        }
        edit.redo(target);
        if (describe(*live) != want) {
            qWarning() << "redo again:" << describe(*live);
            return none;
        }
        if (rows != 3 * (plan.removed + plan.inserted)) {
            // the timeline is told one row per entry removed or inserted, each time: redo, undo, redo
            qWarning() << "rows" << rows;
            return none;
        }
        plan.reason = QStringLiteral("checked");
        return plan;
    }

    QList<Clip> talk(int n)
    {
        QList<Clip> clips;
        for (int k = 0; k < n; ++k)
            clips << clip(QStringLiteral("#%1").arg(0x100000 + k * 4099, 6, 16, QLatin1Char('0')),
                          k * 10,
                          k * 10 + 29,
                          QStringLiteral("v1-%1").arg(k));
        return clips;
    }

private slots:
    void initTestCase()
    {
        const QByteArray repository = qgetenv("MLT_REPOSITORY");
        QVERIFY(Mlt::Factory::init(repository.isEmpty() ? nullptr : repository.constData()));
        m_profile = std::make_unique<Mlt::Profile>();
        m_profile->set_frame_rate(30, 1);
        m_profile->set_width(640);
        m_profile->set_height(360);
        m_profile->set_explicit(1);
    }

    void cleanupTestCase()
    {
        m_profile.reset();
        Mlt::Factory::close();
    }

    void originalTrackSurvivesRenumbering()
    {
        QStandardItemModel tracks(5, 1);
        AiTrackRows targets;
        const QStringList names{"V2", "V1", "A1", "A2", "A3"};
        for (int i = 0; i < names.size(); ++i) {
            tracks.setData(tracks.index(i, 0), names[i]);
            targets.bind(names[i], tracks.index(i, 0));
        }
        const auto locked = [&](int r) { return tracks.index(r, 0).data(Qt::UserRole).toBool(); };
        tracks.setData(tracks.index(4, 0), true, Qt::UserRole);
        tracks.removeRow(targets.writable("A1", locked));
        tracks.setData(tracks.index(2, 0), "A1");
        tracks.setData(tracks.index(3, 0), "A2");
        QCOMPARE(targets.writable("A2", locked), 2);
        QCOMPARE(targets.writable("A3", locked), -1);
        QCOMPARE(targets.row("A1"), -1);
        tracks.insertRow(targets.row("V1"));
        tracks.setData(tracks.index(0, 0), "V3");
        tracks.setData(tracks.index(1, 0), "V2");
        QCOMPARE(targets.writable("V2", locked), 0);
        QCOMPARE(targets.row("V1"), 2);
        QCOMPARE(targets.writable("A2", locked), 3);
        tracks.removeRow(targets.writable("A2", locked));
        QCOMPARE(targets.writable("A2", locked), -1);
        QCOMPARE(targets.writable("A3", locked), -1);
    }

    void aNestedUndoNeverRunsTheBatchTwice()
    {
        // #78 review (B1): a second Ctrl+Z pressed while the first one's whole-track restore waits re-enters
        // QUndoStack::undo() on the same command, before the stack has moved its index.
        Mlt::Tractor timeline(*m_profile);
        DurationProbe model{timeline};
        QUndoStack history;
        auto *earlier = new Counted;
        history.push(earlier);
        Counted *waits = nullptr;
        using Batch = AiEditBatch<DurationProbe, ProbeHold>;
        auto batch = std::make_unique<Batch>(model, "mixed");
        batch->apply([&](auto push) {
            push(new ChangeLength(model, 0, 150));
            waits = new Counted;
            push(waits);
        });
        history.push(batch.release());
        QCOMPARE(model.tracks[0], 150);
        waits->inside = [&history] { history.undo(); };
        history.undo();
        QCOMPARE(waits->undos, 1);
        QCOMPARE(model.tracks[0], 300); // undone once, not undone and done again
        QCOMPARE(earlier->undos, 0); // the second press is dropped, never applied to the wrong step
        QCOMPARE(history.index(), 1);
        history.redo();
        QCOMPARE(model.tracks[0], 150);
        QCOMPARE(waits->redos, 2); // apply, then this redo
    }

    void mixedEditHoldsPlaybackUntilFinalDuration()
    {
        Mlt::Filter master(*m_profile, "brightness");
        QVERIFY(master.is_valid());
        master.set_in_and_out(0, 179);
        Mlt::Tractor timeline(*m_profile);
        timeline.attach(master);
        timeline.set(kFilterOutProperty, 299);
        DurationProbe model{timeline};
        QUndoStack history;
        using Batch = AiEditBatch<DurationProbe, ProbeHold>;
        auto batch = std::make_unique<Batch>(model, "mixed");
        batch->apply([&](auto push) {
            push(new ChangeLength(model, 0, 150));
            push(new ChangeLength(model, 1, 300));
        });
        history.push(batch.release());
        QCOMPARE(history.count(), 1);
        for (int i = 1; i <= 3; ++i) {
            QCOMPARE(model.flushes, i);
            QCOMPARE(model.tracks[0], i == 2 ? 300 : 150);
            QCOMPARE(model.tracks[1], i == 2 ? 180 : 300);
            QCOMPARE(master.get_out(), 179);
            QCOMPARE(holds, 0);
            QVERIFY(!model.unsafe);
            if (i == 1)
                history.undo();
            else if (i == 2)
                history.redo();
        }
        Batch aborted(model, "conflict");
        QVERIFY_THROWS_EXCEPTION(int, aborted.apply([&](auto push) {
            push(new ChangeLength(model, 1, 123));
            throw 1;
        }));
        QCOMPARE(model.tracks[1], 300);
        QCOMPARE(history.count(), 1);
        // #231's failed-change check (#10's check 4) on the batch: the history cursor is where it was, and
        // nothing of the failed step comes back with Redo
        QCOMPARE(history.index(), 1);
        QVERIFY(!history.canRedo());
        history.undo();
        QCOMPARE(model.tracks[0], 300);
        QCOMPARE(model.tracks[1], 180);
        QCOMPARE(holds, 0);
        QVERIFY(!model.unsafe);
    }

    void shorteningToAFilterEndDoesNotPinItOnUndo()
    {
        Mlt::Tractor timeline(*m_profile);
        Mlt::Filter bounded(*m_profile, "brightness"), pinned(*m_profile, "brightness");
        bounded.set_in_and_out(5, 179);
        pinned.set_in_and_out(0, 299);
        timeline.attach(bounded);
        timeline.attach(pinned);
        timeline.set(kFilterOutProperty, 299);
        DurationProbe model{timeline};
        QUndoStack history;
        auto batch = std::make_unique<AiEditBatch<DurationProbe, ProbeHold>>(model, "shorten");
        batch->apply([&](auto push) { push(new ChangeLength(model, 0, 150)); });
        history.push(batch.release());
        for (int i = 0; i < 2; ++i) {
            QCOMPARE(bounded.get_out(), 179);
            QCOMPARE(pinned.get_out(), 179);
            history.undo();
            QCOMPARE(bounded.get_in(), 5);
            QCOMPARE(bounded.get_out(), 179);
            QCOMPARE(pinned.get_out(), 299);
            history.redo();
        }
    }

    void readsTimesAsTheEngine()
    {
        // the window writes clocks; the diff must read the frames the engine reads, at any rate
        for (double fps : {30.0, 29.97, 25.0, 60.0, 23.976}) {
            m_profile->set_frame_rate(fps == 29.97    ? 30000
                                      : fps == 23.976 ? 24000
                                                      : int(fps),
                                      fps == 29.97 || fps == 23.976 ? 1001 : 1);
            const double rate = m_profile->fps();
            QList<Clip> clips;
            for (int k = 0; k < 40; ++k) {
                clips << clip(QStringLiteral("#ff0000"), k * 37 + 3, k * 37 + 3 + 11 + k * 7);
                clips << gap(1 + k * 13);
            }
            const QString window = xmlOf(clips, true, rate);
            std::unique_ptr<Mlt::Producer> holder;
            auto live = load(window, holder);
            QVERIFY(live);
            Document doc(window);
            const Playlist p = doc.playlist(doc.trackPlaylist(1), rate);
            QVERIFY2(p.ok(), qPrintable(p.error));
            QCOMPARE(p.entries.size(), live->count());
            for (int i = 0; i < live->count(); ++i) {
                Mlt::ClipInfo info;
                live->clip_info(i, &info);
                if (live->is_blank(i)) {
                    QCOMPARE(p.entries[i].length(), info.frame_count);
                } else {
                    QCOMPARE(p.entries[i].in, info.frame_in);
                    QCOMPARE(p.entries[i].out, info.frame_out);
                }
            }
        }
        m_profile->set_frame_rate(30, 1);
    }

    void repeatedEntriesUseTheEngine()
    {
        QString xml = xmlOf(talk(2), false);
        xml.replace("<entry producer=\"p500\"", "<entry repeat=\"3\" producer=\"p500\"");
        Mlt::Producer holder(*m_profile, "xml-string", xml.toUtf8().constData());
        Mlt::Playlist repeated(holder);
        QCOMPARE(repeated.clip_start(1), 90);
        NativeTrackEdit::MltPlaylistTarget target(repeated);
        const auto once = Document(xmlOf(talk(2), false)).playlist("playlist1", 30);
        QVERIFY(!NativeTrackEdit::matches(target, once));
        const auto plain = Document(xmlOf(talk(1), false)).playlist("playlist1", 30);
        QVERIFY(plain.ok());
        const auto three = Document(xml).playlist("playlist1", 30);
        QVERIFY(!diff(plain, three).native);
        QVERIFY(!diff(three, plain).native);
    }

    void inlineProducersUseTheEngine()
    {
        const auto plain = Document(xmlOf(talk(1), false)).playlist("playlist1", 30);
        const QString child = QStringLiteral(
            "<mlt producer=\"p\"><playlist id=\"p\"><producer in=\"0\" out=\"29\">"
            "<property name=\"mlt_service\">color</property>"
            "<property name=\"resource\">red</property></producer></playlist></mlt>");
        const auto inlineClip = Document(child).playlist("p", 30);
        QVERIFY(!diff(plain, inlineClip).native);
        QVERIFY(!diff(inlineClip, plain).native);
        Mlt::Producer red(*m_profile, "xml-string", child.toUtf8().constData());
        Mlt::Playlist parsed(red);
        QCOMPARE(parsed.count(), 1);
        QCOMPARE(parsed.clip_length(0), 30);
    }

    void aWiredMixSurvivesTheFallbackAndUndo()
    {
        Mlt::Producer p(*m_profile, "color", "red"), b(*m_profile, "color", "blue");
        Mlt::Playlist live(*m_profile);
        live.append(p, 0, 29);
        live.append(p, 30, 69);
        live.append(b, 0, 39);
        QCOMPARE(live.mix(1, 10), 0);
        QVERIFY(live.is_mix(2));
        auto old = talk(4);
        old[1] = clip(old[0].colour, 30, 59, old[0].id);
        old[1].share = 0;
        auto base = Document(xmlOf(old, true)).playlist("playlist1", 30);
        base.entries[2].transition = true;
        auto next = base;
        next.entries[1].sharedSource = false;
        next.entries[1].labels["letitedit_ai:id"] = "separate";
        const auto plan = diff(base, next);
        QVERIFY(!plan.native);
        Mlt::Tractor tractor(*m_profile);
        tractor.set_track(live, 0);
        std::unique_ptr<Mlt::Producer> saved(tractor.track(0));
        Mlt::Playlist replacement(*m_profile);
        replacement.append(p, 0, 29);
        tractor.set_track(replacement, 0);
        tractor.set_track(*saved, 0);
        live.resize_clip(2, 0, 7);
        QCOMPARE(live.clip_length(1), 32);
        QCOMPARE(live.clip_length(3), 32);
        live.remove(2);
        QCOMPARE(live.count(), 3);
        QCOMPARE(live.clip_length(1), 40);
        QCOMPARE(live.clip_length(2), 40);
    }

    void deletingEitherTwinKeepsTheOtherObject()
    {
        auto twins = talk(2);
        twins[1] = clip(twins[0].colour, 0, 29, "second");
        for (int removed : {0, 1}) {
            const auto plan = run(twins, {twins.at(1 - removed)});
            QCOMPARE(plan.reason, QStringLiteral("checked"));
            QCOMPARE(plan.ops.size(), 1);
            QCOMPARE(plan.ops.first().kind, Op::Remove);
            QCOMPARE(plan.ops.first().index, removed);
        }
    }

    void trim()
    {
        auto after = talk(12);
        after[5].out -= 7;
        after[8].in += 3;
        const Plan plan = run(talk(12), after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.trimmed, 2);
        QVERIFY(plan.parse.isEmpty());
    }

    void removeInsertMove()
    {
        auto after = talk(15);
        after.remove(3, 2);
        after.insert(6, clip("#00ff00", 0, 44, "broll"));
        after.move(10, 1);
        const Plan plan = run(talk(15), after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QVERIFY(plan.inserted >= 2);
    }

    void undoGapClosureThenLift()
    {
        const auto clips = talk(3);
        std::unique_ptr<Mlt::Producer> holder;
        auto live = load(xmlOf(clips, true), holder);
        QVERIFY(live);
        const auto original = describe(*live);
        NativeTrackEdit::MltPlaylistTarget target(*live);
        QList<NativeTrackEdit::Held> lifted;
        struct Action : QUndoCommand
        {
            std::function<void()> forward, back;
            void redo() override { forward(); }
            void undo() override { back(); }
        };
        QUndoStack history;
        auto lift = new Action;
        lift->forward = [&] {
            lifted = target.take(1, 1);
            live->insert_blank(1, 29);
            std::unique_ptr<Mlt::Producer> gap(live->get_clip(1));
            gap->set(kUuidProperty, "lift-gap");
        };
        lift->back = [&] {
            std::unique_ptr<Mlt::Producer> gap(live->get_clip(1));
            if (QByteArray(gap->get(kUuidProperty)) == "lift-gap")
                target.take(1, 1);
            target.put(1, lifted);
        };
        history.push(lift);
        auto gaps = clips, closed = clips;
        gaps[1] = gap(30);
        closed.removeAt(1);
        const auto plan = diff(Document(xmlOf(gaps, true)).playlist("playlist1", 30),
                               Document(xmlOf(closed, false)).playlist("playlist1", 30));
        QVERIFY(plan.native);
        NativeTrackEdit::Edit edit(plan.ops, {});
        auto close = new Action;
        close->forward = [&] { edit.redo(target); };
        close->back = [&] { edit.undo(target); };
        history.push(close);
        for (int i = 0; i < 2; ++i) {
            QCOMPARE(live->count(), 2);
            history.undo();
            std::unique_ptr<Mlt::Producer> gap(live->get_clip(1));
            QCOMPARE(QByteArray(gap->get(kUuidProperty)), QByteArray("lift-gap"));
            history.undo();
            QCOMPARE(describe(*live), original);
            QCOMPARE(live->clip_start(2), 60);
            history.redo();
            history.redo();
        }
    }

    void gaps()
    {
        QList<Clip> before{clip("#ff0000", 0, 29, "a"),
                           gap(20),
                           clip("#0000ff", 0, 29, "b"),
                           gap(5),
                           clip("#00ff00", 0, 29, "c")};
        auto after = before;
        after[1] = gap(8);
        after.removeAt(3);
        after.insert(4, gap(30));
        QCOMPARE(run(before, after).reason, QStringLiteral("checked"));
    }

    void effectAndLabel()
    {
        auto before = talk(6), after = talk(6);
        after[2].level = "0.5";
        after[4].id = "renamed";
        const Plan plan = run(before, after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.parse, QList<int>{2});
        QCOMPARE(plan.labelled, 1);
        // a clip with no id gets the AI's (the window's hand-made clip)
        before[1].id.clear();
        QCOMPARE(run(before, talk(6)).labelled, 1);
    }

    void sharedParentOnAnotherTrackIsNeverRenamed()
    {
        const auto before = talk(1);
        auto after = before;
        after[0].id = "intro";
        QString xml = xmlOf(before, true);
        xml.replace("<tractor id=\"tractor0\">",
                    "<playlist id=\"locked\"><property name=\"shotcut:lock\">1</property>"
                    "<entry producer=\"producer0\" in=\"30\" out=\"59\"/></playlist>"
                    "<tractor id=\"tractor0\">");
        xml.replace("</tractor>", "<track producer=\"locked\"/></tractor>");
        std::unique_ptr<Mlt::Producer> holder;
        auto live = load(xml, holder);
        QVERIFY(live);
        Mlt::Tractor tractor(*holder);
        std::unique_ptr<Mlt::Producer> second(tractor.track(2));
        QVERIFY(second);
        Mlt::Playlist locked(*second);
        std::unique_ptr<Mlt::Producer> a(live->get_clip(0)), b(locked.get_clip(0));
        QVERIFY(a && b);
        QCOMPARE(a->parent().get_producer(), b->parent().get_producer());
        const auto was = describe(locked);
        const Document base(xml), next(xmlOf(after, false));
        const Plan plan = diff(base.playlist("playlist1", 30), next.playlist(next.rootId(), 30));
        QVERIFY2(plan.native, qPrintable(plan.reason));
        QCOMPARE(plan.labelled, 0);
        QCOMPARE(plan.parse, QList<int>{0});
        Mlt::Producer replacement(*m_profile, "xml-string", xmlOf(after, false).toUtf8().constData());
        Mlt::Playlist prepared(replacement);
        NativeTrackEdit::Edit edit(plan.ops, NativeTrackEdit::preparedClips(prepared, plan.parse));
        NativeTrackEdit::MltPlaylistTarget target(*live);
        QVERIFY(edit.isValid());
        edit.redo(target);
        QCOMPARE(describe(*live), describe(prepared));
        QCOMPARE(describe(locked), was);
        edit.undo(target);
        QCOMPARE(describe(locked), was);
        edit.redo(target);
        QCOMPARE(describe(locked), was);
    }

    void aSplitClipKeepsEachPartsLabel()
    {
        // the window's clip split in two: both parts play one element; the AI names the second part anew. Setting
        // the label on the element would rename the first part too: that part is put in again instead
        auto before = talk(4);
        before[3] = clip(before[0].colour, 40, 49, before[0].id);
        before[3].share = 0;
        auto after = before;
        after[3].share = -1;
        after[3].id = QStringLiteral("v1-new");
        const Plan plan = run(before, after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.labelled, 0);
        QCOMPARE(plan.removed + plan.inserted, 2);
    }

    void randomEdits()
    {
        QRandomGenerator rng(1978);
        int checked = 0;
        for (int round = 0; round < 80; ++round) {
            QList<Clip> before = talk(3 + int(rng.bounded(25)));
            for (int k = 2; k < before.size(); k += 4)
                before.insert(k, gap(1 + int(rng.bounded(30))));
            QList<Clip> after = before;
            for (int e = 0; e < 1 + int(rng.bounded(5)); ++e) {
                const int at = int(rng.bounded(after.size()));
                switch (rng.bounded(6)) {
                case 0:
                    if (!after[at].colour.isEmpty())
                        after[at].out = after[at].in + int(rng.bounded(80));
                    break;
                case 1:
                    if (after.size() > 1)
                        after.removeAt(at);
                    break;
                case 2:
                    after.insert(at,
                                 clip("#123456",
                                      int(rng.bounded(50)),
                                      90,
                                      QStringLiteral("n%1").arg(e)));
                    break;
                case 3:
                    after.insert(at, gap(1 + int(rng.bounded(40))));
                    break;
                case 4:
                    if (!after[at].colour.isEmpty())
                        after[at].level = QString::number(rng.bounded(9) / 10.0);
                    break;
                case 5:
                    after.move(at, int(rng.bounded(after.size())));
                    break;
                }
            }
            for (int k = after.size() - 1; k > 0; --k)
                if (after[k].colour.isEmpty() && after[k - 1].colour.isEmpty())
                    after.removeAt(k);
            const Plan plan = run(before, after);
            if (plan.reason.startsWith("a rewrite"))
                continue;
            QVERIFY2(plan.reason == QStringLiteral("checked"),
                     qPrintable(QStringLiteral("round %1: %2").arg(round).arg(plan.reason)));
            ++checked;
        }
        QVERIFY(checked > 40);
    }
};

QTEST_GUILESS_MAIN(TestNativeTrackEdit)
#include "test_native_track_edit.moc"
