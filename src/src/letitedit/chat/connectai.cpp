/*
 * Copyright (c) 2026 Meltytech, LLC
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

#include "letitedit/chat/connectai.h"

#include "letitedit/airoot.h"
#include "letitedit/chat/aichatpanel.h"
#include "letitedit/chat/aichatsettings.h"
#include "letitedit/chat/connecttest.h"
#include "letitedit/letitedit.h"
#include "mainwindow.h"
#include "util.h"

#include <QAction>
#include <QCheckBox>
#include <QDialog>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QFrame>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLocale>
#include <QMap>
#include <QMenu>
#include <QMenuBar>
#include <QProcess>
#include <QProcessEnvironment>
#include <QProgressDialog>
#include <QPushButton>
#include <QRegularExpression>
#include <QSaveFile>
#include <QSet>
#include <QSettings>
#include <QStandardPaths>
#include <QStyle>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>

namespace ConnectAi {

namespace {

const QString kAsk = QStringLiteral("Call the letitedit_guide tool once, then reply with only the word READY.");

QString claudeHome()
{
    const QString dir = qEnvironmentVariable("CLAUDE_CONFIG_DIR");
    return dir.isEmpty() ? QDir::homePath() + QStringLiteral("/.claude") : QDir::fromNativeSeparators(dir);
}

QString claudeConfigFile()
{
    const QString dir = qEnvironmentVariable("CLAUDE_CONFIG_DIR");
    return dir.isEmpty() ? QDir::homePath() + QStringLiteral("/.claude.json")
                         : QDir::fromNativeSeparators(dir) + QStringLiteral("/.claude.json");
}

QString codexHome()
{
    return aiCodexHome();
}

QString python()
{
    return QDir::fromNativeSeparators(aiChatSettings().value("python").toString());
}

QString server()
{
    return QDir::fromNativeSeparators(aiChatSettings().value("mcp_server").toString());
}

bool pythonReady()
{
    // What the tool server needs to start.
    return QFileInfo::exists(python())
           && leRun(python(), {"-c", "import mcp, numpy, yaml"}, nullptr, nullptr, 30000);
}

bool skillsIn(const QString &home)
{
    return QFileInfo::exists(home + QStringLiteral("/skills/letitedit/SKILL.md"));
}

QString workDir()
{
    const QString work = aiChatSettings().value("work_dir").toString();
    QDir().mkpath(work);
    return work;
}

} // namespace

QString privacyLine()
{
    return QObject::tr("Editing happens on this PC. Requests, transcript text and preview pictures "
                       "your AI uses go to the "
                       "service you choose.");
}

bool anyAi()
{
    if (qEnvironmentVariableIsSet("LETITEDIT_QA")
        && QFileInfo::exists(qEnvironmentVariable("LETITEDIT_QA_NO_AI_FILE")))
        return false;
    if (!qEnvironmentVariable("LETITEDIT_QA_MOCK_AI").isEmpty())
        return true;
    // An AI the person chose "Stop using in letitedit" for doesn't count, even when it is the only one on this PC:
    // nothing is sent to it, and New video and the chat send the person here instead (#237).
    const QJsonObject settings = aiChatSettings();
    for (const QString &id : aiEngineIds()) {
        if (aiEngineHere(settings, id))
            return true;
    }
    return false;
}

QString programName(const QString &engine)
{
    return aiEntry(engine).value("name").toString(engine);
}

QString firstUseNotice()
{
    return QObject::tr("letitedit runs your own AI subscription on this PC, sometimes in the background to review your video. "
                       "It runs on your own plan, and letitedit never sees your login. You can turn background runs off in "
                       "Connect Your AI.");
}

QString connectorNotice(const QString &engine)
{
    return aiEntry(engine).value("first_use_notice").toString();
}

// The program for an AI, or "" when it isn't on this PC.
static QString programOf(const QString &engine)
{
    if (engine == QLatin1String("claude"))
        return claudeExe();
    if (engine == QLatin1String("codex"))
        return codexExe();
    const QString found = aiChatSettings().value(engine).toString();
    return QFileInfo(found).isFile() ? QDir::fromNativeSeparators(found) : QString();
}

QString missingWords(const QString &engine)
{
    if (aiEngineIsConnector(engine))
        return QString(); // Connect Your AI offers its download again
    if (!aiChatSettings().contains(engine) || QFileInfo(engine == QLatin1String("codex") ? codexExe() : claudeExe()).isFile())
        return QString();
    const bool savedPathGone = !aiChatRawSettings().value(engine).toString().isEmpty();
    const bool shimLeft = !QStandardPaths::findExecutable(engine).isEmpty();
    if (!savedPathGone && !shimLeft)
        return QString();
    if (engine == QLatin1String("codex"))
        return QObject::tr("Codex's program is missing from this PC. An update may have stopped partway. To reinstall it, follow "
                           "https://developers.openai.com/codex/cli and then try again.");
    return QObject::tr("Claude Code's program is missing from this PC. An update may have stopped partway. To reinstall it, open "
                       "a terminal and run: npm install -g @anthropic-ai/claude-code (or follow "
                       "https://docs.claude.com/en/docs/claude-code/setup) and then try again.");
}

QString anyMissingWords()
{
    for (const QString &engine : aiEngineIds()) {
        const QString words = missingWords(engine);
        if (!words.isEmpty())
            return words;
    }
    return QString();
}

QString newVideoTooOldWords(const QString &engine)
{
    // One entry per AI that needs a flag for New video.
    static const QMap<QString, QString> needs{{QStringLiteral("codex"), QStringLiteral("--approve-for-me")}};
    const QString exe = aiChatSettings().value(engine).toString();
    const QFileInfo program(exe);
    if (!needs.contains(engine) || !program.isFile())
        return QString();
    static QMap<QString, bool> known;
    const QString key = exe + program.lastModified().toString(Qt::ISODate);
    if (!known.contains(key)) {
        QProcess help;
        help.setProcessChannelMode(QProcess::MergedChannels);
        help.start(exe, {QStringLiteral("--help")});
        help.closeWriteChannel();
        const bool done = help.waitForFinished(8000);
        const QByteArray printed = help.readAll();
        if (!done)
            help.kill();
        if (!done || help.exitStatus() != QProcess::NormalExit || help.exitCode() != 0 || printed.isEmpty())
            return QString(); // it can't say: nothing here stops New video
        known.insert(key, printed.contains(needs.value(engine).toUtf8()));
    }
    if (known.value(key))
        return QString();
    return QObject::tr("Your copy of %1 is too old to make a video on its own. Please update it "
                       "(https://developers.openai.com/codex/cli), then press Make my video again. Everything here stays filled in.")
        .arg(programName(engine));
}

bool firstUseNoticeSeen(const QString &engine)
{
    return leSettings().value(engine.isEmpty() ? QStringLiteral("connect/notice_seen") : QStringLiteral("connect/%1/notice_seen").arg(engine)).toBool();
}

void setFirstUseNoticeSeen(const QString &engine)
{
    leSettings().setValue(engine.isEmpty() ? QStringLiteral("connect/notice_seen") : QStringLiteral("connect/%1/notice_seen").arg(engine), true);
    leSettings().sync();
}

void checkSignedIn(const QString &engine, QObject *context, const std::function<void(int)> &done)
{
    // From the list: its status command, and the key that it runs on instead of a sign-in.
    const QJsonObject entry = aiEntry(engine);
    QStringList statusArgs;
    for (const QJsonValue &arg : entry.value("status_args").toArray())
        statusArgs << arg.toString();
    const QString keyVar = entry.value("api_key_var").toString();
    const QString exe = aiChatSettings().value(engine).toString();
    if (aiEngineIsConnector(engine) && qEnvironmentVariable("LETITEDIT_QA_MOCK_AI").isEmpty()) {
        // No status command, and starting one takes 15 s: its sign-in file, by name only.
        const int answer = !QFileInfo(exe).isFile() ? -1 : aiConnectorSignedIn(aiChatSettings(), engine) ? 1 : 0;
        QTimer::singleShot(0, context, [done, answer]() { done(answer); });
        return;
    }
    if (!qEnvironmentVariable("LETITEDIT_QA_MOCK_AI").isEmpty() || statusArgs.isEmpty() || !QFileInfo(exe).isFile()
        || (!keyVar.isEmpty() && !qEnvironmentVariable(keyVar.toUtf8().constData()).isEmpty())) {
        QTimer::singleShot(0, context, [done]() { done(-1); });
        return;
    }
    auto *process = new QProcess(context);
    process->setProcessChannelMode(QProcess::MergedChannels);
    auto answered = std::make_shared<bool>(false);
    const auto answer = [process, done, answered](int value) {
        if (*answered)
            return;
        *answered = true;
        process->deleteLater();
        done(value);
    };
    QObject::connect(process, &QProcess::finished, context, [process, answer](int code, QProcess::ExitStatus status) {
        const QByteArray printed = process->readAll().toLower();
        if (status == QProcess::NormalExit && code == 0)
            answer(1);
        else if (status == QProcess::NormalExit && (printed.contains("loggedin") || printed.contains("not logged in")))
            answer(0);
        else
            answer(-1); // an older program with no such command, say
    });
    QObject::connect(process, &QProcess::errorOccurred, context, [answer](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart)
            answer(-1);
    });
    QTimer::singleShot(20000, process, [process]() { process->kill(); });
    process->start(exe, statusArgs);
    process->closeWriteChannel();
}

Status status(const QString &engine)
{
    Status st;
    st.exe = programOf(engine);
    if (st.exe.isEmpty()) {
        st.state = QStringLiteral("missing");
        return st;
    }
    QSettings &s = leSettings();
    const QString key = QStringLiteral("connect/%1/").arg(engine);
    // a result counts for the program it was made with (a new install is tested again)
    if (s.value(key + QStringLiteral("exe")).toString() != st.exe || !s.contains(key + QStringLiteral("ok"))) {
        st.state = QStringLiteral("untested");
        return st;
    }
    const bool ok = s.value(key + QStringLiteral("ok")).toBool();
    st.state = ok ? QStringLiteral("ready") : QStringLiteral("attention");
    st.when = QDateTime::fromString(s.value(key + (ok ? QStringLiteral("last_ok") : QStringLiteral("when"))).toString(),
                                    Qt::ISODate);
    st.text = s.value(key + QStringLiteral("text")).toString();
    return st;
}

void record(const QString &engine, bool ok, const QString &text)
{
    const QString exe = programOf(engine);
    if (exe.isEmpty())
        return;
    QSettings &s = leSettings();
    const QString key = QStringLiteral("connect/%1/").arg(engine);
    const QString now = QDateTime::currentDateTime().toString(Qt::ISODate);
    s.setValue(key + QStringLiteral("exe"), exe);
    s.setValue(key + QStringLiteral("ok"), ok);
    s.setValue(key + QStringLiteral("when"), now);
    s.setValue(key + QStringLiteral("text"), text.left(300));
    if (ok)
        s.setValue(key + QStringLiteral("last_ok"), now);
    s.sync();
}

QString statusWords(const Status &st)
{
    const auto when = [](const QDateTime &t) {
        if (!t.isValid())
            return QString();
        const QDate day = t.date();
        const QString time = QLocale().toString(t.time(), QLocale::ShortFormat);
        if (day == QDate::currentDate())
            return QObject::tr("today at %1").arg(time);
        if (day == QDate::currentDate().addDays(-1))
            return QObject::tr("yesterday at %1").arg(time);
        return QObject::tr("on %1").arg(QLocale().toString(day, QLocale::ShortFormat));
    };
    if (st.state == QLatin1String("missing"))
        return QObject::tr("not set up - get this AI to start");
    if (st.state == QLatin1String("untested"))
        return QObject::tr("installed - test the connection to check it");
    if (st.state == QLatin1String("ready"))
        return st.when.isValid() ? QObject::tr("ready (worked %1)").arg(when(st.when)) : QObject::tr("ready");
    QString why = st.text.trimmed();
    if (why.size() > 90)
        why = why.left(87) + QStringLiteral("...");
    return why.isEmpty() ? QObject::tr("needs attention") : QObject::tr("needs attention: %1").arg(why);
}

QString claudeExe()
{
    QStringList candidates;
    const QString chosen = aiChatRawSettings().value("claude").toString();
    if (!chosen.isEmpty())
        candidates << chosen;
    candidates << qEnvironmentVariable("USERPROFILE", QDir::homePath()) + QStringLiteral("/.local/bin/claude.exe") // the native installer
               << qEnvironmentVariable("APPDATA")
                      + QStringLiteral("/npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe"); // npm
#ifndef Q_OS_WIN
    candidates << QDir::homePath() + QStringLiteral("/.local/bin/claude")         // the native installer
               << QDir::homePath() + QStringLiteral("/.claude/local/claude");      // a local npm install
#endif
    const QString onPath = QStandardPaths::findExecutable(QStringLiteral("claude"));
    if (onPath.endsWith(QLatin1String(".cmd"), Qt::CaseInsensitive)) // an npm shim: the program it starts
        candidates << QFileInfo(onPath).dir().filePath(
            QStringLiteral("node_modules/@anthropic-ai/claude-code/bin/claude.exe"));
    else if (!onPath.isEmpty())
        candidates << onPath;
#ifdef Q_OS_MAC
    candidates << QStringLiteral("/opt/homebrew/bin/claude")
               << QStringLiteral("/usr/local/bin/claude");
#endif
    for (const auto &candidate : candidates) {
        if (QFileInfo(candidate).isFile())
            return QDir::fromNativeSeparators(candidate);
    }
    return QString();
}

QString codexExe()
{
    const QString found = aiChatSettings().value("codex").toString();
    return QFileInfo(found).isFile() ? QDir::fromNativeSeparators(found) : QString();
}

bool claudeHasTools()
{
    QFile file(claudeConfigFile());
    if (!file.open(QIODevice::ReadOnly))
        return false;
    return QJsonDocument::fromJson(file.readAll()).object().value("mcpServers").toObject().contains("letitedit");
}

bool chatUsesCodex()
{
    return aiChatIsCodex(aiChatSettings());
}

bool codexHasTools()
{
    // The tools as an MCP server ([mcp_servers.letitedit], or [mcp_servers.shotcut] from before the rename), or the
    // letitedit plugin when it isn't switched off ([plugins."letitedit@<marketplace>"] enabled = true).
    QFile file(codexHome() + QStringLiteral("/config.toml"));
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return false;
    const QString toml = QString::fromUtf8(file.readAll());
    if (toml.contains(QLatin1String("[mcp_servers.letitedit]")) || toml.contains(QLatin1String("[mcp_servers.shotcut]")))
        return true;
    static const QRegularExpression plugin(QStringLiteral("^\\s*\\[plugins\\.\"letitedit@[^\"]*\"\\]\\s*$((?:\\n(?!\\s*\\[).*)*)"),
                                           QRegularExpression::MultilineOption);
    static const QRegularExpression off(QStringLiteral("^\\s*enabled\\s*=\\s*false\\b"), QRegularExpression::MultilineOption);
    for (auto it = plugin.globalMatch(toml); it.hasNext();) {
        if (!off.match(it.next().captured(1)).hasMatch())
            return true;
    }
    return false;
}

QString addToolsToClaude()
{
    const QString claude = claudeExe();
    if (claude.isEmpty())
        return QObject::tr("Claude Code was not found.");
    QByteArray printed;
    if (!leRun(claude,
               // the name before -e: -e takes every value up to the next option
               {"mcp", "add", "--scope", "user", "letitedit", "-e", "PYTHONUTF8=1", "--", python(), server()},
               nullptr,
               &printed,
               60000)
        && !claudeHasTools())
        return QString::fromUtf8(printed).trimmed().right(300);
    return QString();
}

QString addToolsToCodex()
{
    if (codexHasTools())
        return QString();
    QDir().mkpath(codexHome());
    QFile file(codexHome() + QStringLiteral("/config.toml"));
    if (!file.open(QIODevice::Append | QIODevice::Text))
        return QObject::tr("Could not change %1.").arg(QDir::toNativeSeparators(file.fileName()));
    const QString block = QStringLiteral("\n# letitedit's video editing tools (added by letitedit > Connect Your AI)\n"
                                         "[mcp_servers.letitedit]\n"
                                         "command = %1\n"
                                         "args = [%2]\n"
                                         "startup_timeout_sec = 120\n"
                                         "tool_timeout_sec = 3600\n"
                                         "\n[mcp_servers.letitedit.env]\n"
                                         "PYTHONUTF8 = \"1\"\n")
                              .arg(aiTomlString(python()), aiTomlString(server()));
    file.write(block.toUtf8());
    return QString();
}

QString installSkills()
{
    QByteArray printed;
    if (!leRun(python(), {aiRootPath(QStringLiteral("skills/install.py"))}, nullptr, &printed, 60000))
        return QString::fromUtf8(printed).trimmed().right(300);
    return QString();
}

static Result runTest(const QString &engine, QProgressDialog *progress);

Result test(const QString &engine, QProgressDialog *progress)
{
    // QA hook: LETITEDIT_QA_CONNECT_RESULT=ok | fail:<why> answers for the AI (a check never spends a subscription)
    const QString qa = qEnvironmentVariable("LETITEDIT_QA_CONNECT_RESULT");
    Result result;
    if (!qa.isEmpty()) {
        result.ok = qa == QLatin1String("ok");
        result.text = result.ok ? QObject::tr("It works: the AI used the editor's tools and answered in 1 s.")
                                : qa.section(QLatin1Char(':'), 1).trimmed();
    } else {
        result = runTest(engine, progress);
    }
    if (!result.text.isEmpty() && !programOf(engine).isEmpty()
        && !result.text.contains(QLatin1String("stopped")))
        record(engine, result.ok, result.text);
    return result;
}

namespace {

// What one test heard: everything the AI printed, and whether it used an editor tool and answered READY. stopped: the
// test ended early, in words for the person.
struct Heard
{
    QByteArray printed;
    bool usedTool = false;
    bool answered = false;
    QString stopped;
};

// The chat's own way for a connector AI: the connector host, one small request, nothing left running.
Heard testConnector(const QString &engine, QProgressDialog *progress, const QElapsedTimer &clock)
{
    Heard heard;
    QProcess process;
    process.setProcessChannelMode(QProcess::SeparateChannels);
    process.start(python(), QStringList{aiRootPath(QStringLiteral("bridge/acp_host.py")), QStringLiteral("chat"), QStringLiteral("--ai"), engine,
                                        QStringLiteral("--work"), workDir(), QStringLiteral("--effort"), QStringLiteral("low")});
    const QJsonObject envelope{{"type", "user"}, {"message", QJsonObject{{"role", "user"},
                               {"content", QJsonArray{QJsonObject{{"type", "text"}, {"text", kAsk}}}}}}};
    process.write(QJsonDocument(envelope).toJson(QJsonDocument::Compact) + '\n');
    QByteArray pending;
    bool finished = false;
    while (!finished && process.state() != QProcess::NotRunning) {
        process.waitForReadyRead(100);
        pending += process.readAllStandardOutput();
        QCoreApplication::processEvents();
        int nl;
        while ((nl = pending.indexOf('\n')) >= 0) {
            const QByteArray line = pending.left(nl);
            heard.printed += line + '\n';
            pending.remove(0, nl + 1);
            const QJsonObject event = QJsonDocument::fromJson(line).object();
            if (line.contains("\"name\":\"mcp__letitedit__") || line.contains("\"name\": \"mcp__letitedit__"))
                heard.usedTool = true;
            if (event.value("type").toString() == QLatin1String("result")) {
                heard.answered = !event.value("is_error").toBool()
                                 && saidReady(event.value("result").toString());
                if (!heard.answered)
                    heard.printed = event.value("result").toString().toUtf8();
                finished = true;
            }
        }
        if ((progress && progress->wasCanceled()) || clock.elapsed() > 240000) {
            process.kill();
            process.waitForFinished(2000);
            heard.stopped = QObject::tr("The test was stopped.");
            return heard;
        }
    }
    process.closeWriteChannel();
    if (!process.waitForFinished(10000))
        process.kill();
    if (!finished)
        heard.printed = process.readAllStandardError();
    return heard;
}

// The chat panel's way for Codex: only the letitedit tools, no shell, its model and effort, answer on stdout as JSON
// lines.
Heard testCodex(QProgressDialog *progress, const QElapsedTimer &clock)
{
    Heard heard;
    const QString codex = codexExe();
    if (codex.isEmpty()) {
        heard.stopped = QObject::tr("Codex was not found.");
        return heard;
    }
    QByteArray status;
    // Its exit code says (its words for signed out, "Not logged in", contain "logged in"). The person's own API key
    // is a way of running with no sign-in.
    if (!leRun(codex, {"login", "status"}, progress, &status, 30000)
        && qEnvironmentVariable("CODEX_API_KEY").isEmpty()) {
        heard.stopped = QObject::tr("Codex is not signed in yet. Open a terminal, type codex login and finish in the browser, then test again.");
        return heard;
    }
    QProcess process;
    process.setProcessChannelMode(QProcess::MergedChannels);
    process.start(codex,
                  QStringList{"exec", "--json", "--skip-git-repo-check", "--ignore-user-config", "-s", "read-only",
                              "--disable", "shell_tool", "--disable", "unified_exec",
                              "-c", "approval_policy='never'", "-c",
                              "mcp_servers.letitedit.command=" + aiTomlString(python()), "-c",
                              QStringLiteral("mcp_servers.letitedit.args=[%1]").arg(aiTomlString(server())), "-c",
                              "mcp_servers.letitedit.default_tools_approval_mode='approve'", "-c",
                              "mcp_servers.letitedit.startup_timeout_sec=120"}
                      + aiCodexWindowArgs() + aiCodexChoiceArgs(aiChatSettings())
                      + QStringList{"-C", workDir(), "-"});
    process.write(kAsk.toUtf8());
    process.closeWriteChannel();
    while (process.state() != QProcess::NotRunning && !process.waitForFinished(100)) {
        QCoreApplication::processEvents();
        if ((progress && progress->wasCanceled()) || clock.elapsed() > 240000) {
            process.kill();
            process.waitForFinished(2000);
            heard.stopped = QObject::tr("The test was stopped.");
            return heard;
        }
    }
    heard.printed = process.readAll();
    readCodexTest(heard.printed, &heard.usedTool, &heard.answered);
    heard.answered = heard.answered && process.exitStatus() == QProcess::NormalExit
                     && process.exitCode() == 0;
    return heard;
}

// Claude Code, headless, with the same letitedit permission grant as the real chat.
Heard testClaude(QProgressDialog *progress)
{
    Heard heard;
    const QString claude = claudeExe();
    if (claude.isEmpty()) {
        heard.stopped = QObject::tr("Claude Code was not found.");
        return heard;
    }
    const QString config = workDir() + QStringLiteral("/mcp-test.json");
    QFile file(config);
    if (file.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        const QJsonObject tools{{"command", python()},
                                {"args", QJsonArray{server()}},
                                {"env", QJsonObject{{"PYTHONUTF8", "1"}}}};
        file.write(QJsonDocument(QJsonObject{{"mcpServers", QJsonObject{{"letitedit", tools}}}}).toJson());
        file.close();
    }
    // The same letitedit permission grant as the real chat. Without it, a
    // headless Claude test can report a healthy connection while every tool is denied.
    const bool ran = leRun(claude,
                           QStringList{"-p",
                                       kAsk,
                                       "--mcp-config",
                                       config,
                                       "--strict-mcp-config",
                                       "--output-format",
                                       "stream-json",
                                       "--verbose",
                                       "--max-turns",
                                       "4",
                                       "--allowedTools",
                                       "mcp__letitedit__*"}
                               + aiClaudeLockdownArgs() + aiClaudeInstructionArgs()
                               + aiClaudeChoiceArgs(aiChatSettings()),
                           progress,
                           &heard.printed,
                           240000);
    readClaudeTest(heard.printed, &heard.usedTool, &heard.answered);
    heard.answered = heard.answered && ran;
    if (!heard.answered && (heard.printed.contains("login") || heard.printed.contains("Invalid API key")))
        heard.stopped = QObject::tr("Claude Code is not signed in yet. Open a terminal, type claude, then type /login and finish in the browser; then test again.");
    return heard;
}

} // namespace

static Result runTest(const QString &engine, QProgressDialog *progress)
{
    Result result;
    QElapsedTimer clock;
    clock.start();
    const Heard heard = aiEngineIsConnector(engine) ? testConnector(engine, progress, clock)
                        : engine == QLatin1String("codex") ? testCodex(progress, clock)
                                                           : testClaude(progress);
    if (!heard.stopped.isEmpty()) {
        result.text = heard.stopped;
        return result;
    }
    const double seconds = clock.elapsed() / 1000.0;
    result.ok = heard.usedTool && heard.answered;
    result.text = result.ok ? QObject::tr("It works: the AI used the editor's tools and answered in %1 s.")
                                  .arg(seconds, 0, 'f', 0)
                  : heard.answered ? QObject::tr("The AI answered but did not reach the editor's tools. The line above about the "
                                                 "editor's tools says what to fix.")
                                   : QObject::tr("No answer. What it said: %1")
                                         .arg(QString::fromUtf8(heard.printed).simplified().right(240));
    LOG_INFO() << "connect your AI test:" << engine << result.ok << seconds << "s";
    return result;
}

// ------------------------------------------------------------------ each AI's own answer (bridge app_tools ai-status)

static QString statusFile(const QString &engine)
{
    return QFileInfo(aiChatHistoryPath()).absolutePath()
           + QStringLiteral("/ai-status/%1.json").arg(engine);
}

QJsonObject savedStatus(const QString &engine)
{
    QFile file(statusFile(engine));
    return file.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(file.readAll()).object()
                                          : QJsonObject();
}

void refreshStatus(const QString &engine,
                   QObject *context,
                   bool models,
                   const std::function<void(const QJsonObject &)> &done)
{
    auto *process = new QProcess(context);
    process->setProcessChannelMode(QProcess::SeparateChannels);
    process->setWorkingDirectory(workDir());
    // the answer goes where savedStatus reads it, on every system
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    const QString folder = QFileInfo(aiChatHistoryPath()).absolutePath();
    env.insert(QStringLiteral("LETITEDIT_AI_STATUS_DIR"), QDir::toNativeSeparators(folder));
    process->setProcessEnvironment(env);
    QObject::connect(process, &QProcess::finished, context, [process, done]() {
        QJsonObject answer;
        for (const QByteArray &line : process->readAllStandardOutput().split('\n')) {
            const QJsonObject said = QJsonDocument::fromJson(line).object();
            if (said.value("result").isObject())
                answer = said.value("result").toObject();
        }
        process->deleteLater();
        done(answer);
    });
    QObject::connect(process,
                     &QProcess::errorOccurred,
                     context,
                     [process, done](QProcess::ProcessError error) {
                         if (error == QProcess::FailedToStart) {
                             process->deleteLater();
                             done(QJsonObject());
                         }
                     });
    QTimer::singleShot(models ? 180000 : 90000, process, [process]() { process->kill(); });
    QStringList args{aiRootPath(QStringLiteral("bridge/app_tools.py")),
                     QStringLiteral("ai-status"),
                     QStringLiteral("--ai"),
                     engine};
    if (models)
        args << QStringLiteral("--models");
    // the copy this window shows is the one whose sign-in is read (the tools look in fewer places of their own)
    const QString shown = engine == QLatin1String("claude")  ? claudeExe()
                          : engine == QLatin1String("codex") ? codexExe()
                                                             : QString();
    if (!shown.isEmpty())
        args << QStringLiteral("--program") << QDir::toNativeSeparators(shown);
    process->start(python(), args);
    process->closeWriteChannel();
}

void refreshModelsIfOld(const QString &engine, QObject *context, const std::function<void()> &done)
{
    // Codex keeps its own list (the chat asks its app-server), and a connector AI's list is saved by every chat start
    // (acp_host.save_choices) and by Connect Your AI once a day; Claude Code answers in about a second.
    static QSet<QString> asking;
    if (engine != QLatin1String("claude") || asking.contains(engine)
        || !aiEngineHere(aiChatSettings(), engine)
        || !qEnvironmentVariable("LETITEDIT_QA_MOCK_AI").isEmpty())
        return;
    const QDateTime last = QDateTime::fromSecsSinceEpoch(
        qint64(savedStatus(engine).value("fetched_at").toDouble()));
    if (last.secsTo(QDateTime::currentDateTime()) < 3600)
        return;
    asking.insert(engine);
    refreshStatus(engine, context, false, [engine, done](const QJsonObject &answer) {
        asking.remove(engine);
        if (!answer.value("models").toArray().isEmpty())
            done();
    });
}

bool switchedOff(const QString &engine)
{
    return aiChatRawSettings().value("ais_off").toArray().contains(engine);
}

// Takes the letitedit tools block Connect Your AI added out of Codex's config.toml (its comment, [mcp_servers.letitedit]
// and its sub-tables, or the older [mcp_servers.shotcut]); everything else stays as it is.
static QString removeToolsFromCodex()
{
    QFile file(codexHome() + QStringLiteral("/config.toml"));
    if (!file.exists())
        return QString();
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
        return QObject::tr("Could not read %1.").arg(QDir::toNativeSeparators(file.fileName()));
    const QStringList lines = QString::fromUtf8(file.readAll()).split(QLatin1Char('\n'));
    file.close();
    static const QRegularExpression header(
        QStringLiteral("^\\s*\\[\\[?\\s*([^\\]]+?)\\s*\\]\\]?\\s*(#.*)?$"));
    static const QRegularExpression ours(
        QStringLiteral("^mcp_servers\\.(letitedit|shotcut)(\\..*)?$"));
    QStringList kept;
    bool skipping = false;
    for (const QString &line : lines) {
        const auto table = header.match(line);
        if (table.hasMatch())
            skipping = ours.match(table.captured(1)).hasMatch();
        if (skipping || line.startsWith(QLatin1String("# letitedit's video editing tools")))
            continue;
        kept << line;
    }
    if (kept == lines)
        return QString();
    QSaveFile out(file.fileName());
    if (!out.open(QIODevice::WriteOnly | QIODevice::Text))
        return QObject::tr("Could not change %1.").arg(QDir::toNativeSeparators(file.fileName()));
    out.write(kept.join(QLatin1Char('\n')).toUtf8());
    return out.commit()
               ? QString()
               : QObject::tr("Could not change %1.").arg(QDir::toNativeSeparators(file.fileName()));
}

namespace {

// The approved design's colours and sizes (design/connect-your-ai, 5 Dec 2026).
const char *kSheet = R"(
QDialog#connectAiDialog { background: #161A1D; }
QDialog#connectAiDialog QLabel { color: #F4EFE6; background: transparent; font-size: 14px; }
QDialog#connectAiDialog QCheckBox { color: #F4EFE6; spacing: 7px; }
QDialog#connectAiDialog QLabel#connectHeading { font-size: 25px; font-weight: 700; }
QDialog#connectAiDialog QLabel[connectMuted="true"] { color: #b8c0c0; }
QDialog#connectAiDialog QLabel[connectSmall="true"] { font-size: 12px; }
QDialog#connectAiDialog QLabel[connectName="true"] { font-size: 17px; font-weight: 700; }
QDialog#connectAiDialog QLabel[connectBadge="true"] { font-size: 11px; background: #213d42; color: #abe4ed; border-radius: 4px; padding: 2px 6px; }
QDialog#connectAiDialog QLabel[connectH4="true"] { font-size: 14px; font-weight: 700; }
QDialog#connectAiDialog QLabel[connectGood="true"] { color: #b9d9c1; }
QDialog#connectAiDialog QLabel[connectBad="true"] { color: #e8b48c; }
QDialog#connectAiDialog QFrame[connectCard="true"] { background: #21272a; border: 1px solid #41494b; border-radius: 7px; }
QDialog#connectAiDialog QFrame[connectCard="true"][chatDefault="true"] { border-left: 3px solid #2A8597; }
QDialog#connectAiDialog QFrame[connectRule="true"] { background: transparent; border: none; border-top: 1px solid #41494b; border-radius: 0; }
QDialog#connectAiDialog QFrame[connectBox="true"] { background: #2c2925; border: 1px solid #554b40; border-radius: 6px; }
QDialog#connectAiDialog QPushButton { color: #F4EFE6; border: 1px solid #535d61; border-radius: 5px; background: #30373a; padding: 6px 11px; font-size: 14px; }
QDialog#connectAiDialog QPushButton:hover { background: #384044; }
QDialog#connectAiDialog QPushButton:disabled { color: #858a89; border-color: #3d4447; background: #282e31; }
QDialog#connectAiDialog QPushButton[primary="true"] { background: #C8653B; color: #17191a; border-color: #C8653B; font-weight: 600; }
QDialog#connectAiDialog QPushButton[primary="true"]:hover { background: #d4744b; }
QDialog#connectAiDialog QPushButton[primary="true"]:disabled { background: #6b4232; border-color: #6b4232; color: #2a2522; }
QDialog#connectAiDialog QPushButton[connectGear="true"] { font-size: 16px; padding: 4px 9px; }
QDialog#connectAiDialog QPushButton[connectGear="true"][open="true"] { background: #203d43; border-color: #2A8597; }
QDialog#connectAiDialog QPushButton[connectLink="true"] { border: none; background: transparent; color: #c3d1d3; padding: 0; font-size: 12px; text-align: left; text-decoration: underline; }
QDialog#connectAiDialog QPushButton[connectOption="true"] { text-align: left; }
QDialog#connectAiDialog QWidget#connectFooter { background: #202628; border-top: 1px solid #41494b; }
QDialog#connectAiDialog QWidget#connectFooter QCheckBox { font-size: 13px; }
)";

void restyle(QWidget *w, const char *property, const QVariant &value)
{
    if (w->property(property) == value)
        return;
    w->setProperty(property, value);
    w->style()->unpolish(w);
    w->style()->polish(w);
}

QLabel *label(const QString &text, std::initializer_list<const char *> looks = {})
{
    auto *l = new QLabel(text);
    l->setWordWrap(true);
    for (const char *look : looks)
        l->setProperty(look, true);
    return l;
}

// A panel under a card's top row: inset 16 px, a rule above, 15 px above and below.
QWidget *panelShell(QFrame *card, QVBoxLayout **inner)
{
    auto *shell = new QWidget;
    auto *outer = new QVBoxLayout(shell);
    outer->setContentsMargins(16, 0, 16, 0);
    auto *rule = new QFrame;
    rule->setProperty("connectRule", true);
    outer->addWidget(rule);
    *inner = new QVBoxLayout(rule);
    (*inner)->setContentsMargins(0, 15, 0, 15);
    (*inner)->setSpacing(6);
    card->layout()->addWidget(shell);
    shell->hide();
    return shell;
}

// One AI's card: its top row (name, status, what it can do, one button and the gear) and the panels under it.
struct Card
{
    QString id;
    QFrame *frame = nullptr;
    QLabel *badge = nullptr, *status = nullptr, *sub = nullptr;
    QPushButton *main = nullptr, *gear = nullptr, *noticeLink = nullptr;
    QWidget *settings = nullptr, *notice = nullptr, *confirm = nullptr, *feedback = nullptr;
    QLabel *version = nullptr, *tools = nullptr, *lastTest = nullptr, *lastHint = nullptr,
           *said = nullptr;
    QPushButton *reconnect = nullptr, *stopUsing = nullptr, *signOut = nullptr;
    QCheckBox *accept = nullptr;
    QPushButton *goOn = nullptr;
    QJsonObject st;         // the AI's last answer
    bool known = false;     // an answer has come this time
    bool installed = false; // as last shown
    bool asking = false;    // one is on its way
    QProcess *busy = nullptr;
    QString action;    // what the main button does now
    QString noticeFor; // "install" or "signin": what the notice's Continue does
};

// Connect Your AI while it is open.
struct ConnectWindow
{
    explicit ConnectWindow(QDialog &d) : dialog(d) {}

    QDialog &dialog;
    QList<Card *> cards;
    QCheckBox *background = nullptr;

    void build();
    Card *buildCard(const QString &id);
    void buildSettings(Card *c);
    void buildNotice(Card *c);
    void buildConfirm(Card *c);
    void show(Card *c, QWidget *panel);
    void fitHeight();
    void say(Card *c, const QString &words);
    void ask(Card *c, bool models = false);
    void refresh();
    void refreshCard(Card *c);
    QString name(Card *c) const { return programName(c->id); }
    bool connector(Card *c) const { return aiEngineIsConnector(c->id); }
    int signedIn(Card *c) const;
    QString update(Card *c) const;
    void pressMain(Card *c);
    void install(Card *c);
    void signIn(Card *c);
    void signOut(Card *c);
    void updateProgram(Card *c);
    void stopUsing(Card *c);
    void reconnect(Card *c);
    void testCard(Card *c);
    void runProgram(
        Card *c, const QStringList &args, const QString &waiting, int limitMs, const QString &done);
    void runStep(Card *c, const QString &step);
    void heardStep(Card *c, const QJsonObject &said);
    void closed();
};

int ConnectWindow::signedIn(Card *c) const
{
    const QJsonValue v = c->st.value("signed_in");
    return v.isBool() ? (v.toBool() ? 1 : 0) : -1;
}

// "needed" (letitedit needs a newer program: Codex for New video, a connector's pinned version), "available", or "".
QString ConnectWindow::update(Card *c) const
{
    if (!c->known || programOf(c->id).isEmpty())
        return QString();
    if (c->st.value("update").toString() == QLatin1String("needed")
        || !newVideoTooOldWords(c->id).isEmpty())
        return QStringLiteral("needed");
    return c->st.value("update").toString();
}

void ConnectWindow::build()
{
    dialog.setStyleSheet(QString::fromUtf8(kSheet));
    auto *page = new QVBoxLayout(&dialog);
    page->setContentsMargins(0, 0, 0, 0);
    page->setSpacing(0);
    auto *body = new QWidget;
    auto *layout = new QVBoxLayout(body);
    layout->setContentsMargins(22, 20, 22, 20);
    layout->setSpacing(0);
    auto *heading = new QLabel(QObject::tr("Connect Your AI"));
    heading->setObjectName(QStringLiteral("connectHeading"));
    layout->addWidget(heading);
    auto *intro = label(QObject::tr("Use the AI plan you already have on this PC."),
                        {"connectMuted"});
    intro->setObjectName(QStringLiteral("connectIntro"));
    layout->addWidget(intro);
    layout->addSpacing(16);
    for (const QString &id : aiEngineIds()) {
        Card *c = buildCard(id);
        layout->addWidget(c->frame);
        layout->addSpacing(8);
        cards << c;
    }
    layout->addSpacing(4);
    auto *privacy = label(privacyLine(), {"connectMuted", "connectSmall"});
    privacy->setObjectName(QStringLiteral("connectPrivacy"));
    layout->addWidget(privacy);
    layout->addStretch(1);
    page->addWidget(body, 1);

    auto *footer = new QWidget;
    footer->setObjectName(QStringLiteral("connectFooter"));
    footer->setAttribute(Qt::WA_StyledBackground, true);
    auto *row = new QHBoxLayout(footer);
    row->setContentsMargins(22, 9, 22, 9);
    background = new QCheckBox(
        QObject::tr("Let my AI work in the background on reviews and new openings"));
    background->setObjectName(QStringLiteral("connectBackground"));
    background->setToolTip(QObject::tr("Off: a review runs as a second conversation you can watch in the AI panel, and New "
                                       "hook can't write new words for the opening."));
    background->setChecked(aiChatRawSettings().value("background_jobs").toBool(true));
    QObject::connect(background, &QCheckBox::toggled, &dialog, [](bool on) {
        aiChatSaveSettings(QJsonObject{{"background_jobs", on}});
    });
    row->addWidget(background);
    row->addStretch(1);
    auto *close = new QPushButton(QObject::tr("Close"));
    close->setObjectName(QStringLiteral("connectClose"));
    QObject::connect(close, &QPushButton::clicked, &dialog, &QDialog::reject);
    row->addWidget(close);
    page->addWidget(footer);
}

Card *ConnectWindow::buildCard(const QString &id)
{
    auto *c = new Card;
    c->id = id;
    c->frame = new QFrame;
    c->frame->setObjectName(QStringLiteral("connectCard_") + id);
    c->frame->setProperty("connectCard", true);
    auto *column = new QVBoxLayout(c->frame);
    column->setContentsMargins(0, 0, 0, 0);
    column->setSpacing(0);

    auto *top = new QWidget;
    auto *grid = new QGridLayout(top);
    grid->setContentsMargins(16, 13, 16, 13);
    grid->setHorizontalSpacing(12);
    grid->setColumnMinimumWidth(0, 155);
    grid->setColumnStretch(0, 85);
    grid->setColumnStretch(1, 140);
    auto *nameBox = new QVBoxLayout;
    nameBox->setSpacing(2);
    auto *nameRow = new QHBoxLayout;
    nameRow->setSpacing(8);
    auto *title = new QLabel(aiEngineShortName(id));
    title->setObjectName(QStringLiteral("connectName_") + id);
    title->setProperty("connectName", true);
    nameRow->addWidget(title);
    c->badge = new QLabel(QObject::tr("Chat default"));
    c->badge->setObjectName(QStringLiteral("connectBadge_") + id);
    c->badge->setProperty("connectBadge", true);
    nameRow->addWidget(c->badge);
    nameRow->addStretch(1);
    nameBox->addLayout(nameRow);
    const QJsonObject notice = aiEntry(id).value("connect_notice").toObject();
    if (!notice.isEmpty()) {
        c->noticeLink = new QPushButton(
            notice.value("link").toString().replace(QLatin1Char('&'), QStringLiteral("&&")));
        c->noticeLink->setObjectName(QStringLiteral("connectNoticeLink_") + id);
        c->noticeLink->setProperty("connectLink", true);
        c->noticeLink->setCursor(Qt::PointingHandCursor);
        c->noticeLink->setSizePolicy(QSizePolicy::Maximum, QSizePolicy::Fixed);
        nameBox->addWidget(c->noticeLink);
    }
    grid->addLayout(nameBox, 0, 0, Qt::AlignVCenter);
    auto *info = new QVBoxLayout;
    info->setSpacing(1);
    c->status = label(QObject::tr("Checking..."));
    c->status->setObjectName(QStringLiteral("connectStatus_") + id);
    info->addWidget(c->status);
    c->sub = label(QString(), {"connectMuted", "connectSmall"});
    c->sub->setObjectName(QStringLiteral("connectCan_") + id);
    info->addWidget(c->sub);
    grid->addLayout(info, 0, 1, Qt::AlignVCenter);
    auto *actions = new QHBoxLayout;
    actions->setSpacing(6);
    c->main = new QPushButton;
    c->main->setObjectName(QStringLiteral("connectMain_") + id);
    actions->addWidget(c->main);
    c->gear = new QPushButton(QString(QChar(0x2699))
                              + QChar(0xFE0E)); // the gear as text, not an emoji
    c->gear->setObjectName(QStringLiteral("connectGear_") + id);
    c->gear->setProperty("connectGear", true);
    c->gear->setToolTip(QObject::tr("Settings"));
    c->gear->setAccessibleName(QObject::tr("%1 settings").arg(aiEngineShortName(id)));
    actions->addWidget(c->gear);
    grid->addLayout(actions, 0, 2, Qt::AlignVCenter);
    column->addWidget(top);

    buildSettings(c);
    if (c->noticeLink)
        buildNotice(c);
    buildConfirm(c);
    QVBoxLayout *inner = nullptr;
    c->feedback = panelShell(c->frame, &inner);
    c->feedback->setObjectName(QStringLiteral("connectFeedback_") + id);
    c->said = label(QString());
    c->said->setObjectName(QStringLiteral("connectSaid_") + id);
    c->said->setTextFormat(Qt::RichText);
    c->said->setOpenExternalLinks(true);
    c->said->setTextInteractionFlags(Qt::TextBrowserInteraction);
    inner->addWidget(c->said);

    QObject::connect(c->main, &QPushButton::clicked, &dialog, [this, c]() { pressMain(c); });
    QObject::connect(c->gear, &QPushButton::clicked, &dialog, [this, c]() {
        show(c, c->settings->isVisible() ? nullptr : c->settings);
    });
    if (c->noticeLink) {
        QObject::connect(c->noticeLink, &QPushButton::clicked, &dialog, [this, c]() {
            c->noticeFor = programOf(c->id).isEmpty() ? QStringLiteral("install")
                                                      : QStringLiteral("signin");
            show(c, c->notice);
        });
    }
    return c;
}

// The gear: Connection (the program, its tools and skills, the last test) and Account (Stop using, Sign out).
void ConnectWindow::buildSettings(Card *c)
{
    QVBoxLayout *inner = nullptr;
    c->settings = panelShell(c->frame, &inner);
    c->settings->setObjectName(QStringLiteral("connectSettings_") + c->id);
    inner->addWidget(label(QObject::tr("Connection"), {"connectH4"}));
    c->version = label(QString());
    c->version->setObjectName(QStringLiteral("connectVersion_") + c->id);
    inner->addWidget(c->version);
    c->tools = label(QString(), {"connectMuted", "connectSmall"});
    c->tools->setObjectName(QStringLiteral("connectTools_") + c->id);
    inner->addWidget(c->tools);
    c->lastTest = label(QString());
    c->lastTest->setObjectName(QStringLiteral("connectLastTest_") + c->id);
    inner->addWidget(c->lastTest);
    c->lastHint = label(QString(), {"connectMuted", "connectSmall"});
    c->lastHint->setObjectName(QStringLiteral("connectLastHint_") + c->id);
    inner->addWidget(c->lastHint);
    c->reconnect = new QPushButton(QObject::tr("Reconnect tools"));
    c->reconnect->setObjectName(QStringLiteral("connectReconnect_") + c->id);
    inner->addWidget(c->reconnect, 0, Qt::AlignLeft);

    auto *rule = new QFrame;
    rule->setProperty("connectRule", true);
    rule->setFixedHeight(1);
    inner->addSpacing(8);
    inner->addWidget(rule);
    inner->addSpacing(6);
    inner->addWidget(label(QObject::tr("Account"), {"connectH4"}));
    const QString who = name(c);
    const auto option = [inner](QPushButton *button, const QString &help) {
        auto *row = new QHBoxLayout;
        row->setSpacing(12);
        button->setProperty("connectOption", true);
        button->setFixedWidth(165);
        row->addWidget(button);
        row->addWidget(label(help, {"connectMuted", "connectSmall"}), 1);
        inner->addLayout(row);
    };
    c->stopUsing = new QPushButton(QObject::tr("Stop using in letitedit"));
    c->stopUsing->setObjectName(QStringLiteral("connectStopUsing_") + c->id);
    option(c->stopUsing,
           QObject::tr("Disconnect the editing tools. Stay signed in to %1.").arg(who));
    c->signOut = new QPushButton(QObject::tr("Sign out"));
    c->signOut->setObjectName(QStringLiteral("connectSignOut_") + c->id);
    option(c->signOut,
           connector(c) ? QObject::tr("End the Google sign-in kept by letitedit.")
                        : QObject::tr("End your %1 sign-in on this PC.").arg(who));
    QObject::connect(c->reconnect, &QPushButton::clicked, &dialog, [this, c]() { reconnect(c); });
    QObject::connect(c->stopUsing, &QPushButton::clicked, &dialog, [this, c]() { stopUsing(c); });
    QObject::connect(c->signOut, &QPushButton::clicked, &dialog, [this, c]() {
        show(c, c->confirm);
    });
}

// Antigravity's notice, in full, before Install and Sign in: Continue only after "I have read and accept".
void ConnectWindow::buildNotice(Card *c)
{
    const QJsonObject notice = aiEntry(c->id).value("connect_notice").toObject();
    QVBoxLayout *inner = nullptr;
    c->notice = panelShell(c->frame, &inner);
    c->notice->setObjectName(QStringLiteral("connectNotice_") + c->id);
    auto *box = new QFrame;
    box->setProperty("connectBox", true);
    auto *text = new QVBoxLayout(box);
    text->setContentsMargins(14, 14, 14, 14);
    text->setSpacing(6);
    text->addWidget(label(notice.value("title").toString(), {"connectH4"}));
    for (const QJsonValue &paragraph : notice.value("paragraphs").toArray())
        text->addWidget(label(paragraph.toString()));
    text->addSpacing(6);
    c->accept = new QCheckBox(
        notice.value("accept").toString(QObject::tr("I have read and accept this notice.")));
    c->accept->setObjectName(QStringLiteral("connectAccept_") + c->id);
    text->addWidget(c->accept);
    text->addSpacing(6);
    auto *buttons = new QHBoxLayout;
    buttons->setSpacing(6);
    auto *cancel = new QPushButton(QObject::tr("Cancel"));
    cancel->setObjectName(QStringLiteral("connectNoticeCancel_") + c->id);
    c->goOn = new QPushButton;
    c->goOn->setObjectName(QStringLiteral("connectContinue_") + c->id);
    c->goOn->setProperty("primary", true);
    buttons->addWidget(cancel);
    buttons->addWidget(c->goOn);
    buttons->addStretch(1);
    text->addLayout(buttons);
    inner->addWidget(box);
    QObject::connect(c->accept, &QCheckBox::toggled, c->goOn, &QPushButton::setEnabled);
    QObject::connect(cancel, &QPushButton::clicked, &dialog, [this, c]() { show(c, nullptr); });
    QObject::connect(c->goOn, &QPushButton::clicked, &dialog, [this, c]() {
        setFirstUseNoticeSeen(
            c->id); // what the background and Studio runs check (antigravity_session.notice_accepted)
        if (c->noticeFor == QLatin1String("install"))
            runStep(c, QStringLiteral("install"));
        else
            runStep(c, QStringLiteral("signin"));
    });
}

// Sign out, confirmed: for Claude Code and Codex it ends the person's own sign-in on the whole PC.
void ConnectWindow::buildConfirm(Card *c)
{
    QVBoxLayout *inner = nullptr;
    c->confirm = panelShell(c->frame, &inner);
    c->confirm->setObjectName(QStringLiteral("connectConfirm_") + c->id);
    auto *box = new QFrame;
    box->setProperty("connectBox", true);
    auto *text = new QVBoxLayout(box);
    text->setContentsMargins(14, 14, 14, 14);
    text->setSpacing(6);
    text->addWidget(
        label(QObject::tr("Sign out of %1?").arg(aiEngineShortName(c->id)), {"connectH4"}));
    text->addWidget(label(
        connector(c)
            ? QObject::tr(
                  "letitedit keeps its own %1 sign-in. This signs you out of %1 only in letitedit.")
                  .arg(aiEngineShortName(c->id))
            : QObject::tr(
                  "letitedit uses your own %1 sign-in. Signing out here signs you out across "
                  "this PC, including the terminal, VS Code and other apps that use it.")
                  .arg(name(c))));
    text->addWidget(
        label(QObject::tr("To keep your sign-in, choose “Stop using in letitedit” in Settings."),
              {"connectMuted", "connectSmall"}));
    auto *buttons = new QHBoxLayout;
    buttons->setSpacing(6);
    auto *cancel = new QPushButton(QObject::tr("Cancel"));
    cancel->setObjectName(QStringLiteral("connectConfirmCancel_") + c->id);
    auto *yes = new QPushButton(QObject::tr("Sign out"));
    yes->setObjectName(QStringLiteral("connectConfirmSignOut_") + c->id);
    buttons->addWidget(cancel);
    buttons->addWidget(yes);
    buttons->addStretch(1);
    text->addSpacing(4);
    text->addLayout(buttons);
    inner->addWidget(box);
    QObject::connect(cancel, &QPushButton::clicked, &dialog, [this, c]() { show(c, c->settings); });
    QObject::connect(yes, &QPushButton::clicked, &dialog, [this, c]() { signOut(c); });
}

// One panel under a card at a time (or none).
void ConnectWindow::show(Card *c, QWidget *panel)
{
    for (QWidget *w : {c->settings, c->notice, c->confirm, c->feedback}) {
        if (w)
            w->setVisible(w == panel);
    }
    if (panel == c->notice && c->accept) {
        c->accept->setChecked(false);
        c->goOn->setEnabled(false);
        c->goOn->setText(c->noticeFor == QLatin1String("install")
                             ? QObject::tr("Continue to install")
                             : QObject::tr("Continue to sign in"));
    }
    restyle(c->gear, "open", panel == c->settings);
    QTimer::singleShot(30, &dialog, [this]() { fitHeight(); });
}

// A panel opened or closed: the window keeps its width and takes the height it needs.
void ConnectWindow::fitHeight()
{
    QLayout *layout = dialog.layout();
    for (QLayout *inner : dialog.findChildren<QLayout *>())
        inner->invalidate(); // each card keeps the height it had with a panel open until told
    layout->invalidate();
    layout->activate();
    const int width = dialog.width();
    const int height = layout->hasHeightForWidth() ? layout->totalHeightForWidth(width)
                                                   : layout->totalSizeHint().height();
    dialog.resize(width, qMax(height, layout->totalMinimumSize().height()));
}

void ConnectWindow::say(Card *c, const QString &words)
{
    c->said->setText(words);
    show(c, words.isEmpty() ? nullptr : c->feedback);
}

// The AI's own program answers in the background; the card shows "Checking..." until it does.
void ConnectWindow::ask(Card *c, bool models)
{
    if (c->asking)
        return;
    c->asking = true;
    refreshStatus(c->id, &dialog, models, [this, c](const QJsonObject &answer) {
        c->asking = false;
        if (!answer.isEmpty())
            c->st = answer;
        else if (c->st.isEmpty())
            c->st = QJsonObject{{"installed", !programOf(c->id).isEmpty()}};
        c->known = true;
        refreshCard(c);
        const QString missing = missingWords(
            c->id); // installed once, its program gone: how to get it back
        if (programOf(c->id).isEmpty() && !missing.isEmpty() && c->said->text().isEmpty())
            say(c, missing.toHtmlEscaped());
        if (answer.value("models").toArray().size())
            aiChatSettingsChanged(); // the chat's model menu follows the AI's own list
    });
}

void ConnectWindow::refresh()
{
    for (Card *c : cards)
        refreshCard(c);
}

// The card's words and buttons as things are now.
void ConnectWindow::refreshCard(Card *c)
{
    const QJsonObject settingsNow = aiChatSettings();
    const bool isDefault = aiChatEngineId(settingsNow) == c->id && aiEngineHere(settingsNow, c->id);
    c->badge->setVisible(isDefault);
    restyle(c->frame, "chatDefault", isDefault);
    // installed: the program the chat itself would run (an npm shim left with no program behind it is not)
    const bool installed = !programOf(c->id).isEmpty();
    c->installed = installed;
    const int signedNow = signedIn(c);
    const bool off = switchedOff(c->id);
    const QString updateNow = update(c);
    const Status tested = status(c->id);
    const bool failed = tested.state == QLatin1String("attention");
    const QString plan = c->st.value("plan").toString();

    // The one status line.
    QStringList parts;
    if (!c->known) {
        parts << QObject::tr("Checking...");
    } else if (!installed && !missingWords(c->id).isEmpty()) {
        parts << QObject::tr("Program missing");
    } else if (!installed) {
        parts << QObject::tr("Not installed") << QObject::tr("Not signed in");
    } else {
        if (signedNow == 1)
            parts << QObject::tr("Signed in") << plan;
        else if (signedNow == 0)
            parts << QObject::tr("Installed") << QObject::tr("Signed out");
        else
            parts << QObject::tr("Installed");
        if (off)
            parts << QObject::tr("Not used in letitedit");
        if (updateNow == QLatin1String("needed"))
            parts << QObject::tr("Update needed");
        else if (updateNow == QLatin1String("available"))
            parts << QObject::tr("Update available");
        else if (!c->st.value("latest").toString().isEmpty())
            parts << QObject::tr("Up to date");
        if (failed && !off && signedNow != 0)
            parts << QObject::tr("Last test failed");
    }
    parts.removeAll(QString());
    c->status->setText(parts.join(QStringLiteral(" · ")));
    c->status->setToolTip(installed ? QDir::toNativeSeparators(programOf(c->id)) : QString());

    // What it can do in letitedit.
    const bool tooOld = updateNow == QLatin1String("needed")
                        && !newVideoTooOldWords(c->id).isEmpty();
    c->sub->setText(
        QStringList{QObject::tr("Chat"),
                    tooOld ? QObject::tr("Update for New video") : QObject::tr("New video"),
                    aiEngineCan(c->id, QStringLiteral("background"))
                        ? QObject::tr("Background runs")
                        : QObject::tr("No background runs")}
            .join(QStringLiteral(" · ")));

    // One button: rust only for a needed action.
    c->action = !installed                             ? QStringLiteral("install")
                : off                                  ? QStringLiteral("reconnect")
                : signedNow == 0                       ? QStringLiteral("signin")
                : updateNow == QLatin1String("needed") ? QStringLiteral("update")
                : failed                               ? QStringLiteral("reconnect")
                                                       : QStringLiteral("test");
    static const QMap<QString, const char *> words{{"install", QT_TR_NOOP("Install")},
                                                   {"reconnect", QT_TR_NOOP("Reconnect")},
                                                   {"signin", QT_TR_NOOP("Sign in")},
                                                   {"update", QT_TR_NOOP("Update")},
                                                   {"test", QT_TR_NOOP("Test")}};
    c->main->setText(QObject::tr(words.value(c->action)));
    restyle(c->main, "primary", c->action != QLatin1String("test"));
    c->main->setEnabled(!c->busy && (c->known || c->action == QLatin1String("install")));
    if (c->noticeLink)
        c->noticeLink->setVisible(true);

    // The gear's Connection and Account.
    const QString version = c->st.value("version").toString();
    c->version->setText(
        !installed ? QObject::tr("Program not installed")
                   : QStringLiteral("%1%2%3").arg(name(c),
                                                  version.isEmpty() ? QString()
                                                                    : QStringLiteral(" ") + version,
                                                  updateNow.isEmpty()
                                                      ? QString()
                                                      : QObject::tr(" · Update available")));
    bool hasTools = false, hasSkills = false;
    if (c->id == QLatin1String("claude")) {
        hasTools = claudeHasTools();
        hasSkills = skillsIn(claudeHome());
    } else if (c->id == QLatin1String("codex")) {
        hasTools = codexHasTools();
        hasSkills = skillsIn(codexHome());
    } else {
        hasTools = hasSkills = installed && signedNow == 1; // its own profile gets both at sign-in
    }
    if (off && connector(c))
        hasTools = false;
    c->tools->setText(
        !installed || (!hasTools && !hasSkills)
            ? QObject::tr("Tools and skills not set up")
            : QStringLiteral("%1 · %2").arg(hasTools ? QObject::tr("Tools connected")
                                                     : QObject::tr("Tools not connected"),
                                            hasSkills ? QObject::tr("Skills installed")
                                                      : QObject::tr("Skills not installed")));
    const bool working = installed && signedNow != 0;
    const QString when = tested.when.isValid()
                             ? QLocale().toString(tested.when.time(), QLocale::ShortFormat)
                             : QString();
    const QString day = !tested.when.isValid() ? QString()
                        : tested.when.date() == QDate::currentDate()
                            ? QObject::tr("today at %1").arg(when)
                        : tested.when.date() == QDate::currentDate().addDays(-1)
                            ? QObject::tr("yesterday at %1").arg(when)
                            : QLocale().toString(tested.when.date(), QLocale::ShortFormat);
    c->lastTest->setVisible(working);
    c->lastHint->setVisible(working);
    c->reconnect->setVisible(working);
    restyle(c->lastTest, "connectGood", tested.state == QLatin1String("ready"));
    restyle(c->lastTest, "connectBad", failed);
    if (tested.state == QLatin1String("ready")) {
        c->lastTest->setText(QObject::tr("✓ Last test passed"));
        c->lastHint->setText(
            QObject::tr("%1 opened the letitedit guide and replied.").arg(aiEngineShortName(c->id))
            + (day.isEmpty() ? QString()
                             : QStringLiteral("\n") + QObject::tr("Last checked %1").arg(day)));
    } else if (failed) {
        c->lastTest->setText(QObject::tr("✗ Last test failed"));
        c->lastHint->setText(
            tested.text.left(240)
            + (day.isEmpty() ? QString()
                             : QStringLiteral("\n") + QObject::tr("Last checked %1").arg(day)));
    } else {
        c->lastTest->setText(QObject::tr("Not tested yet"));
        c->lastHint->setText(QObject::tr("Test asks %1 to open the letitedit guide and reply.")
                                 .arg(aiEngineShortName(c->id)));
    }
    c->reconnect->setEnabled(!c->busy);
    c->stopUsing->setEnabled(!c->busy && installed && signedNow != 0 && !off);
    c->signOut->setEnabled(!c->busy && installed && signedNow == 1);
}

void ConnectWindow::pressMain(Card *c)
{
    if (c->action == QLatin1String("install"))
        install(c);
    else if (c->action == QLatin1String("signin"))
        signIn(c);
    else if (c->action == QLatin1String("update"))
        updateProgram(c);
    else if (c->action == QLatin1String("reconnect"))
        reconnect(c);
    else
        testCard(c);
}

// Install: Claude Code and Codex from their makers' own pages (letitedit never installs or repairs them itself); a connector
// AI after its notice, from letitedit's checked download.
void ConnectWindow::install(Card *c)
{
    if (c->notice) {
        c->noticeFor = QStringLiteral("install");
        show(c, c->notice);
        return;
    }
    if (connector(c)) {
        runStep(c, QStringLiteral("install"));
        return;
    }
    const QString page = c->id == QLatin1String("codex")
                             ? QStringLiteral("https://developers.openai.com/codex/cli")
                             : QStringLiteral("https://docs.claude.com/en/docs/claude-code/setup");
    Util::openUrl(QUrl(page));
    say(c,
        QObject::tr("%1's install page opened in your browser. This card updates by itself once it "
                    "is installed.")
            .arg(name(c)));
}

void ConnectWindow::signIn(Card *c)
{
    if (c->notice) {
        c->noticeFor = QStringLiteral("signin");
        show(c, c->notice);
        return;
    }
    if (connector(c)) {
        runStep(c, QStringLiteral("signin"));
        return;
    }
    const QStringList args = c->id == QLatin1String("codex")
                                 ? QStringList{QStringLiteral("login")}
                                 : QStringList{QStringLiteral("auth"), QStringLiteral("login")};
    runProgram(c,
               args,
               QObject::tr(
                   "Finish signing in on the page that opened in your browser. %1 waits 5 minutes.")
                   .arg(name(c)),
               330000,
               QObject::tr("%1 is signed in.").arg(name(c)));
}

void ConnectWindow::signOut(Card *c)
{
    if (connector(c)) {
        runStep(c, QStringLiteral("signout"));
        return;
    }
    const QStringList args = c->id == QLatin1String("codex")
                                 ? QStringList{QStringLiteral("logout")}
                                 : QStringList{QStringLiteral("auth"), QStringLiteral("logout")};
    runProgram(c,
               args,
               QObject::tr("Signing out of %1...").arg(name(c)),
               60000,
               QObject::tr("You are signed out of %1 on this PC.").arg(name(c)));
}

// Update: the program's own updater (claude update, codex update); a connector AI is downloaded again at the version
// letitedit expects.
void ConnectWindow::updateProgram(Card *c)
{
    if (connector(c)) {
        runStep(c, QStringLiteral("install"));
        return;
    }
    runProgram(c,
               {QStringLiteral("update")},
               QObject::tr("Updating %1...").arg(name(c)),
               600000,
               QObject::tr("%1 is updated.").arg(name(c)));
}

// Stop using in letitedit: letitedit's chat and runs leave this AI out, and its own program loses the letitedit tools.
// The person stays signed in.
void ConnectWindow::stopUsing(Card *c)
{
    QJsonArray off = aiChatRawSettings().value("ais_off").toArray();
    if (!off.contains(c->id))
        off.append(c->id);
    aiChatSaveSettings(QJsonObject{{"ais_off", off}});
    QString problem;
    if (c->id == QLatin1String("claude") && claudeHasTools()) {
        QByteArray printed;
        if (!leRun(claudeExe(),
                   {"mcp", "remove", "--scope", "user", "letitedit"},
                   nullptr,
                   &printed,
                   60000)
            && claudeHasTools())
            problem = QString::fromUtf8(printed).trimmed().right(300);
    } else if (c->id == QLatin1String("codex")) {
        problem = removeToolsFromCodex();
    }
    aiChatSettingsChanged();
    say(c,
        problem.isEmpty() ? QObject::tr("letitedit stopped using %1 and took its editing tools "
                                        "out. You are still signed in to %2.")
                                .arg(aiEngineShortName(c->id), name(c))
                          : problem.toHtmlEscaped());
    refresh();
}

// Reconnect: letitedit uses this AI again, its own program gets the letitedit tools and skills again, then a test.
void ConnectWindow::reconnect(Card *c)
{
    QJsonArray off = aiChatRawSettings().value("ais_off").toArray();
    for (int i = off.size() - 1; i >= 0; --i) {
        if (off.at(i).toString() == c->id)
            off.removeAt(i);
    }
    aiChatSaveSettings(QJsonObject{{"ais_off", off}});
    aiChatSettingsChanged();
    QStringList problems;
    if (c->id == QLatin1String("claude"))
        problems << addToolsToClaude() << installSkills();
    else if (c->id == QLatin1String("codex"))
        problems << addToolsToCodex() << installSkills();
    problems.removeAll(QString());
    refresh();
    if (!problems.isEmpty()) {
        say(c, problems.join(QStringLiteral("\n")).toHtmlEscaped());
        return;
    }
    testCard(c);
}

// Test: one small question, the way the chat sends them; the answer shows under the card.
void ConnectWindow::testCard(Card *c)
{
    QProgressDialog progress(QObject::tr("Asking %1 one small question...")
                                 .arg(aiEngineShortName(c->id)),
                             QObject::tr("Cancel"),
                             0,
                             0,
                             &dialog);
    progress.setWindowTitle(QObject::tr("Connect Your AI"));
    progress.setWindowModality(Qt::WindowModal);
    progress.setMinimumDuration(0);
    const Result r = ConnectAi::test(c->id, &progress);
    progress.close();
    say(c,
        (r.ok ? QStringLiteral("<span style='color:#b9d9c1'>✓</span> ")
              : QStringLiteral("<span style='color:#e8b48c'>✗</span> "))
            + r.text.toHtmlEscaped());
    refreshCard(c);
}

// Claude Code's or Codex's own command (sign in, sign out, update), in the background; the card asks again after it.
void ConnectWindow::runProgram(
    Card *c, const QStringList &args, const QString &waiting, int limitMs, const QString &done)
{
    const QString exe = programOf(c->id);
    if (exe.isEmpty())
        return;
    auto *process = new QProcess(&dialog);
    c->busy = process;
    process->setProcessChannelMode(QProcess::MergedChannels);
    process->setWorkingDirectory(workDir());
    auto heard = std::make_shared<QString>();
    QObject::connect(process,
                     &QProcess::finished,
                     &dialog,
                     [this, c, process, done, heard](int code, QProcess::ExitStatus how) {
                         const QString printed
                             = (*heard + QString::fromUtf8(process->readAll())).trimmed();
                         c->busy = nullptr;
                         process->deleteLater();
                         const bool ok = how == QProcess::NormalExit && code == 0;
                         say(c,
                             ok ? done.toHtmlEscaped()
                                : (printed.isEmpty()
                                       ? QObject::tr("%1 stopped without saying why.").arg(name(c))
                                       : printed.right(300))
                                      .toHtmlEscaped());
                         aiChatSettingsChanged();
                         ask(c);
                         refreshCard(c);
                     });
    QObject::connect(process,
                     &QProcess::errorOccurred,
                     &dialog,
                     [this, c, process](QProcess::ProcessError error) {
                         if (error != QProcess::FailedToStart)
                             return;
                         c->busy = nullptr;
                         process->deleteLater();
                         say(c, QObject::tr("%1 could not start.").arg(name(c)));
                         refreshCard(c);
                     });
    // what the program prints shows as it comes: a sign-in that prints its page's address instead of opening it is
    // still one click away
    QObject::connect(process, &QProcess::readyRead, &dialog, [this, c, process, waiting, heard]() {
        *heard += QString::fromUtf8(process->readAll());
        QStringList lines = heard->split(QLatin1Char('\n'), Qt::SkipEmptyParts);
        lines = lines.mid(qMax(0, lines.size() - 3));
        static const QRegularExpression link(QStringLiteral("(https://[^\\s<>\"]+)"));
        QString shown = lines.join(QLatin1Char('\n')).toHtmlEscaped();
        shown.replace(link, QStringLiteral("<a href=\"\\1\">\\1</a>"));
        say(c,
            waiting.toHtmlEscaped() + QStringLiteral("<br><small>")
                + shown.replace(QLatin1Char('\n'), QStringLiteral("<br>"))
                + QStringLiteral("</small>"));
    });
    QTimer::singleShot(limitMs, process, [process]() { process->kill(); });
    say(c, waiting.toHtmlEscaped());
    process->start(exe, args);
    process->closeWriteChannel();
    refreshCard(c);
}

// One line from a connector AI's setup step: what it says under its card (Google's verify link in full).
void ConnectWindow::heardStep(Card *c, const QJsonObject &said)
{
    const QString state = said.value("state").toString();
    QString words = said.value("message").toString().toHtmlEscaped();
    if (state == QLatin1String("downloading") && said.contains("percent"))
        words += QStringLiteral(" %1%").arg(said.value("percent").toInt());
    if (state == QLatin1String("verify")) {
        // Google's words and its whole link, plainly. Not a crash, and not a failed sign-in.
        const QString link = said.value("url").toString();
        words += QStringLiteral("<br>") + QObject::tr("Google says: %1").arg(said.value("google_said").toString().toHtmlEscaped());
        if (!link.isEmpty())
            words += QStringLiteral("<br><a href=\"%1\">%2</a>").arg(link.toHtmlEscaped(), QObject::tr("Verify your account"));
        words += QStringLiteral(" · <a href=\"%1\">%2</a>").arg(said.value("learn_more").toString().toHtmlEscaped(), QObject::tr("Learn more"));
        if (!link.isEmpty()) {
            // the whole link in words too, able to wrap: it runs to about 320 characters with no spaces
            QString shown = link;
            for (int at = shown.size() - (shown.size() % 60); at > 0; at -= 60)
                shown.insert(at, QChar(0x200B));
            words += QStringLiteral("<br><small>%1</small>").arg(shown.toHtmlEscaped());
        }
    }
    say(c, words);
}

// A step of a connector AI's setup (bridge/acp_host.py): each line it prints is one thing to say. Nothing here sees a link,
// a code or a token, except Google's own verify link, which is there for the person to open.
void ConnectWindow::runStep(Card *c, const QString &step)
{
    auto *process = new QProcess(&dialog);
    c->busy = process;
    process->setProcessChannelMode(QProcess::SeparateChannels);
    auto pending = std::make_shared<QByteArray>();
    QObject::connect(process,
                     &QProcess::readyReadStandardOutput,
                     &dialog,
                     [this, c, process, pending]() {
                         *pending += process->readAllStandardOutput();
                         int nl;
                         while ((nl = pending->indexOf('\n')) >= 0) {
                             const QJsonObject said
                                 = QJsonDocument::fromJson(pending->left(nl)).object();
                             pending->remove(0, nl + 1);
                             if (!said.isEmpty())
                                 heardStep(c, said);
                         }
                     });
    QObject::connect(process, &QProcess::finished, &dialog, [this, c, process]() {
        c->busy = nullptr;
        process->deleteLater();
        aiChatSettingsChanged();
        ask(c);
        refreshCard(c);
    });
    QObject::connect(process,
                     &QProcess::errorOccurred,
                     &dialog,
                     [this, c, process](QProcess::ProcessError error) {
                         if (error == QProcess::FailedToStart) {
                             c->busy = nullptr;
                             say(c, QObject::tr("The editor's tools for your AI cannot start."));
                             process->deleteLater();
                             refreshCard(c);
                         }
                     });
    say(c, QObject::tr("Starting..."));
    process->start(python(),
                   QStringList{aiRootPath(QStringLiteral("bridge/acp_host.py")),
                               step,
                               QStringLiteral("--ai"),
                               c->id});
    process->closeWriteChannel();
    refreshCard(c);
}

// The window has closed.
void ConnectWindow::closed()
{
    // a check still running calls back into what this function holds, which is about to go: closing the window in the
    // first seconds crashed the editor (T97)
    for (QProcess *process : dialog.findChildren<QProcess *>()) {
        process->disconnect();
        if (process->state()
            != QProcess::NotRunning) { // closed in the middle: the host's end takes its connector with it
            process->kill();
            process->waitForFinished(3000);
        }
    }
    qDeleteAll(cards);
}

} // namespace

void show(MainWindow *window)
{
    QDialog dialog(window);
    dialog.setObjectName(QStringLiteral("connectAiDialog"));
    dialog.setWindowTitle(QObject::tr("AI settings"));
    dialog.setMinimumWidth(640);
    dialog.resize(900, dialog.height());
    ConnectWindow w(dialog);
    w.build();
    w.refresh();
    // Each AI's own program answers in the background; a connector AI also reads the models it is offered once a day.
    for (Card *c : w.cards) {
        const qint64 age = qint64(QDateTime::currentSecsSinceEpoch()
                                  - savedStatus(c->id).value("fetched_at").toDouble());
        w.ask(c, aiEngineIsConnector(c->id) && age > 24 * 3600);
    }
    // An AI installed while this is open shows up, with no restart: a file check, then its program is asked.
    auto *again = new QTimer(&dialog);
    again->setInterval(3000);
    QObject::connect(again, &QTimer::timeout, &dialog, [&w]() {
        for (Card *c : w.cards) {
            if (c->known && !c->busy && !c->installed && !programOf(c->id).isEmpty())
                w.ask(c);
        }
    });
    again->start();
    dialog.exec();
    w.closed();
    aiChatSettingsChanged(); // the chat's top row and names follow what changed here
}

void install(MainWindow *window)
{
    auto *action = new QAction(QObject::tr("Connect Your AI..."), window);
    action->setObjectName(QStringLiteral("connectAiAction"));
    action->setToolTip(QObject::tr("Runs your own AI subscription: find it, set it up, test it"));
    QObject::connect(action, &QAction::triggered, window, [window]() { show(window); });
    window->addAction(action);
    for (QAction *menu : window->menuBar()->actions()) {
        if (menu->menu() && menu->text() == QLatin1String("AI")) {
            menu->menu()->insertAction(menu->menu()->actions().value(1), action);
            break;
        }
    }
}

} // namespace ConnectAi
