/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * letitedit on a Mac: see macletitedit.h.
 */
#include "letitedit/mac/macletitedit.h"

#include "Logger.h"
#include "letitedit/airoot.h"
#include "letitedit/chat/aichatpanel.h"
#include "letitedit/chat/connectai.h"
#include "mainwindow.h"

#include <QDesktopServices>
#include <QElapsedTimer>
#include <QProcess>
#include <QProcessEnvironment>
#include <QRegularExpression>
#include <QThread>
#include <QtWidgets>

#include <cerrno>
#include <csignal>
#include <sys/mount.h>
#include <sys/param.h>
#include <unistd.h>

namespace MacLetitedit {
namespace {

constexpr int kLoginShellMs = 5000;
constexpr int kPollMs = 300;
constexpr int kSetupSteps = 4;
constexpr char kPrefix[] = "letitedit-setup: ";

bool testWindow()
{
    return qEnvironmentVariableIsSet("LETITEDIT_QA")
           || qEnvironmentVariable("LETITEDIT_INSTANCE").startsWith(QStringLiteral("test-"));
}

// letitedit.app: the program is in Contents/MacOS.
QString bundle()
{
    return QDir::cleanPath(QCoreApplication::applicationDirPath() + QStringLiteral("/../.."));
}

// On a read-only disk, as a disk image is? statfs answers for the disk that really holds the folder. (Qt's
// QStorageInfo answers for "/", macOS's sealed read-only system disk, for the person's folders and Applications too.)
bool onReadOnlyDisk(const QString &path)
{
    struct statfs disk;
    return ::statfs(QFile::encodeName(path).constData(), &disk) == 0 && (disk.f_flags & MNT_RDONLY);
}

bool alive(qint64 pid)
{
    return pid > 0 && (::kill(pid_t(pid), 0) == 0 || errno == EPERM);
}

// ---- Move letitedit to Applications --------------------------------------------------------------------------------

bool discard(const QString &app)
{
    const QString testTrash = testWindow() ? qEnvironmentVariable("LETITEDIT_TRASH") : QString();
    if (!testTrash.isEmpty())
        return QDir().rename(app, testTrash + QStringLiteral("/replaced-letitedit.app"));
    return QFile::moveToTrash(app);
}

QString applicationsFolder()
{
    const QString named = qEnvironmentVariable("LETITEDIT_MAC_APPLICATIONS");
    if (!named.isEmpty())
        return QDir::cleanPath(named);
    if (QFileInfo(QStringLiteral("/Applications")).isWritable())
        return QStringLiteral("/Applications");
    // an account that may not write there: the person's own Applications folder
    const QString own = QDir::homePath() + QStringLiteral("/Applications");
    QDir().mkpath(own);
    return own;
}

// Copies the app (without freezing: ditto runs beside a progress window), takes the download mark off the copy, which
// macOS would otherwise run from a temporary place again, and opens it.
void copyToApplications(const QString &from)
{
    const QString folder = applicationsFolder();
    const QString target = folder + QStringLiteral("/letitedit.app");
    const QString half = folder + QStringLiteral("/.letitedit-moving.app");
    QDir(half).removeRecursively();

    QProcess copy;
    QProgressDialog progress(QObject::tr("Copying letitedit to Applications..."),
                             QObject::tr("Cancel"),
                             0,
                             0);
    progress.setObjectName(QStringLiteral("macMoveProgress"));
    progress.setWindowTitle(QStringLiteral("letitedit"));
    progress.setMinimumDuration(0);
    bool cancelled = false;
    QEventLoop loop;
    QObject::connect(&copy, &QProcess::finished, &loop, &QEventLoop::quit);
    QObject::connect(&progress, &QProgressDialog::canceled, &copy, [&]() {
        cancelled = true;
        copy.kill();
    });
    copy.start(QStringLiteral("/usr/bin/ditto"), {from, half});
    progress.show();
    if (copy.waitForStarted(5000) && copy.state() != QProcess::NotRunning)
        loop.exec();
    progress.reset();

    bool ok = !cancelled && copy.error() != QProcess::FailedToStart
              && copy.exitStatus() == QProcess::NormalExit && copy.exitCode() == 0;
    if (ok && QFileInfo::exists(target))
        ok = discard(target);
    if (ok)
        ok = QDir().rename(half, target);
    if (!ok) {
        QDir(half).removeRecursively();
        LOG_WARNING() << "move to Applications: not copied" << (cancelled ? "(cancelled)" : "")
                      << copy.readAllStandardError().left(400);
        if (!cancelled && !testWindow())
            QMessageBox::warning(
                nullptr,
                QStringLiteral("letitedit"),
                QObject::tr("letitedit couldn't be copied. In Finder, drag letitedit into your "
                            "Applications folder, then open it there."));
        return;
    }
    QProcess::execute(QStringLiteral("/usr/bin/xattr"),
                      {QStringLiteral("-dr"), QStringLiteral("com.apple.quarantine"), target});
    LOG_INFO() << "move to Applications: copied";
    if (testWindow() && qEnvironmentVariableIsSet("LETITEDIT_QA_NO_OPEN"))
        return;
    QProcess::startDetached(QStringLiteral("/usr/bin/open"), {QStringLiteral("-n"), target});
}

// ---- the setup step and its panel ----------------------------------------------------------------------------------

class Setup : public QObject
{
public:
    explicit Setup(MainWindow *window)
        : QObject(window)
        , m_window(window)
    {
        m_poll.setInterval(kPollMs);
        connect(&m_poll, &QTimer::timeout, this, [this]() { look(); });
    }

