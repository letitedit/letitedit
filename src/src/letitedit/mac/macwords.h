/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * letitedit: the word for the person's computer. The editor's text says "this PC"; on a Mac it reads "this Mac" (and
 * "Windows and your PC" reads "macOS and your Mac"). macWords() makes the change; onThisComputer() makes it on a Mac
 * only, for text that isn't translated (QStringLiteral). On a Mac, main.cpp installs MacWordsTranslator last, so it is
 * asked first for every tr() and qsTr() text: it takes the person's language's text when there is one (else the text
 * as written) and changes the words. On Windows and Linux nothing here runs and every text is as written.
 * Header-only, so tests/test_mac_words.cpp runs macWords() and the translator on any system.
 */
#ifndef LETITEDIT_MACWORDS_H
#define LETITEDIT_MACWORDS_H

#include <QRegularExpression>
#include <QString>
#include <QTranslator>

#include <cstring>

namespace letitedit {

inline QString macWords(const QString &text)
{
    if (!text.contains(QLatin1String("PC")))
        return text;
    QString out = text;
    out.replace(QLatin1String("Windows and your PC"), QLatin1String("macOS and your Mac"));
    static const QRegularExpression pc(QStringLiteral("\\bPC\\b"));
    out.replace(pc, QStringLiteral("Mac"));
    return out;
}

// Text the person sees that isn't translated: on a Mac, in a Mac's words.
inline QString onThisComputer(const QString &text)
{
#ifdef Q_OS_MAC
    return macWords(text);
#else
    return text;
#endif
}

class MacWordsTranslator : public QTranslator
{
public:
    // language: the translator of the person's language (may hold nothing); asked before the words are changed.
    explicit MacWordsTranslator(const QTranslator *language = nullptr, QObject *parent = nullptr)
        : QTranslator(parent)
        , m_language(language)
    {}

    QString translate(const char *context,
                      const char *sourceText,
                      const char *disambiguation = nullptr,
                      int n = -1) const override
    {
        const QString translated
            = m_language ? m_language->translate(context, sourceText, disambiguation, n)
                         : QString();
        if (!translated.isEmpty())
            return macWords(translated);
        if (!sourceText || !std::strstr(sourceText, "PC"))
            return QString(); // nothing to change: the next translator, or the text as written
        const QString source = QString::fromUtf8(sourceText);
        const QString mac = macWords(source);
        return mac == source ? QString() : mac;
    }

    bool isEmpty() const override { return false; }

private:
    const QTranslator *m_language;
};

} // namespace letitedit

#endif // LETITEDIT_MACWORDS_H
