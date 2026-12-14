/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef CONNECTTEST_H
#define CONNECTTEST_H

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSet>
#include <QString>

namespace ConnectAi {

// The test asks for the word READY alone. Plain formatting around it still counts (**READY**, `READY`, a full stop or
// an exclamation mark, quotes); "NOT READY", "READY? No" or "ready" don't.
inline bool saidReady(QString text)
{
    static const QString around = QStringLiteral("*_`\"'.! \t\r\n");
    int start = 0;
    int end = text.size();
    while (start < end && around.contains(text.at(start)))
        ++start;
    while (end > start && around.contains(text.at(end - 1)))
        --end;
    return text.mid(start, end - start) == QLatin1String("READY");
}

// Codex `exec --json`: a letitedit_guide call on the letitedit server that completed without an error (a call that
// only started, or failed, isn't one), and READY as its last message.
inline void readCodexTest(const QByteArray &printed, bool *usedTool, bool *answered)
{
    *usedTool = *answered = false;
    for (const auto &line : printed.split('\n')) {
        const QJsonObject event = QJsonDocument::fromJson(line).object();
        if (event.value(QStringLiteral("type")).toString() != QLatin1String("item.completed"))
            continue;
        const QJsonObject item = event.value(QStringLiteral("item")).toObject();
        const QString type = item.value(QStringLiteral("type")).toString();
        if (type == QLatin1String("mcp_tool_call")) {
            const QJsonObject result = item.value(QStringLiteral("result")).toObject();
            const QJsonValue error = item.value(QStringLiteral("error"));
            const bool failed = (!error.isUndefined() && !error.isNull())
                                || item.value(QStringLiteral("status")).toString()
                                       == QLatin1String("failed")
                                || result.value(QStringLiteral("isError")).toBool()
                                || result.value(QStringLiteral("is_error")).toBool();
            const QString server
                = item.value(QStringLiteral("server")).toString(QStringLiteral("letitedit"));
            if (!failed && server == QLatin1String("letitedit")
                && item.value(QStringLiteral("tool")).toString() == QLatin1String("letitedit_guide"))
                *usedTool = true;
        } else if (type == QLatin1String("agent_message")) {
            *answered = saidReady(item.value(QStringLiteral("text")).toString());
        }
    }
}

// Claude Code's stream-json: the result of its mcp__letitedit__letitedit_guide call came back without an error, and
// the run's result, not an error, is READY.
inline void readClaudeTest(const QByteArray &printed, bool *usedTool, bool *answered)
{
    *usedTool = *answered = false;
    QSet<QString> calls;
    for (const auto &line : printed.split('\n')) {
        const QJsonObject event = QJsonDocument::fromJson(line).object();
        const QString type = event.value(QStringLiteral("type")).toString();
        if (type == QLatin1String("result")) {
            *answered = !event.value(QStringLiteral("is_error")).toBool()
                        && saidReady(event.value(QStringLiteral("result")).toString());
            continue;
        }
        const QJsonArray content = event.value(QStringLiteral("message"))
                                       .toObject()
                                       .value(QStringLiteral("content"))
                                       .toArray();
        for (const auto &value : content) {
            const QJsonObject part = value.toObject();
            const QString kind = part.value(QStringLiteral("type")).toString();
            if (type == QLatin1String("assistant") && kind == QLatin1String("tool_use")
                && part.value(QStringLiteral("name")).toString()
                       == QLatin1String("mcp__letitedit__letitedit_guide"))
                calls.insert(part.value(QStringLiteral("id")).toString());
            else if (type == QLatin1String("user") && kind == QLatin1String("tool_result")
                     && calls.contains(part.value(QStringLiteral("tool_use_id")).toString())
                     && !part.value(QStringLiteral("is_error")).toBool())
                *usedTool = true;
        }
    }
}

} // namespace ConnectAi

#endif // CONNECTTEST_H