    bool running() const { return m_poll.isActive(); }

    void start()
    {
        m_retries = 0;
        m_firstTime = !QFileInfo::exists(
            aiRootPath(QStringLiteral("setup/letitedit-install.json")));
        run();
    }

    void uninstall();

protected:
    bool eventFilter(QObject *watched, QEvent *event) override
    {
        if (watched == m_window && event->type() == QEvent::Resize)
            place();
        return QObject::eventFilter(watched, event);
    }

private:
    void run()
    {
        m_output
            = QDir::tempPath()
              + QStringLiteral("/letitedit-setup-%1.log").arg(QCoreApplication::applicationPid());
        QFile::remove(m_output);
        m_following = false;
        m_read = 0;
        m_pid = 0;
        QProcess process;
        process.setProgram(QStringLiteral("/bin/sh"));
        process.setArguments({aiMacPayload() + QStringLiteral("/setup/setup.sh"),
                              QStringLiteral("--root"),
                              aiRoot(),
                              QStringLiteral("--app"),
                              bundle()});
        auto env = QProcessEnvironment::systemEnvironment();
        env.remove(QStringLiteral("LETITEDIT_SETUP_LOCKED"));
        process.setProcessEnvironment(env);
        process.setWorkingDirectory(QStringLiteral("/"));
        process.setStandardOutputFile(m_output, QIODevice::Append);
        process.setStandardErrorFile(m_output, QIODevice::Append);
        // detached: closing the window never leaves a half-stopped setup behind
        if (!process.startDetached(&m_pid)) {
            failed(QObject::tr("The setup step could not be started."), true);
            return;
        }
        LOG_INFO() << "setup: started";
        m_poll.start();
    }

    // The new complete lines of the run's own output, or of the status file while another run holds the folder.
    void look()
    {
        const bool gone = !alive(m_following ? m_other : m_pid);
        QFile file(m_following ? aiRootPath(QStringLiteral(".letitedit-versions/setup-status"))
                               : m_output);
        if (file.open(QIODevice::ReadOnly)) {
            if (file.size() < m_read)
                m_read = 0;
            file.seek(m_read);
            // not canReadLine(): on a file it only looks at what is already buffered, so it says no before any read
            while (m_poll.isActive() && !file.atEnd()) {
                const QByteArray line = file.readLine();
                if (!line.endsWith('\n'))
                    break;
                m_read = file.pos();
                const bool wasFollowing = m_following;
                handle(QString::fromUtf8(line).trimmed());
                if (wasFollowing != m_following)
                    return;
            }
        }
        if (!m_poll.isActive() || !gone)
            return;
        if (m_following && m_retries++ < 2) {
            run(); // the other run ended without a last word: take our own turn
            return;
        }
        failed(QObject::tr("The setup stopped before it finished."), true);
    }

