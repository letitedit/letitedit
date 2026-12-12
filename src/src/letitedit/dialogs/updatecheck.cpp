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

#include "letitedit/dialogs/updatecheck.h"

#include "Logger.h"
#include "letitedit/dialogs/problemreport.h"
#ifdef Q_OS_MAC
#include "letitedit/mac/macletitedit.h"
#endif
#include "mainwindow.h"
#include "settings.h"
#include "util.h"

#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QRegularExpression>
#include <QtWidgets>

namespace UpdateCheck {

// The file naming the newest build (T368; on letitedit.app since 24 Nov 2026, the owner's yes). Only the person's own
// window (instance "main") reads it; test windows check nothing unless LETITEDIT_UPDATE_URL names a stand-in.
static const char kUpdateUrl[] = "https://letitedit.app/latest.json";
static const char kDownloadPage[] = "https://letitedit.app/";
static constexpr qint64 kDayMs = 24LL * 3600 * 1000;

static QPointer<QAction> g_checkAction;
static QPointer<QAction> g_automaticAction;
#if !defined(Q_OS_LINUX) && !defined(Q_OS_MAC)
static QString g_readyUrl;
#endif

static QString settingsFile()
{
    return QDir::fromNativeSeparators(Settings.appDataLocation()) + QStringLiteral("/update-check.json");
}

static QJsonObject readSettings()
{
    QFile file(settingsFile());
    if (!file.open(QIODevice::ReadOnly))
        return QJsonObject();
    QByteArray data = file.readAll();
    if (data.startsWith("\xEF\xBB\xBF"))
        data = data.mid(3);
    return QJsonDocument::fromJson(data).object();
}

static void saveSettings(const QJsonObject &changes)
{
    QJsonObject values = readSettings();
    for (auto it = changes.begin(); it != changes.end(); ++it)
        values.insert(it.key(), it.value());
    QSaveFile file(settingsFile());
    if (file.open(QIODevice::WriteOnly)) {
        file.write(QJsonDocument(values).toJson());
        file.commit();
    }
}

static bool automatic()
{
    return readSettings().value(QStringLiteral("automatic")).toBool(true);
}

QString updateUrl()
{
    QString address;
    if (qEnvironmentVariableIsSet("LETITEDIT_UPDATE_URL"))
        address = qEnvironmentVariable("LETITEDIT_UPDATE_URL").trimmed();
    else if (qEnvironmentVariable("LETITEDIT_INSTANCE", QStringLiteral("main")) == QLatin1String("main"))
        address = QString::fromLatin1(kUpdateUrl);
    const QUrl url(address);
    if (address.compare(QStringLiteral("off"), Qt::CaseInsensitive) == 0 || !url.isValid() || !url.userInfo().isEmpty())
        return QString();
    if (url.scheme() == QLatin1String("https") && !url.host().isEmpty())
        return address;
    // the local stand-in of the checks
    if (url.scheme() == QLatin1String("http")
        && (url.host() == QLatin1String("127.0.0.1") || url.host() == QLatin1String("localhost")))
        return address;
    return QString();
}

static bool parseBuild(const QString &name, qint64 *day, int *number)
{
    static const QRegularExpression build(QStringLiteral("^(\\d{8})\\.(\\d+)$"));
    const auto m = build.match(name.trimmed());
    if (!m.hasMatch())
        return false;
    *day = m.captured(1).toLongLong();
    *number = m.captured(2).toInt();
    return true;
}

bool isNewer(const QString &latest, const QString &mine)
{
    qint64 latestDay = 0, mineDay = 0;
    int latestNumber = 0, mineNumber = 0;
    if (!parseBuild(latest, &latestDay, &latestNumber) || !parseBuild(mine, &mineDay, &mineNumber))
        return false;
    return latestDay > mineDay || (latestDay == mineDay && latestNumber > mineNumber);
}

// Linux and macOS have their own object in the feed and their own notice; the names say "linux" for both.
#if defined(Q_OS_LINUX) || defined(Q_OS_MAC)
static QString linuxBuild(const QString &value)
{
    // The package marker and the feed can name the build directly or as part of the package version.
    static const QRegularExpression stamp(QStringLiteral(R"(^(?:[0-9]+\.[0-9]+\.[0-9]+-(?:beta-)?)?([0-9]{8})\.([0-9]+)$)"));
    const auto match = stamp.match(value.trimmed());
    bool ok = false;
    const int number = match.captured(2).toInt(&ok);
    return ok ? match.captured(1) + QLatin1Char('.') + QString::number(number) : QString();
}

#ifdef Q_OS_MAC
static QString installedLinuxBuild()
{
    return linuxBuild(MacLetitedit::build()); // the marker of the tool files inside this app
}

// The disk image: on letitedit.app, or among the public releases on GitHub.
static bool downloadAddress(const QString &url)
{
    const QUrl target(url, QUrl::StrictMode);
    if (!target.isValid() || target.scheme() != QLatin1String("https")
        || !target.userInfo().isEmpty() || target.port(443) != 443)
        return false;
    return target.host() == QLatin1String("letitedit.app")
           || (target.host() == QLatin1String("github.com")
               && target.path(QUrl::FullyEncoded)
                      .startsWith(QLatin1String("/letitedit/letitedit/releases/"))
               && !target.path().contains(QLatin1String("/..")));
}
#else
static QString installedLinuxBuild()
{
    // app/bin/letitedit belongs to one installed version. The install prefix's "current" link can change
    // while this editor is running, so read the marker beside its own app directory.
    QFile marker(QCoreApplication::applicationDirPath() + QStringLiteral("/../../setup/letitedit-install.json"));
    if (!marker.open(QIODevice::ReadOnly))
        return {};
    const auto package = QJsonDocument::fromJson(marker.read(16384)).object();
    return linuxBuild(package.value(QStringLiteral("build")).toString());
}

static bool downloadAddress(const QString &url)
{
    const QUrl target(url, QUrl::StrictMode);
    return Util::isHttpsOnHost(url, QStringLiteral("letitedit.app"))
           && target.host() == QLatin1String("letitedit.app") && target.port(443) == 443;
}
#endif

static bool validLinuxRelease(const QJsonObject &latest)
{
    const auto build = linuxBuild(latest.value(QStringLiteral("build")).toString());
    return !build.isEmpty() && downloadAddress(latest.value(QStringLiteral("url")).toString())
           && (!latest.contains(QStringLiteral("version"))
               || linuxBuild(latest.value(QStringLiteral("version")).toString()) == build)
           && (!latest.contains(QStringLiteral("notes"))
               || latest.value(QStringLiteral("notes")).isString());
}

// Forgets a ready notice. The status bar is left alone: its note times out by itself, and clearing it here could
// wipe an unrelated message.
static void clearLinuxNotice()
{
    if (!g_checkAction)
        return;
    g_checkAction->setData({});
    g_checkAction->setText(QObject::tr("Check for updates"));
}

static void showLinuxDetails()
{
    if (!g_checkAction)
        return;
    const auto latest = g_checkAction->data().toJsonObject();
    if (latest.isEmpty())
        return;
    const auto build = linuxBuild(latest.value(QStringLiteral("build")).toString());
    auto box = new QMessageBox(&MAIN);
    box->setAttribute(Qt::WA_DeleteOnClose);
    box->setTextFormat(Qt::PlainText);
    const QString notes = latest.value(QStringLiteral("notes")).toString().simplified().left(240);
#ifdef Q_OS_MAC
    box->setObjectName(QStringLiteral("macUpdateNotice"));
    box->setWindowTitle(QObject::tr("Mac update"));
    box->setText(QObject::tr("letitedit %1 is ready for Mac")
                     .arg(latest.value(QStringLiteral("version")).toString(build)));
    const QString install = QObject::tr(
        "Open the downloaded disk image, drag letitedit into Applications and choose "
        "Replace. Your videos and settings stay.");
#else
    box->setObjectName(QStringLiteral("linuxUpdateNotice"));
    box->setWindowTitle(QObject::tr("Linux update"));
    box->setText(QObject::tr("letitedit %1 is ready for Linux.")
                     .arg(latest.value(QStringLiteral("version")).toString(build)));
    const QString install = QObject::tr("Run the new .run file to update. It prepares the new version beside the current one "
                                        "and keeps the previous version.");
#endif
    box->setInformativeText(notes.isEmpty() ? install : notes + QStringLiteral("\n\n") + install);
#ifdef Q_OS_MAC
    auto download = box->addButton(QObject::tr("Download"), QMessageBox::ActionRole);
    auto dismiss = box->addButton(QObject::tr("Don't show again for this version"),
                                  QMessageBox::ActionRole);
    download->setObjectName(QStringLiteral("macUpdateDownload"));
    dismiss->setObjectName(QStringLiteral("macUpdateDismiss"));
#else
    auto download = box->addButton(QObject::tr("Open download page"), QMessageBox::ActionRole);
    auto dismiss = box->addButton(QObject::tr("Don't show again for this version"), QMessageBox::ActionRole);
    download->setObjectName(QStringLiteral("linuxUpdateDownload"));
    dismiss->setObjectName(QStringLiteral("linuxUpdateDismiss"));
#endif
    box->setDefaultButton(box->addButton(QMessageBox::Close));
    QObject::connect(download,
                     &QPushButton::clicked,
                     box,
                     [url = latest.value(QStringLiteral("url")).toString()]() {
#ifdef Q_OS_MAC
                         MacLetitedit::openForPerson(QUrl(url));
#else
        Util::startDetached(QStringLiteral("xdg-open"), {url});
#endif
                     });
    QObject::connect(dismiss, &QPushButton::clicked, box, [build, latest]() {
        saveSettings({{QStringLiteral("dismissed_build"), build}});
        if (g_checkAction && g_checkAction->data().toJsonObject() == latest)
            clearLinuxNotice();
    });
    box->open();
}

static void showReady(const QJsonObject &latest)
{
    if (!g_checkAction)
        return;
    g_checkAction->setData(latest);
#ifdef Q_OS_MAC
    const auto title = QObject::tr("Mac update %1 is ready")
                           .arg(linuxBuild(latest.value(QStringLiteral("build")).toString()));
#else
    const auto title = QObject::tr("Linux update %1 is ready").arg(linuxBuild(latest.value(QStringLiteral("build")).toString()));
#endif
    g_checkAction->setText(title + QStringLiteral("..."));
    auto action = new QAction(QObject::tr("%1. See update details.").arg(title), &MAIN);
    action->setObjectName(QStringLiteral("updateReadyAction"));
    QObject::connect(action, &QAction::triggered, &MAIN, showLinuxDetails);
    MAIN.showStatusMessage(action, 30);
}
#else
static void showReady(const QJsonObject &latest)
{
    const QString candidate = latest.value(QStringLiteral("url")).toString();
    g_readyUrl = Util::isHttpsOnHost(candidate, QStringLiteral("letitedit.app")) ? candidate : QString::fromLatin1(kDownloadPage);
    const QString version = latest.value(QStringLiteral("version")).toString(latest.value(QStringLiteral("build")).toString())
                                .left(40);
    auto action = new QAction(QObject::tr("A new version of letitedit is ready (%1). Click here to get it.").arg(version), &MAIN);
    action->setObjectName(QStringLiteral("updateReadyAction"));
    QObject::connect(action, &QAction::triggered, &MAIN, []() { Util::openUrl(QUrl(g_readyUrl)); });
    MAIN.showStatusMessage(action, 30);
    if (g_checkAction)
        g_checkAction->setText(QObject::tr("A new version is ready (%1)...").arg(version));
}

#endif

// quiet: the daily check (says nothing unless a new version is ready)
static void checkNow(bool quiet)
{
#if defined(Q_OS_LINUX) || defined(Q_OS_MAC)
    // Without the installed package's own number there is nothing to compare with: no request at all.
    const QString address = installedLinuxBuild().isEmpty() ? QString() : updateUrl();
#else
    const QString address = updateUrl();
#endif
    if (address.isEmpty()) {
        if (!quiet)
            MAIN.showStatusMessage(QObject::tr("This version of letitedit can't check for updates yet."));
        return;
    }
    saveSettings({{QStringLiteral("last_check"), QDateTime::currentDateTimeUtc().toString(Qt::ISODate)}});
    QNetworkRequest request{QUrl(address)};
    request.setHeader(QNetworkRequest::UserAgentHeader, QStringLiteral("letitedit/%1").arg(ProblemReport::buildName()));
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::NoLessSafeRedirectPolicy);
    request.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    request.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
    request.setTransferTimeout(15000);
    auto network = new QNetworkAccessManager(&MAIN);
    QNetworkReply *reply = network->get(request);
    QObject::connect(reply, &QNetworkReply::finished, &MAIN, [reply, network, quiet]() {
        reply->deleteLater();
        network->deleteLater();
        const QJsonObject feed = reply->error() == QNetworkReply::NoError
                                       ? QJsonDocument::fromJson(reply->read(64 * 1024)).object()
                                       : QJsonObject();
#if defined(Q_OS_LINUX) || defined(Q_OS_MAC)
#ifdef Q_OS_MAC
        const QJsonObject latest = feed.value(QStringLiteral("mac")).toObject();
#else
        const QJsonObject latest = feed.value(QStringLiteral("linux")).toObject();
#endif
        const auto mine = installedLinuxBuild();
        const QString build = validLinuxRelease(latest) && !mine.isEmpty()
                                  ? linuxBuild(latest.value(QStringLiteral("build")).toString()) : QString();
#else
        const QJsonObject latest = feed;
        const QString build = latest.value(QStringLiteral("build")).toString();
        const auto mine = ProblemReport::buildName();
#endif
        if (build.isEmpty()) {
            LOG_WARNING() << "update check: no answer" << reply->error();
            if (!quiet)
                MAIN.showStatusMessage(QObject::tr("Couldn't check for updates just now. Try again later."));
            return;
        }
        saveSettings({{QStringLiteral("latest"), latest}});
#if defined(Q_OS_LINUX) || defined(Q_OS_MAC)
        // A good answer replaces what an earlier one said; offline or a bad answer keeps it.
        clearLinuxNotice();
#endif
        if (isNewer(build, mine)) {
#if defined(Q_OS_LINUX) || defined(Q_OS_MAC)
            // "Don't show again" silences the daily check; asking from the Help menu still shows it.
            if (quiet && readSettings().value(QStringLiteral("dismissed_build")).toString() == build)
                return;
#endif
            LOG_INFO() << "update check: a newer build is ready" << build.left(20);
            showReady(latest);
        } else if (!quiet) {
            MAIN.showStatusMessage(QObject::tr("You have the newest letitedit."));
        }
    });
}

