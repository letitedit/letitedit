/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: the playlist diff (playlist XML -> op list) and the op list as one undoable edit (redo, undo, redo), on a
 * reference track, no engine. tests/test_native_track_edit.cpp runs the same op lists on the engine's playlist.
 */
#include "letitedit/bridge/nativetrackedit.h"
#include "letitedit/bridge/playlistdiff.h"

#include <QRandomGenerator>
#include <QtTest>

using namespace PlaylistDiff;

namespace {

struct Clip
{
    QString file; // "" for a gap
    int in = 0, out = 0;
    QString id;
    QString filter; // a brightness level, "" none
    int length = 100000;
    QString caption;
};

Clip gap(int frames)
{
    Clip c;
    c.out = frames - 1;
    return c;
}

Clip clip(const QString &file, int in, int out, const QString &id = QString())
{
    Clip c;
    c.file = file;
    c.in = in;
    c.out = out;
    c.id = id;
    return c;
}

QString time(int frames, double fps = 30)
{
    // as MLT writes times: hh:mm:ss.mmm
    const double s = frames / fps;
    const int h = int(s / 3600), m = int((s - h * 3600) / 60);
    const double sec = s - h * 3600 - m * 60;
    return QStringLiteral("%1:%2:%3")
        .arg(h, 2, 10, QLatin1Char('0'))
        .arg(m, 2, 10, QLatin1Char('0'))
        .arg(QString::number(sec, 'f', 3).rightJustified(6, QLatin1Char('0')));
}

// A project the way the editor writes it: producers first, then the playlists, then the main tractor. The track's
// playlist is "playlist1" (track 1 of the tractor; track 0 is the background).
QString project(const QList<Clip> &clips,
                bool times = true,
                const QString &idPrefix = QStringLiteral("chain"),
                bool shuffle = false)
{
    QString producers, entries;
    for (int k = 0; k < clips.size(); ++k) {
        const Clip &c = clips.at(k);
        if (c.file.isEmpty()) {
            entries += QStringLiteral("    <blank length=\"%1\"/>\n")
                           .arg(times ? time(c.out + 1) : QString::number(c.out + 1));
            continue;
        }
        const QString id = idPrefix + QString::number(shuffle ? 100 - k : k);
        QString props;
        // the editor and the tools write properties in different orders
        QStringList lines{QStringLiteral("<property name=\"length\">%1</property>").arg(c.length),
                          QStringLiteral("<property name=\"eof\">pause</property>"),
                          QStringLiteral("<property name=\"resource\">%1</property>").arg(c.file),
                          QStringLiteral(
                              "<property name=\"mlt_service\">avformat-novalidate</property>"),
                          QStringLiteral("<property name=\"meta.media.width\">%1</property>")
                              .arg(shuffle ? 1920 : 1280)};
        if (!c.id.isEmpty())
            lines << QStringLiteral("<property name=\"letitedit_ai:id\">%1</property>").arg(c.id);
        if (!c.caption.isEmpty())
            lines << QStringLiteral("<property name=\"shotcut:caption\">%1</property>")
                         .arg(c.caption);
        if (shuffle)
            std::reverse(lines.begin(), lines.end());
        for (const auto &l : lines)
            props += QStringLiteral("    ") + l + QLatin1Char('\n');
        if (!c.filter.isEmpty())
            props += QStringLiteral("    <filter id=\"filter%1\"><property "
                                    "name=\"mlt_service\">brightness</property>"
                                    "<property name=\"level\">%2</property></filter>\n")
                         .arg(shuffle ? 50 + k : k)
                         .arg(c.filter);
        producers += QStringLiteral("  <chain id=\"%1\" out=\"%2\">\n%3  </chain>\n")
                         .arg(id)
                         .arg(c.length - 1)
                         .arg(props);
        entries += QStringLiteral("    <entry producer=\"%1\" in=\"%2\" out=\"%3\"/>\n")
                       .arg(id,
                            times ? time(c.in) : QString::number(c.in),
                            times ? time(c.out) : QString::number(c.out));
    }
    return QStringLiteral(
               "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n"
               "<mlt LC_NUMERIC=\"C\" version=\"7.41.0\" producer=\"main_bin\">\n"
               "  <profile frame_rate_num=\"30\" frame_rate_den=\"1\" width=\"1280\" "
               "height=\"720\"/>\n"
               "  <playlist id=\"main_bin\"><property name=\"xml_retain\">1</property></playlist>\n"
               "  <producer id=\"black\" in=\"0\" out=\"99\"><property "
               "name=\"mlt_service\">color</property></producer>\n"
               "  <playlist id=\"background\"><entry producer=\"black\" in=\"0\" "
               "out=\"99\"/></playlist>\n")
           + producers
           + QStringLiteral(
               "  <playlist id=\"playlist1\">\n    <property name=\"shotcut:name\">V1</property>\n")
           + entries
           + QStringLiteral(
               "  </playlist>\n"
               "  <tractor id=\"tractor0\"><property name=\"shotcut\">1</property>\n"
               "    <track producer=\"background\"/>\n    <track producer=\"playlist1\"/>\n"
               "  </tractor>\n</mlt>\n");
}

// The AI's track the way the tools send it (_track_doc): the root is the playlist itself.
QString aiTrack(const QList<Clip> &clips)
{
    QString text = project(clips, false, QStringLiteral("producer"), true);
    text.replace(QStringLiteral("producer=\"main_bin\""), QStringLiteral("producer=\"playlist1\""));
    return text;
}

Playlist baseOf(const QList<Clip> &clips)
{
    Document doc(project(clips));
    return doc.playlist(doc.trackPlaylist(1), 30);
}

Playlist afterOf(const QList<Clip> &clips)
{
    Document doc(aiTrack(clips));
    return doc.playlist(doc.rootId(), 30);
}

// A track in memory: the reference Target. Each clip entry is its own object, so Undo must give back the same ones.
struct Item
{
    std::shared_ptr<void> clip;
    bool blank = false;
    int in = 0, out = -1;
    QMap<QString, QString> labels;
};

class ListTarget : public NativeTrackEdit::Target
{
public:
    QList<Item> items;
    int finished = 0;
    int count() const override { return items.size(); }
    NativeTrackEdit::Held at(int index) const override
    {
        const Item &i = items.at(index);
        return NativeTrackEdit::Held{i.clip, i.blank, i.in, i.out};
    }
    QList<NativeTrackEdit::Held> take(int index, int count) override
    {
        QList<NativeTrackEdit::Held> out;
        for (int k = 0; k < count; ++k) {
            const Item i = items.takeAt(index);
            out << NativeTrackEdit::Held{i.clip, i.blank, i.in, i.out};
            labelsOf.insert(i.clip.get(), i.labels);
        }
        return out;
    }
    void put(int index, const QList<NativeTrackEdit::Held> &entries) override
    {
        for (int k = 0; k < entries.size(); ++k) {
            const auto &h = entries.at(k);
            Item i{h.clip, h.blank, h.in, h.out, labelsOf.value(h.clip.get())};
            items.insert(index + k, i);
        }
    }
    void resize(int index, int in, int out) override
    {
        items[index].in = in;
        items[index].out = out;
    }
    QMap<QString, QString> labels(int index) const override { return items.at(index).labels; }
    void setLabels(int index, const QMap<QString, QString> &labels) override
    {
        for (auto it = labels.cbegin(); it != labels.cend(); ++it)
            if (it.value().isEmpty())
                items[index].labels.remove(it.key());
            else
                items[index].labels.insert(it.key(), it.value());
    }
    void finish() override { ++finished; }
    QHash<void *, QMap<QString, QString>> labelsOf; // a clip's labels travel with it
};

// The reference track holding a playlist's entries; entry k's object is the same pointer every time.
ListTarget targetOf(const Playlist &p, QList<std::shared_ptr<void>> *objects)
{
    ListTarget t;
    for (const auto &e : p.entries) {
        auto object = e.blank ? std::shared_ptr<void>() : std::make_shared<QByteArray>(e.signature);
        if (objects)
            *objects << object;
        t.items << Item{object, e.blank, e.in, e.out, e.labels};
    }
    return t;
}

// The AI's clips as parsed: each its own object, carrying its labels (as the engine's clip carries its properties).
QMap<int, NativeTrackEdit::Held> preparedFor(const Plan &plan,
                                             const Playlist &after,
                                             ListTarget &target)
{
    QMap<int, NativeTrackEdit::Held> out;
    for (int index : plan.parse) {
        const auto &e = after.entries.at(index);
        NativeTrackEdit::Held h;
        h.clip = std::make_shared<QByteArray>(e.signature);
        target.labelsOf.insert(h.clip.get(), e.labels);
        h.in = e.in;
        h.out = e.out;
        out.insert(index, h);
    }
    return out;
}

bool sameAs(const ListTarget &t,
            const Playlist &p,
            const QMap<int, NativeTrackEdit::Held> &prepared,
            QString *why)
{
    if (t.items.size() != p.entries.size()) {
        *why = QStringLiteral("%1 items, %2 expected").arg(t.items.size()).arg(p.entries.size());
        return false;
    }
    for (int k = 0; k < t.items.size(); ++k) {
        const Item &i = t.items.at(k);
        const auto &e = p.entries.at(k);
        const QByteArray *sig = static_cast<const QByteArray *>(i.clip.get());
        if (i.blank != e.blank || i.in != e.in || i.out != e.out
            || (!e.blank && (!sig || *sig != e.signature)) || (!e.blank && i.labels != e.labels)) {
            *why = QStringLiteral("item %1: %2-%3, expected %4-%5")
                       .arg(k)
                       .arg(i.in)
                       .arg(i.out)
                       .arg(e.in)
                       .arg(e.out);
            return false;
        }
    }
    Q_UNUSED(prepared)
    return true;
}

} // namespace