    void handle(const QString &line)
    {
        if (!line.startsWith(QLatin1String(kPrefix)))
            return;
        const QString rest = line.mid(int(qstrlen(kPrefix)));
        const QString word = rest.section(QLatin1Char(' '), 0, 0);
        const QString text = rest.section(QLatin1Char(' '), 1);
        if (word == QLatin1String("ready")) {
            LOG_INFO() << "setup: nothing to do";
            m_poll.stop();
            if (m_panel && m_panel->isVisible())
                finished();
        } else if (word == QLatin1String("working")) {
            working();
        } else if (word == QLatin1String("pid")) {
            if (m_following)
                m_other = text.toLongLong();
        } else if (word == QLatin1String("step")) {
            working();
            const int number = text.section(QLatin1Char('/'), 0, 0).toInt();
            m_bar->setRange(0, kSetupSteps);
            m_bar->setValue(qBound(0, number - 1, kSetupSteps));
            m_step->setText(text.section(QLatin1Char(' '), 1));
            m_note->clear();
            LOG_INFO() << "setup: step" << number;
            place();
        } else if (word == QLatin1String("note")) {
            if (m_panel) {
                m_note->setText(text);
                place();
            }
        } else if (word == QLatin1String("done")) {
            LOG_INFO() << "setup: done";
            m_poll.stop();
            finished();
        } else if (word == QLatin1String("failed")) {
            failed(text, true);
        } else if (word == QLatin1String("move")) {
            failed(text, false);
        } else if (word == QLatin1String("busy")) {
            working();
            m_step->setText(QObject::tr("Another letitedit window is setting them up..."));
            m_following = true;
            m_read = 0;
            // until the holder's "pid" line is read, take it to be there
            m_other = QCoreApplication::applicationPid();
        }
    }

    void makePanel()
    {
        if (m_panel)
            return;
        m_panel = new QFrame(m_window);
        m_panel->setObjectName(QStringLiteral("macSetupPanel"));
        m_panel->setFrameShape(QFrame::StyledPanel);
        m_panel->setAutoFillBackground(true);
        m_panel->setFixedWidth(400);
        auto *layout = new QVBoxLayout(m_panel);
        layout->setContentsMargins(14, 12, 14, 12);
        const auto label = [&](const char *name) {
            auto *l = new QLabel(m_panel);
            l->setObjectName(QLatin1String(name));
            l->setWordWrap(true);
            l->setTextFormat(Qt::PlainText);
            layout->addWidget(l);
            return l;
        };
        m_title = label("macSetupTitle");
        QFont bold = m_title->font();
        bold.setBold(true);
        m_title->setFont(bold);
        m_step = label("macSetupStep");
        m_bar = new QProgressBar(m_panel);
        m_bar->setObjectName(QStringLiteral("macSetupProgress"));
        m_bar->setTextVisible(false);
        layout->addWidget(m_bar);
        m_note = label("macSetupNote");
        auto *buttons = new QHBoxLayout;
        layout->addLayout(buttons);
        buttons->addStretch();
        const auto button = [&](const char *name, const QString &text) {
            auto *b = new QPushButton(text, m_panel);
            b->setObjectName(QLatin1String(name));
            buttons->addWidget(b);
            return b;
        };
        m_log = button("macSetupLog", QObject::tr("Show log"));
        m_retry = button("macSetupRetry", QObject::tr("Try again"));
        m_connect = button("macSetupConnect", QObject::tr("Connect your AI..."));
        m_close = button("macSetupClose", QObject::tr("Hide"));
        connect(m_log, &QPushButton::clicked, this, [this]() {
            const QString log = aiRootPath(QStringLiteral(".letitedit-versions/install.log"));
            openForPerson(QUrl::fromLocalFile(QFileInfo::exists(log) ? log : m_output));
        });
        connect(m_retry, &QPushButton::clicked, this, [this]() { start(); });
        connect(m_connect, &QPushButton::clicked, this, [this]() {
            m_panel->hide();
            ConnectAi::show(m_window);
        });
        connect(m_close, &QPushButton::clicked, m_panel, &QWidget::hide);
        m_window->installEventFilter(this);
    }

    void show(const QString &title, bool log, bool retry, bool connectAi)
    {
        makePanel();
        m_title->setText(title);
        m_log->setVisible(log);
        m_retry->setVisible(retry);
        m_connect->setVisible(connectAi);
        m_panel->show();
        place();
    }

