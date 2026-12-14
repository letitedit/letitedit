/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78 timing harness: an AI edit landing on an open track, made in place (the diff, only the new clips parsed, the ops
 * on the live playlist) against today's whole-track rebuild (the AI's whole track parsed, swapped in), on synthetic
 * timelines of 50, 200 and 1000 clips. Prints a table and writes JSON lines.
 *   bench_native_ai_edit <video file> [out.jsonl]
 * And two probes for a real AI edit (the tools' own XML, not this file's):
 *   bench_native_ai_edit --window <project.mlt> <out.mlt>     the project as the window gives it to the AI
 *   bench_native_ai_edit --plan <window project.mlt> <track name> <AI track.xml>   the plan the window makes for it
 * Engine-side work only: what the window does besides (stopping the player on both paths, ~0.6 s on Windows in T226;
 * redrawing rows; starting audio levels again) is counted, not timed: rows the timeline is told about, clips whose
 * audio levels start again.
 */
#include "letitedit/bridge/mlttrackedit.h"
#include "letitedit/bridge/playlistdiff.h"

#include <Mlt.h>
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRandomGenerator>
#include <QTextStream>

using namespace PlaylistDiff;

namespace {

struct Clip
{
    int in = 0, out = 0; // a gap when out < 0 (its length -out)
    QString id;
    QString level;
};

QString clockOf(int frames)
{
    const double s = frames / 30.0;
    const int h = int(s / 3600), m = int((s - h * 3600) / 60);
    return QStringLiteral("%1:%2:%3")
        .arg(h, 2, 10, QLatin1Char('0'))
        .arg(m, 2, 10, QLatin1Char('0'))
        .arg(QString::number(s - h * 3600 - m * 60, 'f', 3).rightJustified(6, QLatin1Char('0')));
}

// Shotcut's own layout: one chain per clip (the same file), times as clocks in the window, frames from the AI
QString xmlOf(const QList<Clip> &clips, bool window, const QString &file)
{
    QString producers, entries;
    for (int k = 0; k < clips.size(); ++k) {
        const Clip &c = clips.at(k);
        const auto t = [&](int f) { return window ? clockOf(f) : QString::number(f); };
        if (c.out < 0) {
            entries += QStringLiteral("<blank length=\"%1\"/>\n").arg(t(-c.out));
            continue;
        }
        const QString id = QStringLiteral("chain%1").arg(window ? k : 100000 - k);
        QString body
            = QStringLiteral(
                  "<property name=\"length\">600</property><property name=\"eof\">pause</property>"
                  "<property name=\"resource\">%1</property>"
                  "<property name=\"mlt_service\">avformat-novalidate</property>"
                  "<property name=\"seekable\">1</property><property "
                  "name=\"audio_index\">1</property>"
                  "<property name=\"video_index\">0</property>"
                  "<property name=\"shotcut:caption\">clip.mp4</property>")
                  .arg(file);
        if (!c.id.isEmpty())
            body += QStringLiteral("<property name=\"letitedit_ai:id\">%1</property>").arg(c.id);
        if (!c.level.isEmpty())
            body += QStringLiteral("<filter><property name=\"mlt_service\">brightness</property>"
                                   "<property name=\"level\">%1</property></filter>")
                        .arg(c.level);
        producers += QStringLiteral("<chain id=\"%1\" out=\"599\">%2</chain>\n").arg(id, body);
        entries += QStringLiteral("<entry producer=\"%1\" in=\"%2\" out=\"%3\"/>\n")
                       .arg(id, t(c.in), t(c.out));
    }
    QString text
        = QStringLiteral(
              "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<mlt LC_NUMERIC=\"C\" producer=\"%1\">\n"
              "<profile width=\"640\" height=\"360\" frame_rate_num=\"30\" frame_rate_den=\"1\" "
              "progressive=\"1\" sample_aspect_num=\"1\" sample_aspect_den=\"1\" "
              "display_aspect_num=\"16\" display_aspect_den=\"9\" colorspace=\"709\"/>\n")
              .arg(window ? QStringLiteral("tractor0") : QStringLiteral("playlist1"))
          + producers
          + QStringLiteral(
              "<playlist id=\"playlist1\"><property name=\"shotcut:name\">V1</property>\n")
          + entries + QStringLiteral("</playlist>\n");
    if (window)
        text += QStringLiteral(
            "<producer id=\"black\" in=\"0\" out=\"99\"><property "
            "name=\"mlt_service\">color</property>"
            "</producer><playlist id=\"background\"><entry producer=\"black\" in=\"0\" out=\"99\"/>"
            "</playlist><tractor id=\"tractor0\"><property name=\"shotcut\">1</property>"
            "<track producer=\"background\"/><track producer=\"playlist1\"/></tractor>\n");
    return text + QStringLiteral("</mlt>\n");
}

QList<Clip> timeline(int n)
{
    QList<Clip> clips;
    for (int k = 0; k < n; ++k) {
        clips << Clip{(k * 13) % 400,
                      (k * 13) % 400 + 40 + k % 50,
                      QStringLiteral("v1-%1").arg(k),
                      QString()};
        if (k % 10 == 9)
            clips << Clip{0, -(5 + k % 20), QString(), QString()};
    }
    return clips;
}

struct Scenario
{
    QString name;
    std::function<QList<Clip>(QList<Clip>)> edit;
};

int clipsIn(const QList<Clip> &clips)
{
    int n = 0;
    for (const auto &c : clips)
        n += c.out >= 0;
    return n;
}

// --window: a project as the window gives it to the AI (ClaudeBridge::projectXml: Controller::XML's consumer settings)
int windowText(const QString &in, const QString &outPath)
{
    Mlt::Profile profile;
    Mlt::Producer producer(profile, "xml", in.toUtf8().constData());
    if (!producer.is_valid())
        return 1;
    // as the timeline takes a loaded project (MultitrackModel::load)
    producer.set("mlt_type", "mlt_producer");
    producer.set("resource", "<tractor>");
    Mlt::Tractor tractor(producer);
    if (!tractor.is_valid())
        return 1;
    Mlt::Consumer c(profile, "xml", "string");
    c.set("time_format", "clock");
    // originalXML calls XML with metadata enabled, including meta.fx_cut.
    c.set("no_profile", 0);
    c.set("store", "shotcut");
    c.set("root", "");
    c.connect(tractor);
    c.start();
    QFile out(outPath);
    if (!out.open(QIODevice::WriteOnly | QIODevice::Truncate))
        return 1;
    out.write(c.get("string"));
    return 0;
}

// --plan: the plan the window makes for one track of a real AI edit (the tools' XML against the window's text)
int planOf(const QString &projectPath, const QString &name, const QString &trackPath)
{
    QFile project(projectPath), track(trackPath);
    if (!project.open(QIODevice::ReadOnly) || !track.open(QIODevice::ReadOnly))
        return 1;
    Mlt::Profile profile;
    Mlt::Producer loaded(profile, "xml", projectPath.toUtf8().constData());
    const double fps = profile.fps();
    const Document window(QString::fromUtf8(project.readAll()));
    const Document ai(QString::fromUtf8(track.readAll()));
    QString id;
    for (int index = 0; index < 64 && id.isEmpty(); ++index) {
        const QString candidate = window.trackPlaylist(index);
        if (!candidate.isEmpty() && window.playlistName(candidate) == name)
            id = candidate;
    }
    QJsonObject result{{"track", name}, {"fps", fps}};
    if (id.isEmpty()) {
        result.insert("error", "no such track in the window's text");
    } else {
        const Playlist base = window.playlist(id, fps), after = ai.playlist(ai.rootId(), fps);
        const Plan plan = diff(base, after);
        QJsonArray kinds;
        static const char *names[] = {"remove", "insert", "trim", "gap", "labels"};
        for (const auto &op : plan.ops)
            kinds.append(QStringLiteral("%1@%2").arg(QLatin1String(names[op.kind])).arg(op.index));
        result = QJsonObject{{"track", name},
                             {"fps", fps},
                             {"entries", QJsonArray{base.entries.size(), after.entries.size()}},
                             {"native", plan.native},
                             {"reason", plan.reason},
                             {"ops", kinds},
                             {"changed", plan.changed},
                             {"removed", plan.removed},
                             {"inserted", plan.inserted},
                             {"trimmed", plan.trimmed},
                             {"gaps", plan.resized},
                             {"labels", plan.labelled},
                             {"ops_give_the_ai_track",
                              plan.native
                                  && sameEntries(applied(base.entries, plan.ops, after),
                                                 after.entries)}};
        if (plan.native && !plan.parse.isEmpty()) {
            const QString subset = ai.subset(ai.rootId(),
                                             plan.parse,
                                             QStringLiteral("probe_subset"));
            Mlt::Producer parsed(profile, "xml-string", subset.toUtf8().constData());
            result.insert("new_clips_read", parsed.is_valid() ? Mlt::Playlist(parsed).count() : -1);
        }
    }
    QTextStream(stdout) << QJsonDocument(result).toJson(QJsonDocument::Indented);
    return 0;
}

} // namespace

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const QByteArray mode = argc > 1 ? QByteArray(argv[1]) : QByteArray();
    if (mode == "--window" || mode == "--plan") {
        const QByteArray repository = qgetenv("MLT_REPOSITORY");
        Mlt::Factory::init(repository.isEmpty() ? nullptr : repository.constData());
        if (mode == "--window" && argc == 4)
            return windowText(QString::fromLocal8Bit(argv[2]), QString::fromLocal8Bit(argv[3]));
        if (mode == "--plan" && argc == 5)
            return planOf(QString::fromLocal8Bit(argv[2]),
                          QString::fromLocal8Bit(argv[3]),
                          QString::fromLocal8Bit(argv[4]));
    }
    if (argc < 2 || mode.startsWith("--")) {
        QTextStream(stderr) << "usage: bench_native_ai_edit <video file> [out.jsonl]\n"
                               "       bench_native_ai_edit --window <project.mlt> <out.mlt>\n"
                               "       bench_native_ai_edit --plan <window project.mlt> <track "
                               "name> <AI track.xml>\n";
        return 2;
    }
    const QString file = QString::fromLocal8Bit(argv[1]);
    QFile out(argc > 2 ? QString::fromLocal8Bit(argv[2]) : QStringLiteral("bench.jsonl"));
    if (!out.open(QIODevice::WriteOnly | QIODevice::Truncate))
        return 2;
    const QByteArray repository = qgetenv("MLT_REPOSITORY");
    Mlt::Factory::init(repository.isEmpty() ? nullptr : repository.constData());
    Mlt::Profile profile;
    profile.set_frame_rate(30, 1);
    profile.set_width(640);
    profile.set_height(360);
    profile.set_explicit(1);

    const QList<Scenario> scenarios{
        {"one trim",
         [](QList<Clip> c) {
             c[c.size() / 2].out -= 9;
             return c;
         }},
        {"one clip deleted",
         [](QList<Clip> c) {
             c.removeAt(c.size() / 3);
             return c;
         }},
        {"one b-roll inserted",
         [](QList<Clip> c) {
             c.insert(c.size() / 2, Clip{100, 189, "broll-1", QString()});
             return c;
         }},
        {"five scattered changes",
         [](QList<Clip> c) {
             c[2].out -= 5;
             c.removeAt(c.size() / 4);
             c.insert(c.size() / 2, Clip{50, 99, "broll-2", QString()});
             c[(3 * c.size()) / 4].level = "0.7";
             c[c.size() - 2].in += 4;
             return c;
         }},
        {"labels only (every clip's id)",
         [](QList<Clip> c) {
             for (auto &x : c)
                 if (x.out >= 0)
                     x.id += "-x";
             return c;
         }},
        {"rewrite (every clip new)",
         [](QList<Clip> c) {
             for (auto &x : c)
                 if (x.out >= 0)
                     x.in += 1;
             for (auto &x : c)
                 if (x.out >= 0)
                     x.level = "0.9";
             return c;
         }},
    };

    QTextStream table(stdout);
    table << "| clips | edit | path | ops | rows told | levels restarted | diff ms | parse ms | "
             "ready + apply ms | undo ms | "
             "engine ms |\n|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|\n";
    for (int n : {50, 200, 1000}) {
        const QList<Clip> before = timeline(n);
        const QString window = xmlOf(before, true, file);
        for (const auto &scenario : scenarios) {
            const QList<Clip> after = scenario.edit(before);
            const QString ai = xmlOf(after, false, file);

            // --- in place
            std::unique_ptr<Mlt::Producer> project(
                new Mlt::Producer(profile, "xml-string", window.toUtf8().constData()));
            Mlt::Tractor tractor(*project);
            std::unique_ptr<Mlt::Producer> track(tractor.track(1));
            Mlt::Playlist live(*track);
            QElapsedTimer timer;
            timer.start();
            Document projectDoc(window), aiDoc(ai);
            const Playlist base = projectDoc.playlist(projectDoc.trackPlaylist(1), 30);
            const Plan plan = diff(base, aiDoc.playlist(aiDoc.rootId(), 30));
            const double diffMs = timer.nsecsElapsed() / 1e6;
            QJsonObject row{{"clips", n}, {"edit", scenario.name}};
            if (plan.native) {
                timer.restart();
                std::unique_ptr<Mlt::Producer> subset;
                QMap<int, NativeTrackEdit::Held> prepared;
                if (!plan.parse.isEmpty()) {
                    const QString text = aiDoc.subset(aiDoc.rootId(),
                                                      plan.parse,
                                                      "letitedit_native_subset");
                    subset = std::make_unique<Mlt::Producer>(profile,
                                                             "xml-string",
                                                             text.toUtf8().constData());
                    Mlt::Playlist sub(*subset);
                    prepared = NativeTrackEdit::preparedClips(sub, plan.parse);
                }
                const double parseMs = timer.nsecsElapsed() / 1e6;
                int rows = 0, levels = 0;
                NativeTrackEdit::MltPlaylistTarget::Hooks hooks;
                hooks.beginInsert = [&rows](int a, int b) { rows += b - a + 1; };
                hooks.beginRemove = [&rows](int a, int b) { rows += b - a + 1; };
                hooks.changed = [&rows](int) { ++rows; };
                hooks.inserted = [&levels](int, Mlt::Producer &) { ++levels; };
                NativeTrackEdit::MltPlaylistTarget target(live, hooks);
                timer.restart();
                NativeTrackEdit::Edit edit(plan.ops, prepared);
                QString why;
                if (!edit.isValid(&why) || !NativeTrackEdit::matches(target, base, &why)) {
                    qWarning() << "Readiness failed:" << why;
                    return 1;
                }
                const double readyMs = timer.nsecsElapsed() / 1e6;
                timer.restart();
                edit.redo(target);
                const double applyMs = timer.nsecsElapsed() / 1e6;
                const int rowsRedo = rows, levelsRedo = levels;
                timer.restart();
                edit.undo(target);
                const double undoMs = timer.nsecsElapsed() / 1e6;
                table << QStringLiteral(
                             "| %1 | %2 | in place | %3 | %4 | %5 | %6 | %7 | %8 | %9 | %10 |\n")
                             .arg(n)
                             .arg(scenario.name)
                             .arg(plan.ops.size())
                             .arg(rowsRedo)
                             .arg(levelsRedo)
                             .arg(diffMs, 0, 'f', 1)
                             .arg(parseMs, 0, 'f', 1)
                             .arg(readyMs + applyMs, 0, 'f', 2)
                             .arg(undoMs, 0, 'f', 2)
                             .arg(diffMs + parseMs + readyMs + applyMs, 0, 'f', 1);
                row.insert("in_place",
                           QJsonObject{{"ops", plan.ops.size()},
                                       {"changed", plan.changed},
                                       {"rows", rowsRedo},
                                       {"levels", levelsRedo},
                                       {"diff_ms", diffMs},
                                       {"parse_ms", parseMs},
                                       {"ready_ms", readyMs},
                                       {"apply_ms", applyMs},
                                       {"undo_ms", undoMs}});
            } else {
                table
                    << QStringLiteral(
                           "| %1 | %2 | in place | - | - | - | %3 | - | - | - | (rebuilt: %4) |\n")
                           .arg(n)
                           .arg(scenario.name)
                           .arg(diffMs, 0, 'f', 1)
                           .arg(plan.reason);
                row.insert("in_place", QJsonObject{{"rebuilt", plan.reason}, {"diff_ms", diffMs}});
            }

            // --- today: the AI's whole track parsed, the track root swapped (swapPreparedTracks)
            timer.restart();
            auto whole = std::make_shared<Mlt::Producer>(profile,
                                                         "xml-string",
                                                         ai.toUtf8().constData());
            const double parseMs = timer.nsecsElapsed() / 1e6;
            Mlt::Playlist incoming(*whole);
            timer.restart();
            std::unique_ptr<Mlt::Producer> old(tractor.track(1));
            tractor.set_track(incoming, 1);
            const double swapMs = timer.nsecsElapsed() / 1e6;
            timer.restart();
            tractor.set_track(*old, 1);
            const double unswapMs = timer.nsecsElapsed() / 1e6;
            const int rows = live.count() == incoming.count() ? incoming.count()
                                                              : live.count() + incoming.count();
            table << QStringLiteral("| %1 | %2 | whole track | %3 | %4 | %5 | - | %6 | %7 | %8 | "
                                    "%9 |\n")
                         .arg(n)
                         .arg(scenario.name)
                         .arg(1)
                         .arg(rows)
                         .arg(clipsIn(after))
                         .arg(parseMs, 0, 'f', 1)
                         .arg(swapMs, 0, 'f', 2)
                         .arg(unswapMs, 0, 'f', 2)
                         .arg(parseMs + swapMs, 0, 'f', 1);
            row.insert("whole_track",
                       QJsonObject{{"rows", rows},
                                   {"levels", clipsIn(after)},
                                   {"parse_ms", parseMs},
                                   {"swap_ms", swapMs},
                                   {"undo_ms", unswapMs}});
            out.write(QJsonDocument(row).toJson(QJsonDocument::Compact) + '\n');
            out.flush();
        }
    }
    Mlt::Factory::close();
    return 0;
}