class TestPlaylistDiff : public QObject
{
    Q_OBJECT

    // The diff's ops give the AI's playlist; as one edit, Redo gives it, Undo gives the base back (the same objects),
    // Redo gives it again.
    Plan check(const QList<Clip> &before, const QList<Clip> &after, bool expectNative = true)
    {
        const Playlist base = baseOf(before), next = afterOf(after);
        if (!base.ok() || !next.ok()) {
            qWarning() << base.error << next.error;
            return Plan();
        }
        const Plan plan = diff(base, next);
        if (plan.native != expectNative) {
            qWarning() << "native" << plan.native << plan.reason;
            return Plan();
        }
        if (!plan.native)
            return plan;
        QString why;
        if (!sameEntries(applied(base.entries, plan.ops, next), next.entries, &why)) {
            qWarning() << "ops don't give the AI's playlist:" << why;
            return Plan();
        }
        QList<std::shared_ptr<void>> objects;
        ListTarget target = targetOf(base, &objects);
        const auto prepared = preparedFor(plan, next, target);
        NativeTrackEdit::Edit edit(plan.ops, prepared);
        if (!edit.isValid(&why) || !NativeTrackEdit::matches(target, base, &why)) {
            qWarning() << why;
            return Plan();
        }
        edit.redo(target);
        if (!sameAs(target, next, prepared, &why)) {
            qWarning() << "redo:" << why;
            return Plan();
        }
        edit.undo(target);
        for (int k = 0; k < objects.size(); ++k)
            if (target.items.at(k).clip != objects.at(k)) {
                qWarning() << "undo didn't give back entry" << k << "itself";
                return Plan();
            }
        if (!NativeTrackEdit::matches(target, base, &why)) {
            qWarning() << "undo:" << why;
            return Plan();
        }
        edit.redo(target);
        if (!sameAs(target, next, prepared, &why) || target.finished != 3) {
            qWarning() << "redo again:" << why;
            return Plan();
        }
        Plan ok = plan;
        ok.reason = QStringLiteral("checked");
        return ok;
    }

