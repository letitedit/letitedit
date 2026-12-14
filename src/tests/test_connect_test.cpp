/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "letitedit/chat/connecttest.h"

#include <QtTest>

// #237: Connect Your AI's Test said "Last test passed" after a tool call that failed and an answer of NOT READY: a
// call that had only started counted as using the tools, and any answer containing READY as the answer.
class TestConnectTest : public QObject
{
    Q_OBJECT

private slots:
    void codexFailedCallAndNotReadyFail()
    {
        const QByteArray printed
            = "{\"type\":\"item.started\",\"item\":{\"type\":\"mcp_tool_call\",\"id\":\"tool-1\",\"server\":\"letitedit\","
              "\"tool\":\"letitedit_guide\",\"arguments\":{},\"status\":\"in_progress\"}}\n"
              "{\"type\":\"item.completed\",\"item\":{\"type\":\"mcp_tool_call\",\"id\":\"tool-1\",\"server\":\"letitedit\","
              "\"tool\":\"letitedit_guide\",\"arguments\":{},\"status\":\"failed\",\"error\":{\"message\":\"Tool "
              "unavailable\"}}}\n"
              "{\"type\":\"item.completed\",\"item\":{\"type\":\"agent_message\",\"text\":\"NOT READY\"}}\n"
              "{\"type\":\"turn.completed\",\"usage\":{\"input_tokens\":3,\"output_tokens\":2}}\n";
        bool used = true, answered = true;
        ConnectAi::readCodexTest(printed, &used, &answered);
        QVERIFY(!used);
        QVERIFY(!answered);
    }

    void codexGuideCallAndReadyPass()
    {
        const QByteArray printed
            = "{\"type\":\"item.completed\",\"item\":{\"type\":\"mcp_tool_call\",\"id\":\"t\",\"server\":\"letitedit\","
              "\"tool\":\"letitedit_guide\",\"status\":\"completed\",\"result\":{\"content\":[{\"type\":\"text\","
              "\"text\":\"guide\"}]}}}\n"
              "{\"type\":\"item.completed\",\"item\":{\"type\":\"agent_message\",\"text\":\"READY\\n\"}}\n";
        bool used = false, answered = false;
        ConnectAi::readCodexTest(printed, &used, &answered);
        QVERIFY(used);
        QVERIFY(answered);
        // another server's tool of the same name isn't the editor's
        QByteArray other = printed;
        other.replace("\"server\":\"letitedit\"", "\"server\":\"elsewhere\"");
        ConnectAi::readCodexTest(other, &used, &answered);
        QVERIFY(!used);
    }

    void claudeNeedsTheGuidesResultAndReadyAlone()
    {
        const QByteArray call = "{\"type\":\"assistant\",\"message\":{\"content\":[{\"type\":\"tool_use\",\"id\":\"u1\","
                                "\"name\":\"mcp__letitedit__letitedit_guide\",\"input\":{}}]}}\n";
        const QByteArray denied = "{\"type\":\"user\",\"message\":{\"content\":[{\"type\":\"tool_result\",\"tool_use_id\":"
                                  "\"u1\",\"is_error\":true,\"content\":\"permission denied\"}]}}\n";
        const QByteArray fine = "{\"type\":\"user\",\"message\":{\"content\":[{\"type\":\"tool_result\",\"tool_use_id\":"
                                "\"u1\",\"content\":\"guide\"}]}}\n";
        bool used = true, answered = true;
        ConnectAi::readClaudeTest(call + denied + "{\"type\":\"result\",\"is_error\":false,\"result\":\"NOT READY\"}\n",
                                  &used, &answered);
        QVERIFY(!used);
        QVERIFY(!answered);
        ConnectAi::readClaudeTest(call + fine + "{\"type\":\"result\",\"is_error\":false,\"result\":\"READY.\"}\n", &used,
                                  &answered);
        QVERIFY(used);
        QVERIFY(answered);
    }

    void readyWithPlainFormattingAroundIt()
    {
        // review B11: a model that dresses the word up still answered
        for (const char *said : {"READY", "READY.", "**READY**", "`READY`", " READY!\n", "*READY*.", "\"READY\""})
            QVERIFY2(ConnectAi::saidReady(QString::fromUtf8(said)), said);
        for (const char *said : {"NOT READY", "**NOT READY**", "READY? No.", "I am READY", "ready", "", "READY READY"})
            QVERIFY2(!ConnectAi::saidReady(QString::fromUtf8(said)), said);
    }
};

QTEST_GUILESS_MAIN(TestConnectTest)
#include "test_connect_test.moc"