    void working()
    {
        if (m_panel && m_panel->isVisible() && m_state == State::Working)
            return;
        makePanel();
        m_state = State::Working;
        m_bar->setRange(0, 0);
        m_bar->show();
        m_step->setText(QObject::tr("Getting ready..."));
        m_note->setText(QObject::tr("You can edit meanwhile."));
        m_close->setText(QObject::tr("Hide"));
        show(m_firstTime ? QObject::tr("Setting up letitedit's AI tools (once)")
                         : QObject::tr("Updating letitedit's AI tools"),
             false,
             false,
             false);
    }

    void finished()
    {
        makePanel();
        m_state = State::Done;
        m_bar->hide();
        m_step->setText(m_firstTime
                            ? QObject::tr("Connect Claude Code or Codex to edit with your AI.")
                            : QObject::tr("Your videos and settings are as they were."));
        m_note->clear();
        m_close->setText(QObject::tr("Close"));
        show(QObject::tr("letitedit's AI tools are ready"), false, false, m_firstTime);
        aiChatSettingsChanged(); // the tools' Python and the list of AIs are there now
        if (!m_firstTime)
            QTimer::singleShot(12000, this, [this]() {
                if (m_state == State::Done)
                    m_panel->hide();
            });
    }

    void failed(const QString &why, bool again)
    {
        LOG_WARNING() << "setup: failed";
        m_poll.stop();
        makePanel();
        m_state = State::Failed;
        m_bar->hide();
        m_step->setText(why);
        m_note->setText(QObject::tr("You can edit by hand meanwhile."));
        m_close->setText(QObject::tr("Close"));
        show(QObject::tr("letitedit's AI tools aren't set up yet"), true, again, false);
    }

    void place()
    {
        if (!m_panel)
            return;
        m_panel->adjustSize();
        const int height = m_panel->layout()->totalHeightForWidth(m_panel->width());
        if (height > 0)
            m_panel->resize(m_panel->width(), height);
        m_panel->move(m_window->width() - m_panel->width() - 16,
                      m_window->height() - m_panel->height() - 16);
        m_panel->raise();
    }

    enum class State { Idle, Working, Done, Failed };