    QList<Clip> talk(int n)
    {
        QList<Clip> clips;
        for (int k = 0; k < n; ++k)
            clips << clip(QStringLiteral("/footage/talk.mov"),
                          k * 100,
                          k * 100 + 79,
                          QStringLiteral("v1-%1").arg(k));
        return clips;
    }

private slots:
    void readsMltTimesAsTheEngineDoes()
    {
        QCOMPARE(framesOf(QStringLiteral("45"), 30), 45);
        QCOMPARE(framesOf(QStringLiteral("00:00:01.500"), 30), 45);
        QCOMPARE(framesOf(QStringLiteral("00:00:10.483"), 60), 629); // lrint(628.98)
        QCOMPARE(framesOf(QStringLiteral("00:01:00.000"), 29.97), 1798);
        QCOMPARE(framesOf(QStringLiteral("01:00:00.000"), 25), 90000);
        QCOMPARE(framesOf(QStringLiteral("00:00:01:15"), 30), 45); // timecode
        QCOMPARE(framesOf(QStringLiteral("00:00:01;15"), 30), 45);
        QCOMPARE(framesOf(QStringLiteral("0x10"), 30), 16);
        QCOMPARE(framesOf(QStringLiteral("1:02.5"), 30), 1875);     // minutes:seconds
        QCOMPARE(framesOf(QStringLiteral("00:00:01,500"), 25), 38); // a decimal comma: lrint(37.5)
    }

