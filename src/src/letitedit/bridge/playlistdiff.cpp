/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * #78: the smallest change between two MLT playlists (playlistdiff.h).
 */
#include "playlistdiff.h"

#include <QLocale>
#include <QRegularExpression>
#include <QXmlStreamReader>

#include <algorithm>
#include <cctype>
#include <cmath>
#include <vector>

namespace PlaylistDiff {

const QStringList &labelNames()
{
    static const QStringList names{QStringLiteral("letitedit_ai:id"),
                                   QStringLiteral("shotcut:caption")};
    return names;
}

// ---------------------------------------------------------------------------------------------------- MLT's times

namespace {

// strtol / strtod as MLT calls them: the leading number, the rest ignored; the C locale (an XML project's numbers)
long leadingInteger(const QByteArray &s, int base = 10)
{
    int i = 0;
    while (i < s.size() && (s[i] == ' ' || s[i] == '\t'))
        ++i;
    int j = i;
    if (j < s.size() && (s[j] == '+' || s[j] == '-'))
        ++j;
    while (j < s.size() && (std::isdigit(uchar(s[j])) || (base == 16 && std::isxdigit(uchar(s[j])))))
        ++j;
    bool ok = false;
    const long value = s.mid(i, j - i).toLong(&ok, base);
    return ok ? value : 0;
}

double leadingDouble(const QByteArray &s)
{
    int i = 0;
    while (i < s.size() && (s[i] == ' ' || s[i] == '\t'))
        ++i;
    int j = i;
    if (j < s.size() && (s[j] == '+' || s[j] == '-'))
        ++j;
    while (j < s.size() && std::isdigit(uchar(s[j])))
        ++j;
    if (j < s.size() && s[j] == '.') {
        ++j;
        while (j < s.size() && std::isdigit(uchar(s[j])))
            ++j;
    }
    if (j < s.size() && (s[j] == 'e' || s[j] == 'E')) {
        int k = j + 1;
        if (k < s.size() && (s[k] == '+' || s[k] == '-'))
            ++k;
        if (k < s.size() && std::isdigit(uchar(s[k]))) {
            while (k < s.size() && std::isdigit(uchar(s[k])))
                ++k;
            j = k;
        }
    }
    bool ok = false;
    const double value = QLocale::c().toDouble(QString::fromLatin1(s.mid(i, j - i)), &ok);
    return ok ? value : 0.0;
}

} // namespace

int framesOf(const QString &value, double fps)
{
    const QByteArray s = value.toLatin1();
    if (s.isEmpty())
        return 0;
    if (s.startsWith('#'))
        return 0; // a colour, not a time
    if (s.startsWith("0x"))
        return int(leadingInteger(s.mid(2), 16));
    if (fps > 0 && s.contains(':')) {
        if (s.contains('.') || s.contains(',')) {
            // time_clock_to_frames
            QByteArray rest = s;
            int hours = 0, minutes = 0;
            const int last = rest.lastIndexOf(':');
            // the seconds in the document's LC_NUMERIC, as MLT reads them: a decimal comma too
            QByteArray secondsText = rest.mid(last + 1);
            secondsText.replace(',', '.');
            const double seconds = leadingDouble(secondsText);
            rest.truncate(last);
            const int previous = rest.lastIndexOf(':');
            if (previous >= 0) {
                minutes = int(leadingInteger(rest.mid(previous + 1)));
                rest.truncate(previous);
                hours = int(leadingInteger(rest));
            } else {
                minutes = int(leadingInteger(rest));
            }
            return int(std::floor(fps * hours * 3600) + std::floor(fps * minutes * 60)
                       + std::lrint(fps * seconds));
        }
        // time_code_to_frames
        QByteArray rest = s;
        int hours = 0, minutes = 0, seconds = 0, frames = 0;
        int pos = rest.lastIndexOf(';');
        if (pos < 0)
            pos = rest.lastIndexOf(':');
        frames = int(leadingInteger(rest.mid(pos + 1)));
        rest.truncate(pos);
        pos = rest.lastIndexOf(':');
        if (pos >= 0) {
            seconds = int(leadingInteger(rest.mid(pos + 1)));
            rest.truncate(pos);
            pos = rest.lastIndexOf(':');
            if (pos >= 0) {
                minutes = int(leadingInteger(rest.mid(pos + 1)));
                rest.truncate(pos);
                hours = int(leadingInteger(rest));
            } else {
                minutes = int(leadingInteger(rest));
            }
        } else {
            seconds = int(leadingInteger(rest));
        }
        return int(std::floor(fps * hours * 3600) + std::floor(fps * minutes * 60)
                   + std::ceil(fps * seconds) + frames);
    }
    return int(leadingInteger(s));
}

// ---------------------------------------------------------------------------------------------------- reading

QString Document::Node::attribute(const QString &name) const
{
    for (const auto &a : attributes)
        if (a.first == name)
            return a.second;
    return QString();
}

Document::Document(const QString &xml)
    : m_text(xml)
{
    QXmlStreamReader reader(xml);
    QList<int> stack;
    while (!reader.atEnd()) {
        const auto token = reader.readNext();
        if (token == QXmlStreamReader::StartElement) {
            Node node;
            node.tag = reader.name().toString();
            // The offset before readNext() is not the '<': a text token before
            // it has already read the '<'. The offset after the start tag is
            // exact, and a start tag holds no other '<'.
            node.begin = xml.lastIndexOf(QLatin1Char('<'), reader.characterOffset() - 1);
            for (const auto &a : reader.attributes())
                node.attributes.append({a.qualifiedName().toString(), a.value().toString()});
            const auto ref = node.attribute(QStringLiteral("producer"));
            if (!stack.isEmpty() && !ref.isEmpty())
                ++m_uses[ref];
            node.parent = stack.isEmpty() ? -1 : stack.last();
            const int index = m_nodes.size();
            const bool property = node.tag == QLatin1String("property");
            m_nodes.append(node);
            if (node.parent >= 0)
                m_nodes[node.parent].children.append(index);
            else if (m_root < 0)
                m_root = index;
            if (property) {
                m_nodes[index].text = reader.readElementText(QXmlStreamReader::IncludeChildElements);
                m_nodes[index].end = reader.characterOffset();
            } else {
                stack.append(index);
            }
        } else if (token == QXmlStreamReader::EndElement && !stack.isEmpty()) {
            m_nodes[stack.takeLast()].end = reader.characterOffset();
        }
    }
    if (reader.hasError()) {
        m_error = QStringLiteral("XML: ") + reader.errorString();
        return;
    }
    if (m_root < 0 || m_nodes[m_root].tag != QLatin1String("mlt")) {
        m_error = QStringLiteral("not an MLT document");
        return;
    }
    m_top = m_nodes[m_root].children;
    for (int index : std::as_const(m_top)) {
        const QString id = m_nodes[index].attribute(QStringLiteral("id"));
        if (!id.isEmpty() && !m_byId.contains(id))
            m_byId.insert(id, index);
    }
}

QString Document::rootId() const
{
    return m_root >= 0 ? m_nodes[m_root].attribute(QStringLiteral("producer")) : QString();
}

QString Document::property(int node, const QString &name) const
{
    for (int child : m_nodes[node].children)
        if (m_nodes[child].tag == QLatin1String("property")
            && m_nodes[child].attribute(QStringLiteral("name")) == name)
            return m_nodes[child].text;
    return QString();
}

int Document::mainTractor() const
{
    int last = -1;
    for (int index : m_top) {
        if (m_nodes[index].tag != QLatin1String("tractor"))
            continue;
        if (property(index, QStringLiteral("shotcut")) == QLatin1String("1"))
            return index;
        last = index;
    }
    const int root = m_byId.value(rootId(), -1);
    if (root >= 0 && m_nodes[root].tag == QLatin1String("tractor"))
        return root;
    return last;
}

QString Document::trackPlaylist(int mltIndex) const
{
    const int tractor = mainTractor();
    if (tractor < 0)
        return QString();
    QList<int> tracks;
    for (int child : m_nodes[tractor].children) {
        if (m_nodes[child].tag == QLatin1String("track"))
            tracks << child;
        else if (m_nodes[child].tag == QLatin1String("multitrack"))
            for (int inner : m_nodes[child].children)
                if (m_nodes[inner].tag == QLatin1String("track"))
                    tracks << inner;
    }
    if (mltIndex < 0 || mltIndex >= tracks.size())
        return QString();
    return m_nodes[tracks.at(mltIndex)].attribute(QStringLiteral("producer"));
}

QString Document::playlistName(const QString &playlistId) const
{
    const int index = m_byId.value(playlistId, -1);
    return index >= 0 ? property(index, QStringLiteral("shotcut:name")) : QString();
}

QList<int> Document::entryNodes(int playlist) const
{
    QList<int> out;
    for (int child : m_nodes[playlist].children)
        if (m_nodes[child].tag == QLatin1String("entry")
            || m_nodes[child].tag == QLatin1String("blank"))
            out << child;
    return out;
}

namespace {
// Facts the decoders and meters write
// while playing are ignored in both signatures and revisions. meta.fx_cut controls compositing.
bool notAnEdit(const QString &name)
{
    static const QRegularExpression notEdit(QStringLiteral(
        R"RX(^(?:meta\..*|in_loudness|out_gain|reset_count|\d+\[\d+\]|creation_time|xml)$)RX"));
    return name != QLatin1String("meta.fx_cut") && notEdit.match(name).hasMatch();
}

// What every save writes on the project itself (MltController::saveXML), so a project's first autosave isn't an edit.
bool writtenBySaving(const QString &name)
{
    return name == QLatin1String("shotcut:processingMode")
           || name == QLatin1String("shotcut:projectAudioChannels")
           || name == QLatin1String("shotcut:projectFolder");
}

// A colour clip's colour is read from a project as a path in its folder ("C:/Videos/red"); the engine writes it as
// "red" once the clip is first drawn (producer_colour.c).
void sameColourWhenDrawn(QList<QPair<QString, QString>> &properties)
{
    bool colour = false;
    for (const auto &p : std::as_const(properties))
        colour = colour
                 || (p.first == QLatin1String("mlt_service")
                     && (p.second == QLatin1String("color") || p.second == QLatin1String("colour")));
    if (!colour)
        return;
    for (auto &p : properties)
        if (p.first == QLatin1String("resource"))
            p.second = p.second.mid(p.second.lastIndexOf(QLatin1Char('/')) + 1);
}

// XML cannot contain NUL. Frame both fields so quotes, newlines and even a
// property-looking line in a title remain part of that single value.
void appendPair(QByteArray &out, const QPair<QString, QString> &pair)
{
    out += '\0';
    out += pair.first.toUtf8();
    out += '\0';
    out += pair.second.toUtf8();
    out += '\0';
}

QString normalizedLength(const QString &value, double fps)
{
    const int frames = framesOf(value, fps);
    return frames > 0 ? QString::number(frames) : value;
}
} // namespace

// The project as an edit, for the revision: element by element, attributes and properties sorted, ids numbered in
// order of appearance, and the properties that aren't edits left out (T221). Playing the video writes facts and
// measurements into the project: the decoders' meta.* (filled in as media is first read), the Loudness filter's
// read-only in_loudness, out_gain and reset_count, and LADSPA/LV2 output ports ("3[0]": a limiter's gain reduction).
// A playback copy swapped in or out re-creates every clip: new ids, its length written as a time instead of frames,
// properties in another order, and the decoder's creation_time and the "xml" marker. Counted, any edit made while
// the video played or a copy went in was refused as a clash. So was an AI change around a new project's first
// autosave, which writes three settings and the "Shotcut version" title (#263).
QByteArray revisionText(const QString &xml, double fps)
{
    struct Element
    {
        QByteArray head, body;
        QList<QPair<QString, QString>> properties;
        QString tag;
    };
    QHash<QString, QString> ids;
    const auto id = [&ids](const QString &value) {
        auto it = ids.find(value);
        if (it == ids.end())
            it = ids.insert(value, QStringLiteral("#%1").arg(ids.size()));
        return it.value();
    };
    QByteArray out;
    QList<Element> stack;
    QXmlStreamReader reader(xml);
    while (!reader.atEnd()) {
        const auto token = reader.readNext();
        if (token == QXmlStreamReader::StartElement && reader.name() == QLatin1String("property")) {
            const QString name = reader.attributes().value(QLatin1String("name")).toString();
            const QString value = reader.readElementText(QXmlStreamReader::IncludeChildElements);
            const bool clipLength = name == QLatin1String("length") && !stack.isEmpty()
                                    && (stack.last().tag == QLatin1String("chain")
                                        || stack.last().tag == QLatin1String("producer"));
            if (!stack.isEmpty() && !notAnEdit(name) && !writtenBySaving(name))
                stack.last().properties.append(
                    {name, clipLength ? normalizedLength(value, fps) : value});
        } else if (token == QXmlStreamReader::StartElement) {
            Element e;
            e.tag = reader.name().toString();
            QList<QPair<QString, QString>> attributes;
            for (const auto &a : reader.attributes()) {
                const QString key = a.qualifiedName().toString();
                if (key == QLatin1String("title") && e.tag == QLatin1String("mlt"))
                    continue; // the version that saved it
                attributes.append({key,
                                   key == QLatin1String("id") || key == QLatin1String("producer")
                                       ? id(a.value().toString())
                                       : a.value().toString()});
            }
            std::sort(attributes.begin(), attributes.end());
            e.head = QByteArray("<") + e.tag.toUtf8();
            for (const auto &a : std::as_const(attributes))
                appendPair(e.head, a);
            e.head += QByteArray(">\n");
            stack.append(e);
        } else if (token == QXmlStreamReader::EndElement && !stack.isEmpty()) {
            Element e = stack.takeLast();
            sameColourWhenDrawn(e.properties);
            std::sort(e.properties.begin(), e.properties.end());
            QByteArray text = e.head;
            for (const auto &p : std::as_const(e.properties))
                appendPair(text, p);
            text += e.body + QByteArray("</") + e.tag.toUtf8() + QByteArray(">\n");
            (stack.isEmpty() ? out : stack.last().body) += text;
        }
    }
    if (reader.hasError()) // never seen; the plain text still tells edits apart
        return xml.toUtf8();
    return out;
}

// The element as an edit (like revisionText): attributes and properties sorted, ids numbered in order of appearance,
// what isn't an edit left out, the elements it names (a transition's clips) after it. clip: the element an entry
// plays, whose labels are kept apart.
void Document::canonical(int index,
                         QByteArray &out,
                         QHash<QString, QString> &ids,
                         QSet<int> &seen,
                         bool clip,
                         double fps) const
{
    const Node &node = m_nodes[index];
    const auto id = [&ids](const QString &value) {
        auto it = ids.find(value);
        if (it == ids.end())
            it = ids.insert(value, QStringLiteral("#%1").arg(ids.size()));
        return it.value();
    };
    QList<QPair<QString, QString>> attributes;
    QStringList named;
    for (const auto &a : node.attributes) {
        if (a.first == QLatin1String("producer"))
            named << a.second;
        attributes.append({a.first,
                           a.first == QLatin1String("id") || a.first == QLatin1String("producer")
                               ? id(a.second)
                               : a.second});
    }
    std::sort(attributes.begin(), attributes.end());
    out += '<' + node.tag.toUtf8();
    for (const auto &a : std::as_const(attributes))
        appendPair(out, a);
    out += ">\n";
    const bool producer = node.tag == QLatin1String("chain")
                          || node.tag == QLatin1String("producer");
    QList<QPair<QString, QString>> properties;
    for (int child : node.children) {
        const Node &c = m_nodes[child];
        if (c.tag != QLatin1String("property"))
            continue;
        const QString name = c.attribute(QStringLiteral("name"));
        if (notAnEdit(name) || (clip && labelNames().contains(name)))
            continue;
        const bool length = producer && name == QLatin1String("length");
        properties.append({name, length ? normalizedLength(c.text, fps) : c.text});
    }
    sameColourWhenDrawn(properties);
    std::sort(properties.begin(), properties.end());
    for (const auto &p : std::as_const(properties))
        appendPair(out, p);
    for (int child : node.children)
        if (m_nodes[child].tag != QLatin1String("property"))
            canonical(child, out, ids, seen, false, fps);
    out += "</" + node.tag.toUtf8() + ">\n";
    for (const QString &name : std::as_const(named)) {
        const int target = m_byId.value(name, -1);
        if (target >= 0 && !seen.contains(target)) {
            seen.insert(target);
            canonical(target, out, ids, seen, false, fps);
        }
    }
}

Playlist Document::playlist(const QString &playlistId, double fps) const
{
    Playlist out;
    if (!isValid()) {
        out.error = m_error;
        return out;
    }
    const int playlist = m_byId.value(playlistId, -1);
    if (playlist < 0 || m_nodes[playlist].tag != QLatin1String("playlist")) {
        out.error = QStringLiteral("no playlist %1").arg(playlistId);
        return out;
    }
    if (m_uses.value(playlistId) > 1) {
        out.error = QStringLiteral("the playlist itself is shared");
        return out;
    }
    for (int index : m_nodes[playlist].children) {
        const Node &node = m_nodes[index];
        if (node.tag == QLatin1String("property") || node.tag == QLatin1String("filter"))
            continue;
        if (node.tag != QLatin1String("entry") && node.tag != QLatin1String("blank")) {
            out.error = QStringLiteral("unsupported playlist child: %1").arg(node.tag);
            return out;
        }
        const auto repeat = node.attribute(QStringLiteral("repeat"));
        if (!repeat.isEmpty() && repeat.toInt() != 1) {
            out.error = QStringLiteral("a repeated playlist entry");
            return out;
        }
        Entry e;
        if (node.tag == QLatin1String("blank")) {
            e.blank = true;
            e.out = framesOf(node.attribute(QStringLiteral("length")), fps) - 1;
            if (e.out < 0) {
                out.error = QStringLiteral("a gap with no length");
                return out;
            }
            out.entries << e;
            continue;
        }
        const int target = m_byId.value(node.attribute(QStringLiteral("producer")), -1);
        if (target < 0) {
            out.error = QStringLiteral("an entry names no element");
            return out;
        }
        const Node &clip = m_nodes[target];
        const QString in = node.attribute(QStringLiteral("in")),
                      outPoint = node.attribute(QStringLiteral("out"));
        if (in.isEmpty() || outPoint.isEmpty()) {
            out.error = QStringLiteral("an entry without in and out");
            return out;
        }
        e.in = framesOf(in, fps);
        e.out = framesOf(outPoint, fps);
        e.sharedSource = m_uses.value(node.attribute(QStringLiteral("producer"))) > 1;
        e.transition = clip.tag == QLatin1String("tractor")
                       || clip.tag == QLatin1String("multitrack")
                       || clip.tag == QLatin1String("playlist");
        const QString length = property(target, QStringLiteral("length"));
        e.sourceLength = length.isEmpty() ? -1 : framesOf(length, fps);
        for (const QString &name : labelNames()) {
            const QString value = property(target, name);
            if (!value.isEmpty())
                e.labels.insert(name, value);
        }
        QHash<QString, QString> ids;
        QSet<int> seen{target};
        // the entry itself without its in and out (kept apart), then what it plays
        Node entry = node;
        entry.attributes.erase(std::remove_if(entry.attributes.begin(),
                                              entry.attributes.end(),
                                              [](const auto &a) {
                                                  return a.first == QLatin1String("in")
                                                         || a.first == QLatin1String("out");
                                              }),
                               entry.attributes.end());
        QByteArray signature;
        {
            // canonical() works on stored nodes: the entry copy is written by hand, its children as stored
            QList<QPair<QString, QString>> attributes;
            for (const auto &a : std::as_const(entry.attributes))
                attributes.append(
                    {a.first,
                     a.first == QLatin1String("producer") ? QStringLiteral("#0") : a.second});
            ids.insert(node.attribute(QStringLiteral("producer")), QStringLiteral("#0"));
            std::sort(attributes.begin(), attributes.end());
            signature += "<entry";
            for (const auto &a : std::as_const(attributes))
                appendPair(signature, a);
            signature += ">\n";
            QList<QPair<QString, QString>> properties;
            for (int child : node.children) {
                const Node &c = m_nodes[child];
                if (c.tag == QLatin1String("property")) {
                    const QString name = c.attribute(QStringLiteral("name"));
                    if (!notAnEdit(name))
                        properties.append({name, c.text});
                }
            }
            std::sort(properties.begin(), properties.end());
            for (const auto &p : std::as_const(properties))
                appendPair(signature, p);
            for (int child : node.children)
                if (m_nodes[child].tag != QLatin1String("property"))
                    canonical(child, signature, ids, seen, false, fps);
            signature += "</entry>\n";
        }
        canonical(target, signature, ids, seen, true, fps);
        e.signature = signature;
        out.entries << e;
    }
    return out;
}

QString Document::raw(int node) const
{
    const Node &n = m_nodes[node];
    if (n.begin < 0 || n.end <= n.begin || n.end > m_text.size())
        return QString();
    const QString text = m_text.mid(n.begin, n.end - n.begin);
    if (!text.startsWith(QLatin1Char('<') + n.tag))
        return QString();
    return text;
}

// The top-level elements an element names, and those they name.
void Document::needs(int node, QSet<int> &top) const
{
    const Node &n = m_nodes[node];
    const QString name = n.attribute(QStringLiteral("producer"));
    if (!name.isEmpty()) {
        const int target = m_byId.value(name, -1);
        if (target >= 0 && !top.contains(target)) {
            top.insert(target);
            needs(target, top);
        }
    }
    for (int child : n.children)
        needs(child, top);
}

QString Document::subset(const QString &playlistId,
                         const QList<int> &entries,
                         const QString &rootId) const
{
    if (!isValid() || m_byId.contains(rootId))
        return QString();
    const int playlist = m_byId.value(playlistId, -1);
    if (playlist < 0)
        return QString();
    const QList<int> nodes = entryNodes(playlist);
    QSet<int> top;
    QString body;
    for (int index : entries) {
        if (index < 0 || index >= nodes.size())
            return QString();
        needs(nodes.at(index), top);
        const QString text = raw(nodes.at(index));
        if (text.isEmpty())
            return QString();
        body += text + QLatin1Char('\n');
    }
    QString out = QStringLiteral("<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<mlt");
    for (const auto &a : m_nodes[m_root].attributes)
        if (a.first != QLatin1String("producer"))
            out += QLatin1Char(' ') + a.first + QStringLiteral("=\"") + a.second.toHtmlEscaped()
                   + QLatin1Char('"');
    out += QStringLiteral(" producer=\"") + rootId + QStringLiteral("\">\n");
    for (int index : m_top) {
        if (m_nodes[index].tag != QLatin1String("profile") && !top.contains(index))
            continue;
        const QString text = raw(index);
        if (text.isEmpty())
            return QString();
        out += text + QLatin1Char('\n');
    }
    out += QStringLiteral("<playlist id=\"") + rootId + QStringLiteral("\">\n") + body
           + QStringLiteral("</playlist>\n</mlt>\n");
    return out;
}

// ---------------------------------------------------------------------------------------------------- comparing

QList<QPair<int, int>> commonSubsequence(const QList<int> &a,
                                         const QList<int> &b,
                                         qint64 maxCells,
                                         bool *tooBig)
{
    if (tooBig)
        *tooBig = false;
    QList<QPair<int, int>> out;
    const int n = a.size(), m = b.size();
    int prefix = 0;
    while (prefix < n && prefix < m && a[prefix] == b[prefix]) {
        out.append({prefix, prefix});
        ++prefix;
    }
    int suffix = 0;
    while (suffix < n - prefix && suffix < m - prefix && a[n - 1 - suffix] == b[m - 1 - suffix])
        ++suffix;
    const int rows = n - prefix - suffix, cols = m - prefix - suffix;
    if (rows > 0 && cols > 0) {
        if (qint64(rows) * qint64(cols) > maxCells) {
            if (tooBig)
                *tooBig = true;
        } else {
            // lengths of the longest common subsequence of a[i..] and b[j..]
            std::vector<int> table(size_t(rows + 1) * size_t(cols + 1), 0);
            const auto at = [&table, cols](int i, int j) -> int & {
                return table[size_t(i) * size_t(cols + 1) + j];
            };
            for (int i = rows - 1; i >= 0; --i)
                for (int j = cols - 1; j >= 0; --j)
                    at(i, j) = a[prefix + i] == b[prefix + j]
                                   ? at(i + 1, j + 1) + 1
                                   : std::max(at(i + 1, j), at(i, j + 1));
            int i = 0, j = 0;
            while (i < rows && j < cols) {
                if (a[prefix + i] == b[prefix + j]) {
                    out.append({prefix + i, prefix + j});
                    ++i;
                    ++j;
                } else if (at(i + 1, j) >= at(i, j + 1)) {
                    ++i;
                } else {
                    ++j;
                }
            }
        }
    }
    for (int k = suffix; k > 0; --k)
        out.append({n - k, m - k});
    return out;
}

namespace {

class Keys
{
    QHash<QByteArray, int> m_ids;

public:
    int operator()(const QByteArray &key)
    {
        auto it = m_ids.find(key);
        if (it == m_ids.end())
            it = m_ids.insert(key, m_ids.size());
        return it.value();
    }
};

QByteArray fullKey(const Entry &e)
{
    if (e.blank)
        return QByteArray("\x01gap:") + QByteArray::number(e.length());
    return e.signature + '\n' + QByteArray::number(e.in) + ':' + QByteArray::number(e.out);
}

QByteArray sourceKey(const Entry &e)
{
    return e.blank ? QByteArray("\x01gap") : e.signature;
}

QMap<QString, QString> labelChange(const Entry &from, const Entry &to)
{
    QMap<QString, QString> change;
    for (const QString &name : labelNames()) {
        const QString was = from.labels.value(name), now = to.labels.value(name);
        if (was != now)
            change.insert(name, now);
    }
    return change;
}

// A clip shown with other in and out points: the source must have the new frames.
bool canTrim(const Entry &from, const Entry &to)
{
    if (from.transition || to.transition || to.in < 0 || to.out < to.in)
        return false;
    return from.sourceLength > 0 && from.sourceLength == to.sourceLength
           && to.out < from.sourceLength;
}

} // namespace

Plan diff(const Playlist &base, const Playlist &after, const Limits &limits)
{
    Plan plan;
    if (!base.ok()) {
        plan.reason = QStringLiteral("the track as it is: ") + base.error;
        return plan;
    }
    if (!after.ok()) {
        plan.reason = QStringLiteral("the AI's track: ") + after.error;
        return plan;
    }
    // Two independent cuts may have identical media and bounds. If an ID
    // uniquely survives, match its own cut rather than relabelling a twin.
    const auto uniqueIds = [](const Playlist &list) {
        QSet<QString> seen, duplicates;
        for (const auto &e : list.entries) {
            const auto id = e.labels.value(QStringLiteral("letitedit_ai:id"));
            if (!id.isEmpty()) {
                if (seen.contains(id))
                    duplicates.insert(id);
                seen.insert(id);
            }
        }
        return seen.subtract(duplicates);
    };
    const QSet<QString> surviving = uniqueIds(base).intersect(uniqueIds(after));
    Keys keys;
    const auto key = [&](const Entry &e, bool exact) {
        QByteArray data = exact ? fullKey(e) : sourceKey(e);
        const auto id = e.labels.value(QStringLiteral("letitedit_ai:id"));
        if (surviving.contains(id))
            data += '\0' + id.toUtf8();
        return keys(data);
    };
    QList<int> a, b;
    for (const auto &e : base.entries)
        a << key(e, true);
    for (const auto &e : after.entries)
        b << key(e, true);
    bool tooBig = false;
    const auto matches = commonSubsequence(a, b, limits.cells, &tooBig);
    if (tooBig) {
        plan.reason = QStringLiteral("too many entries changed to compare");
        return plan;
    }
    // the playlist as runs: a matched entry, or a hunk of unmatched base and AI entries between matches
    struct Segment
    {
        bool match;
        int b0, b1, a0, a1; // a match: b0 and a0
    };
    QList<Segment> segments;
    int i = 0, j = 0;
    for (const auto &m : matches) {
        if (m.first > i || m.second > j)
            segments.append({false, i, m.first, j, m.second});
        segments.append({true, m.first, m.first + 1, m.second, m.second + 1});
        i = m.first + 1;
        j = m.second + 1;
    }
    if (i < base.entries.size() || j < after.entries.size())
        segments.append({false, i, int(base.entries.size()), j, int(after.entries.size())});

    const auto transitionNear = [](const QList<Entry> &list, int from, int to) {
        for (int k = std::max(0, from - 1); k <= std::min(int(list.size()) - 1, to); ++k)
            if (list.at(k).transition)
                return true;
        return false;
    };
    QList<Op> ops;
    const auto relabel = [&](int index, const QMap<QString, QString> &change) {
        Op op;
        op.kind = Op::Labels;
        op.index = index;
        op.labels = change;
        ops << op;
        ++plan.labelled;
    };
    // a clip's labels are its element's: one that plays an element another entry plays too (a split clip) is put in
    // again from the AI's track with its own, so the other entry keeps its labels
    const auto replace = [&](int index, int afterIndex) {
        const Entry &e = after.entries.at(afterIndex);
        Op out;
        out.kind = Op::Remove;
        out.index = index;
        out.count = 1;
        Op in;
        in.kind = Op::Insert;
        in.index = index;
        in.items << InsertItem{afterIndex, false, e.in, e.out};
        ops << out << in;
        plan.parse << afterIndex;
        ++plan.removed;
        ++plan.inserted;
    };
    // last to first: a run's ops never move the entries before it, so base indexes stay right
    for (int s = segments.size() - 1; s >= 0; --s) {
        const Segment &seg = segments.at(s);
        if (seg.match) {
            const Entry &from = base.entries.at(seg.b0), &to = after.entries.at(seg.a0);
            if (!from.blank) {
                const auto change = labelChange(from, to);
                if (change.isEmpty())
                    continue;
                if (from.transition) {
                    plan.reason = QStringLiteral("a transition's labels changed");
                    return plan;
                }
                if (from.sharedSource) {
                    if (transitionNear(base.entries, seg.b0, seg.b1)
                        || transitionNear(after.entries, seg.a0, seg.a1)) {
                        plan.reason = QStringLiteral("a change next to a transition");
                        return plan;
                    }
                    replace(seg.b0, seg.a0);
                } else {
                    relabel(seg.b0, change);
                }
            }
            continue;
        }
        if (transitionNear(base.entries, seg.b0, seg.b1)
            || transitionNear(after.entries, seg.a0, seg.a1)) {
            plan.reason = QStringLiteral("a change next to a transition");
            return plan;
        }
        // in the hunk: the same clip or gap again with other points is a trim or a new length
        QList<int> ha, hb;
        for (int k = seg.b0; k < seg.b1; ++k)
            ha << key(base.entries.at(k), false);
        for (int k = seg.a0; k < seg.a1; ++k)
            hb << key(after.entries.at(k), false);
        bool hunkTooBig = false;
        QList<QPair<int, int>> pairs;
        for (const auto &p : commonSubsequence(ha, hb, limits.cells, &hunkTooBig)) {
            const Entry &from = base.entries.at(seg.b0 + p.first),
                        &to = after.entries.at(seg.a0 + p.second);
            if (from.blank || canTrim(from, to))
                pairs << p;
        }
        int p = seg.b0;
        int x = 0, y = 0;
        const auto remove = [&](int count) {
            if (count <= 0)
                return;
            Op op;
            op.kind = Op::Remove;
            op.index = p;
            op.count = count;
            ops << op;
            plan.removed += count;
        };
        const auto insert = [&](int from, int to) {
            if (to <= from)
                return;
            Op op;
            op.kind = Op::Insert;
            op.index = p;
            for (int k = from; k < to; ++k) {
                const Entry &e = after.entries.at(seg.a0 + k);
                op.items << InsertItem{seg.a0 + k, e.blank, e.in, e.out};
                if (!e.blank)
                    plan.parse << seg.a0 + k;
            }
            ops << op;
            p += to - from;
            plan.inserted += to - from;
        };
        for (const auto &pair : std::as_const(pairs)) {
            remove(pair.first - x);
            insert(y, pair.second);
            const Entry &from = base.entries.at(seg.b0 + pair.first),
                        &to = after.entries.at(seg.a0 + pair.second);
            const auto change = from.blank ? QMap<QString, QString>() : labelChange(from, to);
            if (!change.isEmpty() && from.sharedSource) {
                replace(p, seg.a0 + pair.second);
            } else {
                if (from.in != to.in || from.out != to.out) {
                    Op op;
                    op.kind = from.blank ? Op::Blank : Op::Trim;
                    op.index = p;
                    op.in = to.in;
                    op.out = to.out;
                    ops << op;
                    (from.blank ? plan.resized : plan.trimmed) += 1;
                }
                if (!change.isEmpty())
                    relabel(p, change);
            }
            ++p;
            x = pair.first + 1;
            y = pair.second + 1;
        }
        remove(seg.b1 - seg.b0 - x);
        insert(y, seg.a1 - seg.a0);
    }
    std::sort(plan.parse.begin(), plan.parse.end());
    plan.ops = ops;
    plan.changed = plan.removed + plan.inserted + plan.trimmed + plan.resized;
    const int size = std::max(base.entries.size(), after.entries.size());
    const int allowed = std::max(limits.minimum, int(std::floor(limits.share * size)));
    if (plan.changed > allowed) {
        plan.reason
            = QStringLiteral(
                  "a rewrite: %1 changes on a track of %2 entries (in place takes up to %3)")
                  .arg(plan.changed)
                  .arg(size)
                  .arg(allowed);
        return plan;
    }
    plan.native = true;
    return plan;
}

QList<Entry> applied(const QList<Entry> &base, const QList<Op> &ops, const Playlist &after)
{
    QList<Entry> list = base;
    for (const Op &op : ops) {
        switch (op.kind) {
        case Op::Remove:
            list.remove(op.index, op.count);
            break;
        case Op::Insert:
            for (int k = 0; k < op.items.size(); ++k)
                list.insert(op.index + k, after.entries.at(op.items.at(k).afterIndex));
            break;
        case Op::Trim:
        case Op::Blank:
            list[op.index].in = op.in;
            list[op.index].out = op.out;
            break;
        case Op::Labels:
            for (auto it = op.labels.cbegin(); it != op.labels.cend(); ++it) {
                if (it.value().isEmpty())
                    list[op.index].labels.remove(it.key());
                else
                    list[op.index].labels.insert(it.key(), it.value());
            }
            break;
        }
    }
    return list;
}

bool sameEntries(const QList<Entry> &a, const QList<Entry> &b, QString *why)
{
    if (a.size() != b.size()) {
        if (why)
            *why = QStringLiteral("%1 entries, not %2").arg(a.size()).arg(b.size());
        return false;
    }
    for (int k = 0; k < a.size(); ++k) {
        const Entry &x = a.at(k), &y = b.at(k);
        if (x.blank != y.blank || x.in != y.in || x.out != y.out || x.sourceLength != y.sourceLength
            || (!x.blank && x.signature != y.signature) || x.labels != y.labels) {
            if (why)
                *why = QStringLiteral("entry %1 differs (%2-%3 vs %4-%5)")
                           .arg(k)
                           .arg(x.in)
                           .arg(x.out)
                           .arg(y.in)
                           .arg(y.out);
            return false;
        }
    }
    return true;
}

// ---------------------------------------------------------------------------------------------------- captions

QList<CueOp> cueOps(const QList<Cue> &now, const QList<Cue> &next, qint64 maxCells, bool *tooBig)
{
    Keys keys;
    QList<int> a, b;
    const auto key = [](const Cue &c) {
        return QByteArray::number(c.start) + ':' + QByteArray::number(c.end) + ':' + c.text;
    };
    for (const auto &c : now)
        a << keys(key(c));
    for (const auto &c : next)
        b << keys(key(c));
    bool big = false;
    auto matches = commonSubsequence(a, b, maxCells, &big);
    if (tooBig)
        *tooBig = big;
    matches.append({int(now.size()), int(next.size())}); // the end, as a match
    QList<CueOp> ops;
    // first to last, keeping count of the place in the changed list
    int i = 0, j = 0, p = 0;
    for (const auto &m : std::as_const(matches)) {
        const int removed = m.first - i, added = m.second - j;
        const int changed = std::min(removed,
                                     added); // a cue in the same place with new words or times
        for (int k = 0; k < changed; ++k) {
            CueOp op;
            op.kind = CueOp::Change;
            op.index = p + k;
            op.next = {j + k};
            ops << op;
        }
        p += changed;
        if (removed > changed) {
            CueOp op;
            op.kind = CueOp::Remove;
            op.index = p;
            op.count = removed - changed;
            ops << op;
        }
        if (added > changed) {
            CueOp op;
            op.kind = CueOp::Insert;
            op.index = p;
            for (int k = j + changed; k < m.second; ++k)
                op.next << k;
            ops << op;
            p += added - changed;
        }
        p += 1; // the matched cue
        i = m.first + 1;
        j = m.second + 1;
    }
    return ops;
}

QList<Cue> appliedCues(const QList<Cue> &now, const QList<CueOp> &ops, const QList<Cue> &next)
{
    QList<Cue> list = now;
    for (const auto &op : ops) {
        switch (op.kind) {
        case CueOp::Remove:
            list.remove(op.index, op.count);
            break;
        case CueOp::Insert:
            for (int k = 0; k < op.next.size(); ++k)
                list.insert(op.index + k, next.at(op.next.at(k)));
            break;
        case CueOp::Change:
            list[op.index] = next.at(op.next.first());
            break;
        }
    }
    return list;
}

} // namespace PlaylistDiff