    MainWindow *m_window;
    QTimer m_poll;
    State m_state = State::Idle;
    QString m_output;
    qint64 m_read = 0;
    qint64 m_pid = 0;
    qint64 m_other = 0;
    int m_retries = 0;
    bool m_following = false;
    bool m_firstTime = false;
    QFrame *m_panel = nullptr;
    QLabel *m_title = nullptr;
    QLabel *m_step = nullptr;
    QLabel *m_note = nullptr;
    QProgressBar *m_bar = nullptr;
    QPushButton *m_log = nullptr;
    QPushButton *m_retry = nullptr;
    QPushButton *m_connect = nullptr;
    QPushButton *m_close = nullptr;
};

// ---- Uninstall letitedit... ----------------------------------------------------------------------------------------

void Setup::uninstall()
{
    const QString script = aiRootPath(QStringLiteral("uninstall.sh"));
    auto *box = new QMessageBox(m_window);
    box->setAttribute(Qt::WA_DeleteOnClose);
    box->setObjectName(QStringLiteral("macUninstallDialog"));
    box->setWindowTitle(QObject::tr("Uninstall letitedit"));
    box->setTextFormat(Qt::PlainText);
    if (running() || !QFileInfo::exists(script)) {
        box->setText(running() ? QObject::tr("letitedit is still setting up its AI tools.")
                               : QObject::tr("letitedit's AI tools aren't set up."));
        box->setInformativeText(
            running()
                ? QObject::tr("Try again when that has finished.")
                : QObject::tr("To remove letitedit, drag it from Applications to the Trash."));
        box->setStandardButtons(QMessageBox::Close);
        box->open();
        return;
    }
    box->setText(QObject::tr("Uninstall letitedit from this Mac?"));
    box->setInformativeText(QObject::tr(
        "This takes letitedit out of Claude Code and Codex, removes its program files, "
        "downloaded models and caches, and moves the app to the Trash. Your videos, Looks "
        "and My assets in Movies/letitedit stay."));
    auto *everything = new QCheckBox(QObject::tr(
                                         "Also remove my letitedit settings and saved Studio jobs"),
                                     box);
    everything->setObjectName(QStringLiteral("macUninstallAll"));
    box->setCheckBox(everything);
    auto *remove = box->addButton(QObject::tr("Uninstall"), QMessageBox::DestructiveRole);
    remove->setObjectName(QStringLiteral("macUninstallConfirm"));
    box->setDefaultButton(box->addButton(QMessageBox::Cancel));
    connect(remove, &QPushButton::clicked, this, [this, everything, script]() {
        const bool all = everything->isChecked();
        // the window's own process has the first one (the watchdog) as its parent, which ends right after it
        const qint64 wait = qEnvironmentVariableIsSet("LETITEDIT_WATCHDOG") && ::getppid() > 1
                                ? qint64(::getppid())
                                : QCoreApplication::applicationPid();
        const auto startRemoval = [script, wait, all]() {
            const QString log = QDir::tempPath() + QStringLiteral("/letitedit-uninstall.log");
            QStringList args{QStringLiteral("-c"),
                             QStringLiteral(
                                 "log=$1; shift; sh \"$@\" > \"$log\" 2>&1 || "
                                 "{ [ -n \"${LETITEDIT_QA:-}\" ] || /usr/bin/open -e \"$log\"; }"),
                             QStringLiteral("letitedit-uninstall"),
                             log,
                             script,
                             QStringLiteral("--yes"),
                             QStringLiteral("--wait-pid"),
                             QString::number(wait)};
            if (all)
                args << QStringLiteral("--all");
            QProcess process;
            process.setProgram(QStringLiteral("/bin/sh"));
            process.setArguments(args);
            process.setWorkingDirectory(QStringLiteral("/"));
            if (!process.startDetached())
                LOG_WARNING() << "uninstall: could not be started";
            else
                LOG_INFO() << "uninstall: started";
        };
        // the window ends the process from inside close() once it may close, so the removal starts on its way out
        const auto leaving = connect(m_window, &MainWindow::aboutToShutDown, this, startRemoval);
        if (!m_window->close()) { // unsaved changes and the person said no: nothing is removed
            disconnect(leaving);
            return;
        }
        QCoreApplication::quit();
    });
    box->open();
}

} // namespace

QString build()
{
    static const QString stamp = []() {
        QFile marker(aiMacPayload() + QStringLiteral("/setup/letitedit-install.json"));
        if (!marker.open(QIODevice::ReadOnly))
            return QString();
        const QString value = QJsonDocument::fromJson(marker.read(16384))
                                  .object()
                                  .value(QStringLiteral("build"))
                                  .toString();
        static const QRegularExpression build(QStringLiteral("^\\d{8}\\.\\d+$"));
        return build.match(value).hasMatch() ? value : QString();
    }();
    return stamp;
}

void openForPerson(const QUrl &url)
{
    if (qEnvironmentVariableIsSet(
            "LETITEDIT_QA")) { // a test window never opens anything on the screen
        QFile file(qEnvironmentVariable("LETITEDIT_QA_OPEN_URL_FILE"));
        if (!file.fileName().isEmpty() && file.open(QIODevice::Append))
            file.write(url.toString().toUtf8() + '\n');
        return;
    }
    QDesktopServices::openUrl(url);
}

bool moveToApplicationsFirst()
{
    const QString app = bundle();
    if (build().isEmpty() || !app.endsWith(QLatin1String(".app")))
        return false;
    if (!app.contains(QLatin1String("/AppTranslocation/")) && !onReadOnlyDisk(app))
        return false;
    LOG_INFO() << "move to Applications: this copy runs from a disk image or a temporary place";
    // a test answers instead of the person: "move" or "quit"
    QString answer = testWindow() ? qEnvironmentVariable("LETITEDIT_QA_MOVE") : QString();
    if (answer.isEmpty()) {
        QMessageBox box;
        box.setObjectName(QStringLiteral("macMoveDialog"));
        box.setIcon(QMessageBox::Information);
        box.setWindowTitle(QStringLiteral("letitedit"));
        box.setText(QObject::tr("Move letitedit to Applications first"));
        box.setInformativeText(
            QObject::tr("letitedit is running from its disk image or a temporary copy, which macOS "
                        "removes later. It sets up its AI tools once it is in your Applications "
                        "folder. A letitedit already there goes to the Trash."));
        auto *move = box.addButton(QObject::tr("Move to Applications"), QMessageBox::AcceptRole);
        box.addButton(QObject::tr("Quit"), QMessageBox::RejectRole);
        box.setDefaultButton(move);
        box.exec();
        answer = box.clickedButton() == move ? QStringLiteral("move") : QStringLiteral("quit");
    }
    if (answer == QLatin1String("move"))
        copyToApplications(app);
    return true;
}

void askLoginShellPath()
{
    QString shell = qEnvironmentVariable("LETITEDIT_MAC_LOGIN_SHELL");
    if (shell == QLatin1String("off"))
        return;
    if (shell.isEmpty()) {
        shell = qEnvironmentVariable("SHELL");
        const QString name = QFileInfo(shell).fileName();
        if (name != QLatin1String("zsh") && name != QLatin1String("bash"))
            shell = QStringLiteral("/bin/zsh");
    }
    QThread *thread = QThread::create([shell]() {
        QElapsedTimer clock;
        clock.start();
        QProcess ask;
        ask.setStandardInputFile(QProcess::nullDevice());
        ask.setStandardErrorFile(QProcess::nullDevice());
        ask.start(shell,
                  {QStringLiteral("-l"),
                   QStringLiteral("-c"),
                   QStringLiteral("printf '\\n__LETITEDIT_PATH__%s__END__\\n' \"$PATH\"")});
        if (!ask.waitForFinished(kLoginShellMs)) {
            ask.kill();
            ask.waitForFinished(1000);
        }
        // the person's startup files may print things of their own: only the marked line counts
        static const QRegularExpression marked(
            QStringLiteral("__LETITEDIT_PATH__([^\\n]*)__END__"));
        const QString theirs
            = marked.match(QString::fromUtf8(ask.readAllStandardOutput())).captured(1);
        const qint64 ms = clock.elapsed();
        QMetaObject::invokeMethod(
            qApp,
            [theirs, ms]() {
                const QString home = QDir::homePath();
                QStringList merged;
                const auto add = [&merged](const QStringList &folders) {
                    for (const QString &folder : folders) {
                        if (folder.startsWith(QLatin1Char('/')) && !merged.contains(folder))
                            merged << folder;
                    }
                };
                add(theirs.split(QLatin1Char(':'), Qt::SkipEmptyParts));
                add(qEnvironmentVariable("PATH").split(QLatin1Char(':'), Qt::SkipEmptyParts));
                add({home + QStringLiteral("/.local/bin"),
                     QStringLiteral("/opt/homebrew/bin"),
                     QStringLiteral("/usr/local/bin")});
                qputenv("PATH", merged.join(QLatin1Char(':')).toUtf8());
                LOG_INFO() << "PATH:"
                           << (theirs.isEmpty() ? "no answer from the login shell after"
                                                : "the login shell's, after")
                           << ms << "ms;" << merged.size() << "folders";
            },
            Qt::QueuedConnection);
    });
    QObject::connect(thread, &QThread::finished, thread, &QObject::deleteLater);
    thread->start();
}

void install(MainWindow *window)
{
    if (build().isEmpty()) // a developer's build: nothing to set up or remove
        return;
    auto *setup = new Setup(window);
    if (auto *help = window->findChild<QMenu *>(QStringLiteral("menuHelp"))) {
        auto *action = new QAction(QObject::tr("Uninstall letitedit..."), window);
        action->setObjectName(QStringLiteral("actionUninstallLetitedit"));
        action->setMenuRole(QAction::ApplicationSpecificRole); // in the letitedit menu
        QObject::connect(action, &QAction::triggered, setup, [setup]() { setup->uninstall(); });
        window->addAction(action);
        help->addAction(action);
    }
    const QString mode = qEnvironmentVariable("LETITEDIT_MAC_SETUP");
    if (mode == QLatin1String("off") || (testWindow() && mode != QLatin1String("1")))
        return;
    QTimer::singleShot(0, setup, [setup]() { setup->start(); });
}

} // namespace MacLetitedit