    void readsAProjectAndATrack()
    {
        const QList<Clip> clips{clip("/a.mov", 0, 29, "a"), gap(15), clip("/b.mov", 10, 39, "b")};
        Document doc(project(clips));
        QVERIFY(doc.isValid());
        QCOMPARE(doc.trackPlaylist(1), QStringLiteral("playlist1"));
        QCOMPARE(doc.playlistName("playlist1"), QStringLiteral("V1"));
        const Playlist p = doc.playlist("playlist1", 30);
        QVERIFY2(p.ok(), qPrintable(p.error));
        QCOMPARE(p.entries.size(), 3);
        QCOMPARE(p.entries[0].in, 0);
        QCOMPARE(p.entries[0].out, 29);
        QVERIFY(p.entries[1].blank);
        QCOMPARE(p.entries[1].length(), 15);
        QCOMPARE(p.entries[2].in, 10);
        QCOMPARE(p.entries[2].sourceLength, 100000);
        QCOMPARE(p.entries[2].labels.value("letitedit_ai:id"), QStringLiteral("b"));
    }

    void anUnchangedClipReadsTheSameFromTheWindowAndFromTheAi()
    {
        // ids, property order, frames vs times, meta.* and the labels differ; what it plays doesn't
        QList<Clip> window{clip("/a.mov", 0, 29), clip("/b.mov", 10, 39)};
        window[1].filter = "0.8";
        QList<Clip> ai = window;
        ai[0].id = "v1-001";
        ai[1].id = "v1-002";
        const Playlist base = baseOf(window), next = afterOf(ai);
        QCOMPARE(base.entries[0].signature, next.entries[0].signature);
        QCOMPARE(base.entries[1].signature, next.entries[1].signature);
        QVERIFY(base.entries[0].signature != base.entries[1].signature);
        const Plan plan = check(window, ai);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.changed, 0);
        QCOMPARE(plan.labelled, 2); // the ids go on the live clips
        QVERIFY(plan.parse.isEmpty());
    }

    void propertyBoundariesAndAdjustmentFlagsAreEdits()
    {
        const auto xml = [](const QString &producer, const QString &entry) {
            return QStringLiteral("<mlt><producer id=\"p\">%1</producer><playlist id=\"v\">"
                                  "<entry producer=\"p\" in=\"0\" out=\"29\">%2</entry></playlist></mlt>")
                .arg(producer, entry);
        };
        const QString fx = "<property name=\"meta.fx_cut\">1</property>";
        const QString title = "<property name=\"argument\">Title\nauthor=Kim</property>";
        const QString split = "<property name=\"argument\">Title</property>"
                              "<property name=\"author\">Kim</property>";
        const auto checkPair = [](const QString &a, const QString &b) {
            const auto plan = diff(Document(a).playlist("v", 30), Document(b).playlist("v", 30));
            QVERIFY2(plan.native, qPrintable(plan.reason));
            QCOMPARE(plan.removed, 1);
            QCOMPARE(plan.inserted, 1);
            QVERIFY(revisionText(a, 30) != revisionText(b, 30));
        };
        checkPair(xml("", ""), xml(fx, ""));
        checkPair(xml("", ""), xml("", fx));
        checkPair(xml("<filter>" + title + "</filter>", ""),
                  xml("<filter>" + split + "</filter>", ""));
        checkPair(xml("", title), xml("", split));
    }

    void lengthsAreComparedInFramesEvenWhenShortening()
    {
        auto text = [](QString length, int out) {
            const auto prop = length.isEmpty() ? QString()
                : QStringLiteral("<property name=\"length\">%1</property>").arg(length);
            return QStringLiteral("<mlt><producer id=\"p\">%1</producer><playlist id=\"v\">"
                                  "<entry producer=\"p\" in=\"0\" out=\"%2\"/></playlist></mlt>")
                .arg(prop).arg(out);
        };
        const auto list = [&](QString length, int out) {
            return Document(text(length, out)).playlist("v", 30);
        };
        const auto base = list("120", 99);
        QCOMPARE(diff(base, list("00:00:04.000", 79)).trimmed, 1);
        QCOMPARE(revisionText(text("120", 99), 30), revisionText(text("00:00:04.000", 99), 30));
        QVERIFY(revisionText(text("120", 49), 30) != revisionText(text("60", 49), 30));
        for (int end : {49, 79}) {
            const auto next = list("60", end);
            const auto plan = diff(base, next);
            QCOMPARE(plan.trimmed, 0);
            QCOMPARE(plan.parse, QList<int>{0});
            QVERIFY(sameEntries(applied(base.entries, plan.ops, next), next.entries));
        }
        QCOMPARE(diff(list("120", 49), list("60", 49)).inserted, 1);
        QCOMPARE(diff(list("", 99), list("", 49)).inserted, 1);
    }

    void theFirstAutosaveIsNotAnEdit()
    {
        // #263: saving writes these on the project itself
        const auto text = [](const QString &title, const QString &saved, const QString &name) {
            return QStringLiteral("<mlt%1><playlist id=\"v\"><property name=\"shotcut:name\">%3</property>"
                                  "</playlist><tractor id=\"t\">%2<track producer=\"v\"/></tractor></mlt>")
                .arg(title, saved, name);
        };
        const QString title = QStringLiteral(" title=\"Shotcut version 26.9.27\"");
        const QString saved
            = QStringLiteral("<property name=\"shotcut:processingMode\">Native8Cpu</property>"
                             "<property name=\"shotcut:projectAudioChannels\">2</property>"
                             "<property name=\"shotcut:projectFolder\">0</property>");
        QCOMPARE(revisionText(text(title, saved, "V1"), 30), revisionText(text("", "", "V1"), 30));
        QVERIFY(revisionText(text(title, saved, "V1"), 30) != revisionText(text("", "", "V2"), 30));
    }

    void drawingAColourClipIsNotAnEdit()
    {
        const auto text = [](const QString &service, const QString &resource) {
            return QStringLiteral("<mlt><producer id=\"p\"><property name=\"resource\">%2</property>"
                                  "<property name=\"mlt_service\">%1</property></producer>"
                                  "<playlist id=\"v\"><entry producer=\"p\" in=\"0\" out=\"9\"/></playlist></mlt>")
                .arg(service, resource);
        };
        const auto list = [&](const QString &service, const QString &resource) {
            return Document(text(service, resource)).playlist("v", 30);
        };
        QCOMPARE(revisionText(text("color", "C:/a/red"), 30), revisionText(text("color", "red"), 30));
        QCOMPARE(diff(list("color", "C:/a/red"), list("color", "red")).changed, 0);
        QVERIFY(revisionText(text("color", "C:/a/red"), 30) != revisionText(text("color", "blue"), 30));
        QVERIFY(revisionText(text("avformat", "C:/a/red"), 30) != revisionText(text("avformat", "red"), 30));
    }

    void noChangeIsNoOp()
    {
        const Plan plan = check(talk(5), talk(5));
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QVERIFY(plan.ops.isEmpty());
    }

    void oneTrimIsOneOpAndParsesNothing()
    {
        auto after = talk(50);
        after[20].out -= 12;
        const Plan plan = check(talk(50), after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.ops.size(), 1);
        QCOMPARE(plan.ops[0].kind, Op::Trim);
        QCOMPARE(plan.ops[0].index, 20);
        QVERIFY(plan.parse.isEmpty());
    }

    void aTrimPastWhatTheSourceHasIsAReplace()
    {
        QList<Clip> before{clip("/a.mov", 0, 29, "a")};
        before[0].length = 40;
        auto after = before;
        after[0].out = 45; // the file has 40 frames
        const Plan plan = check(before, after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.trimmed, 0);
        QCOMPARE(plan.removed, 1);
        QCOMPARE(plan.inserted, 1);
        // longer but inside the file: a trim
        after[0].out = 39;
        const Plan inside = check(before, after);
        QCOMPARE(inside.trimmed, 1);
    }

    void deletesAndInsertsAreRuns()
    {
        auto after = talk(30);
        after.remove(10, 3); // a cut of three lines
        after.insert(20, clip("/broll/sea.mov", 0, 59, "broll-1"));
        const Plan plan = check(talk(30), after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.removed, 3);
        QCOMPARE(plan.inserted, 1);
        QCOMPARE(plan.ops.size(), 2);
        QCOMPARE(plan.parse, QList<int>{20});
    }

    void aMoveIsARemoveAndAnInsert()
    {
        auto after = talk(8);
        after.move(1, 6);
        const Plan plan = check(talk(8), after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.changed, 2);
    }

    void gapsChangeLength()
    {
        QList<Clip> before{clip("/a.mov", 0, 29, "a"), gap(30), clip("/b.mov", 0, 29, "b")};
        auto after = before;
        after[1] = gap(12);
        const Plan plan = check(before, after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.ops.size(), 1);
        QCOMPARE(plan.ops[0].kind, Op::Blank);
        QCOMPARE(plan.ops[0].out, 11);
        // a gap closed and one opened elsewhere
        QList<Clip> moved{clip("/a.mov", 0, 29, "a"), clip("/b.mov", 0, 29, "b"), gap(10)};
        QCOMPARE(check(before, moved).reason, QStringLiteral("checked"));
    }

    void aNewEffectReplacesTheClip()
    {
        auto after = talk(6);
        after[3].filter = "1.2";
        const Plan plan = check(talk(6), after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.removed, 1);
        QCOMPARE(plan.inserted, 1);
        QCOMPARE(plan.parse, QList<int>{3});
    }

    void aRenameIsALabel()
    {
        auto before = talk(4), after = talk(4);
        after[2].caption = "Opening line";
        const Plan plan = check(before, after);
        QCOMPARE(plan.reason, QStringLiteral("checked"));
        QCOMPARE(plan.changed, 0);
        QCOMPARE(plan.labelled, 1);
    }

    void aRewriteRebuildsTheTrack()
    {
        QList<Clip> after;
        for (int k = 0; k < 40; ++k)
            after << clip("/other.mov", k * 10, k * 10 + 8, QStringLiteral("n%1").arg(k));
        const Plan plan = check(talk(40), after, false);
        QVERIFY(!plan.native);
        QVERIFY2(plan.reason.startsWith("a rewrite"), qPrintable(plan.reason));
        // a small track changed throughout is still made in place (16 entries always are)
        QList<Clip> small;
        for (int k = 0; k < 6; ++k)
            small << clip("/other.mov", k * 10, k * 10 + 8);
        QCOMPARE(check(talk(6), small).reason, QStringLiteral("checked"));
    }

    void aChangeNextToATransitionRebuildsTheTrack()
    {
        // a transition is a tractor entry between two clips
        QString text = project(talk(4));
        text.replace(
            QStringLiteral("  <playlist id=\"playlist1\">"),
            QStringLiteral(
                "  <tractor id=\"tr9\"><property name=\"shotcut:transition\">lumaMix</property>"
                "<track producer=\"chain1\" in=\"0\" out=\"9\"/><track producer=\"chain2\" "
                "in=\"0\" out=\"9\"/></tractor>\n"
                "  <playlist id=\"playlist1\">"));
        text.replace(
            QStringLiteral("<entry producer=\"chain2\""),
            QStringLiteral(
                "<entry producer=\"tr9\" in=\"0\" out=\"9\"/>\n    <entry producer=\"chain2\""));
        Document doc(text);
        const Playlist base = doc.playlist("playlist1", 30);
        QVERIFY2(base.ok(), qPrintable(base.error));
        QCOMPARE(base.entries.size(), 5);
        QVERIFY(base.entries[2].transition);
        // the AI trims the clip after the transition
        Playlist after = base;
        after.entries[3].out -= 5;
        const Plan near = diff(base, after);
        QVERIFY(!near.native);
        QCOMPARE(near.reason, QStringLiteral("a change next to a transition"));
        // its labels changed (another id): rebuilt, never dropped
        Playlist relabelled = base;
        relabelled.entries[2].labels.insert(QStringLiteral("letitedit_ai:id"), QStringLiteral("t2"));
        const Plan labels = diff(base, relabelled);
        QVERIFY(!labels.native);
        QCOMPARE(labels.reason, QStringLiteral("a transition's labels changed"));
        // Even an exact frame match can require replacing a split neighbour.
        Playlist split = base;
        split.entries[1].sharedSource = true;
        Playlist renamed = split;
        renamed.entries[1].labels.insert("letitedit_ai:id", "detached");
        const auto replacement = diff(split, renamed);
        QVERIFY(!replacement.native);
        QCOMPARE(replacement.reason, QStringLiteral("a change next to a transition"));
        // a trim far from it is fine
        Playlist far = base;
        far.entries[0].out -= 5;
        after.entries[0].out -= 5;
        QVERIFY(diff(base, far).native);
    }

    void aSplitClipsPartIsPutInAgainForNewLabels()
    {
        // two entries play one element (a clip split in two): its labels are both parts', so a label change on one
        // part puts that part in again from the AI's track (its own element) instead of setting the shared one
        QString text = project(talk(4));
        text.replace(QStringLiteral("<entry producer=\"chain3\""),
                     QStringLiteral("<entry producer=\"chain0\""));
        Document doc(text);
        const Playlist base = doc.playlist("playlist1", 30);
        QVERIFY2(base.ok(), qPrintable(base.error));
        QVERIFY(base.entries[0].sharedSource && base.entries[3].sharedSource);
        QVERIFY(!base.entries[1].sharedSource);
        Playlist after = base;
        after.entries[3].labels.insert(QStringLiteral("letitedit_ai:id"), QStringLiteral("v1-new"));
        after.entries[3].sharedSource = false;
        const Plan plan = diff(base, after);
        QVERIFY2(plan.native, qPrintable(plan.reason));
        QCOMPARE(plan.labelled, 0);
        QCOMPARE(plan.removed, 1);
        QCOMPARE(plan.inserted, 1);
        QCOMPARE(plan.parse, QList<int>{3});
        QVERIFY(sameEntries(applied(base.entries, plan.ops, after), after.entries));
        // trimmed as well: still put in again, at its new points
        after.entries[3].out -= 4;
        const Plan both = diff(base, after);
        QVERIFY2(both.native, qPrintable(both.reason));
        QCOMPARE(both.trimmed + both.labelled, 0);
        QVERIFY(sameEntries(applied(base.entries, both.ops, after), after.entries));
    }

    void theSubsetHoldsOnlyTheNewClips()
    {
        auto after = talk(20);
        after.insert(5, clip("/broll/sea.mov", 0, 59, "broll-1"));
        after[12].filter = "0.5";
        const QString text = aiTrack(after);
        Document doc(text);
        const Playlist next = doc.playlist(doc.rootId(), 30);
        const Plan plan = diff(baseOf(talk(20)), next);
        QVERIFY(plan.native);
        QCOMPARE(plan.parse, (QList<int>{5, 12}));
        const QString subset = doc.subset(doc.rootId(), plan.parse, "letitedit_native_subset");
        QVERIFY(!subset.isEmpty());
        Document small(subset);
        QVERIFY2(small.isValid(), qPrintable(small.error()));
        const Playlist p = small.playlist("letitedit_native_subset", 30);
        QVERIFY2(p.ok(), qPrintable(p.error));
        QCOMPARE(p.entries.size(), 2);
        QCOMPARE(p.entries[0].signature, next.entries[5].signature);
        QCOMPARE(p.entries[1].signature, next.entries[12].signature);
        QCOMPARE(subset.count(QStringLiteral("<chain ")), 2); // only the two clips' elements
        QVERIFY(subset.contains(QStringLiteral("<profile")));
    }

    void randomEditsAlwaysGiveTheAiPlaylist()
    {
        // many small random edits: every plan's ops give the AI's playlist, and redo/undo/redo hold
        QRandomGenerator rng(78);
        for (int round = 0; round < 150; ++round) {
            QList<Clip> before = talk(4 + int(rng.bounded(30)));
            for (int k = 0; k < before.size(); k += 5)
                before.insert(k, gap(5 + int(rng.bounded(20))));
            QList<Clip> after = before;
            const int edits = 1 + int(rng.bounded(6));
            for (int e = 0; e < edits; ++e) {
                const int at = int(rng.bounded(after.size()));
                switch (rng.bounded(6)) {
                case 0:
                    if (!after[at].file.isEmpty())
                        after[at].out = after[at].in + int(rng.bounded(60));
                    break;
                case 1:
                    after.removeAt(at);
                    break;
                case 2:
                    after.insert(at,
                                 clip("/broll.mov",
                                      int(rng.bounded(100)),
                                      150,
                                      QStringLiteral("b%1").arg(e)));
                    break;
                case 3:
                    after.insert(at, gap(1 + int(rng.bounded(40))));
                    break;
                case 4:
                    if (!after[at].file.isEmpty())
                        after[at].filter = QString::number(rng.bounded(100));
                    break;
                case 5:
                    after.move(at, int(rng.bounded(after.size())));
                    break;
                }
                if (after.isEmpty())
                    after << clip("/a.mov", 0, 9);
            }
            // the AI never writes two gaps side by side, or one at the end
            for (int k = after.size() - 1; k > 0; --k)
                if (after[k].file.isEmpty() && after[k - 1].file.isEmpty())
                    after.removeAt(k);
            const Playlist base = baseOf(before), next = afterOf(after);
            const Plan plan = diff(base, next);
            if (!plan.native)
                continue; // a rewrite: the swap's own tests
            const Plan checked = check(before, after);
            QVERIFY2(checked.reason == QStringLiteral("checked"),
                     qPrintable(QStringLiteral("round %1").arg(round)));
        }
    }

    void captionsChangeByTheSmallestStep()
    {
        QList<Cue> now;
        for (int k = 0; k < 40; ++k)
            now << Cue{k * 1000, k * 1000 + 900, QByteArray("line ") + QByteArray::number(k)};
        QList<Cue> next = now;
        next[7].text = "fixed wording"; // a word fixed
        next.remove(20, 2);             // two cues cut
        next.insert(30, Cue{50000, 50500, "new"});
        next[35].end += 100; // a time moved
        const auto ops = cueOps(now, next);
        QVERIFY(appliedCues(now, ops, next) == next);
        int touched = 0;
        for (const auto &op : ops)
            touched += op.kind == CueOp::Remove ? op.count : op.next.size();
        QCOMPARE(touched, 5);
        QVERIFY(cueOps(now, now).isEmpty());
        QVERIFY(appliedCues(now, cueOps(now, {}), {}).isEmpty());
        QVERIFY(appliedCues({}, cueOps({}, now), now) == now);
        // random lists
        QRandomGenerator rng(9);
        for (int round = 0; round < 200; ++round) {
            QList<Cue> a, b;
            for (int k = 0; k < int(rng.bounded(30)); ++k)
                a << Cue{k * 10, k * 10 + 5, QByteArray::number(int(rng.bounded(5)))};
            for (int k = 0; k < int(rng.bounded(30)); ++k)
                b << Cue{k * 10, k * 10 + 5, QByteArray::number(int(rng.bounded(5)))};
            QVERIFY(appliedCues(a, cueOps(a, b), b) == b);
        }
    }

    void anUndoNeverReplaysOnATrackThatChangedSince()
    {
        // #78 review (B2): Undo and Redo replay the ops by position. When a later step's own Undo didn't put the
        // track back exactly (or a proxy swap changed a cut), they must leave the track alone.
        auto after = talk(6);
        after.remove(2, 1); // the AI cuts line 2
        const Playlist base = baseOf(talk(6)), next = afterOf(after);
        const Plan plan = diff(base, next);
        QVERIFY(plan.native);
        QList<std::shared_ptr<void>> objects;
        ListTarget target = targetOf(base, &objects);
        NativeTrackEdit::Edit edit(plan.ops, preparedFor(plan, next, target));
        QVERIFY(edit.redo(target));
        QCOMPARE(target.items.size(), 5);
        // a hand edit's Undo put the first clip back one frame short
        target.items[0].out -= 1;
        QString why;
        QVERIFY(!edit.undo(target, &why));
        QVERIFY2(why.contains("entry 0"), qPrintable(why));
        // the AI's cut is not put back where another clip may be now
        QCOMPARE(target.items.size(), 5);
        QCOMPARE(target.items[2].clip, objects[3]);
        // once the track is as the step left it, Undo works
        target.items[0].out += 1;
        QVERIFY(edit.undo(target));
        QVERIFY(NativeTrackEdit::matches(target, base));
        QCOMPARE(target.items[2].clip, objects[2]);
        // and Redo checks the track is the one Undo left
        target.items.removeAt(5);
        QVERIFY(!edit.redo(target, &why));
        QVERIFY2(why.contains("entries"), qPrintable(why));
        QCOMPARE(target.items.size(), 5);
        QCOMPARE(target.items[2].clip, objects[2]);
    }

    void liveTrackMustBeTheOneTheDiffRead()
    {
        const Playlist base = baseOf(talk(5));
        ListTarget t = targetOf(base, nullptr);
        QVERIFY(NativeTrackEdit::matches(t, base));
        t.items[2].out += 1; // a hand edit that the revision somehow missed
        QString why;
        QVERIFY(!NativeTrackEdit::matches(t, base, &why));
        QVERIFY(why.contains("entry 2"));
        t.items.removeAt(0);
        QVERIFY(!NativeTrackEdit::matches(t, base));
    }
};

QTEST_GUILESS_MAIN(TestPlaylistDiff)
#include "test_playlist_diff.moc"
