/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef LETITEDIT_PREVIEWPLAYER_H
#define LETITEDIT_PREVIEWPLAYER_H

// letitedit: the player behind the sound and clip previews (the music picker, stickers, New hook, a
// Look's preview).
// Off a Mac it is Qt's QMediaPlayer, unchanged. On a Mac, QMediaPlayer plays through AVPlayer, and
// AVPlayer makes
// macOS ask for the microphone as soon as it loads anything with sound (muted too, and whatever
// device it is told to
// play to) when the Mac's default output device also has inputs: a USB headset, an audio interface.
// On a Mac the
// previews play through the engine instead: its SDL sound output already plays to such a device
// through a private
// output-only copy of it (release/macos/patches), so nothing asks. The same calls, signals and
// states as QMediaPlayer,
// for the part of it the previews use. The engine's work runs on the preview's own thread, so the
// window never waits
// for a file to open or the sound device to start or stop.

#include <QMediaPlayer>

#ifndef Q_OS_MAC

using PreviewPlayer = QMediaPlayer;

#else

#include <QPointer>
#include <QUrl>

#include <functional>
#include <memory>

class QAudioOutput;
class QImage;
class QThread;
class QTimer;
class QVideoSink;

class PreviewPlayer : public QObject
{
    Q_OBJECT
public:
    explicit PreviewPlayer(QObject *parent = nullptr);
    ~PreviewPlayer() override;

    void setVideoSink(QVideoSink *sink);
    void setAudioOutput(QAudioOutput *output);
    void setLoops(int loops);
    void setSource(const QUrl &source);
    QUrl source() const { return m_source; }
    QMediaPlayer::PlaybackState playbackState() const { return m_state; }
    qint64 duration() const { return m_duration; }
    void setPosition(qint64 ms);

public slots:
    void play();
    void pause();
    void stop();

signals:
    void playbackStateChanged(QMediaPlayer::PlaybackState state);
    void mediaStatusChanged(QMediaPlayer::MediaStatus status);
    void errorOccurred(QMediaPlayer::Error error, const QString &errorString);

private:
    // the engine's side: lives on the preview's own thread (opening a file, starting and stopping
    // its sound)
    struct Engine;
    void run(std::function<void(Engine &)> job);
    void setState(QMediaPlayer::PlaybackState state);
    void applyAudio();
    void checkEnd();
    void soundEnds(int playing, int ms);
    void endPlay(int playing);
    void showFrame(const QImage &image);

    std::shared_ptr<Engine> m_engine;
    QThread *m_thread = nullptr;
    QObject *m_worker = nullptr; // on m_thread: the jobs run there, one at a time, in order
    QPointer<QVideoSink> m_sink;
    QPointer<QAudioOutput> m_output;
    QTimer *m_watch = nullptr;
    QUrl m_source;
    int m_loops = 1;
    int m_generation = 0; // a new source: what a job for the one before reports back is old news
    int m_playing = 0;    // a new play, pause or stop: the same, for a play's end or failure
    int m_endChecks = 0;  // checks that found this play's clip at its end
    qint64 m_duration = 0;
    QMediaPlayer::PlaybackState m_state = QMediaPlayer::StoppedState;
};

#endif // Q_OS_MAC

#endif // LETITEDIT_PREVIEWPLAYER_H