void addMenuItems(QWidget *window, QMenu *help)
{
    auto check = new QAction(QObject::tr("Check for updates"), window);
    check->setObjectName(QStringLiteral("actionCheckUpdates"));
    QObject::connect(check, &QAction::triggered, window, []() {
#if defined(Q_OS_LINUX) || defined(Q_OS_MAC)
        if (g_checkAction->data().isValid())
            showLinuxDetails();
#else
        if (!g_readyUrl.isEmpty())
            Util::openUrl(QUrl(g_readyUrl));
#endif
        else
            checkNow(false);
    });
    help->addAction(check);
    g_checkAction = check;
    auto daily = new QAction(QObject::tr("Check for updates automatically"), window);
    daily->setObjectName(QStringLiteral("actionCheckUpdatesAutomatically"));
    daily->setCheckable(true);
    daily->setChecked(automatic());
    daily->setToolTip(QObject::tr("Once a day, letitedit looks up whether a newer version is ready and says so. It never "
                                  "downloads or installs anything by itself."));
    QObject::connect(daily, &QAction::toggled, window, [](bool on) { saveSettings({{QStringLiteral("automatic"), on}}); });
    help->addAction(daily);
    g_automaticAction = daily;
}

static void checkIfDue()
{
    if (!automatic() || updateUrl().isEmpty())
        return;
    const QDateTime last = QDateTime::fromString(readSettings().value(QStringLiteral("last_check")).toString(), Qt::ISODate);
    if (last.isValid() && last.msecsTo(QDateTime::currentDateTimeUtc()) < kDayMs && last <= QDateTime::currentDateTimeUtc())
        return;
    checkNow(true);
}

void startDaily(QWidget *window)
{
    int delay = 30000;
    if (qEnvironmentVariableIsSet("LETITEDIT_QA") && qEnvironmentVariableIsSet("LETITEDIT_QA_UPDATE_DELAY_MS"))
        delay = qEnvironmentVariableIntValue("LETITEDIT_QA_UPDATE_DELAY_MS");
    QTimer::singleShot(delay, window, []() { checkIfDue(); });
    auto hourly = new QTimer(window);
    hourly->setInterval(3600 * 1000);
    QObject::connect(hourly, &QTimer::timeout, window, []() { checkIfDue(); });
    hourly->start();
}

} // namespace UpdateCheck
