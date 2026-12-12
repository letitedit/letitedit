/* Copyright (c) 2026 letitedit
 * SPDX-License-Identifier: GPL-3.0-or-later
 * letitedit on a Mac: the previews' player through the engine's sound output; see previewplayer.h.
 */
#include "letitedit/mac/previewplayer.h"

#include "Logger.h"

#include <CoreAudio/CoreAudio.h>
#include <Mlt.h>
#include <QAtomicInt>
#include <QAudioOutput>
#include <QCoreApplication>
#include <QImage>
#include <QList>
#include <QMutex>
#include <QPointer>
#include <QThread>
#include <QTimer>
#include <QVideoFrame>
#include <QVideoSink>

#include <utility>

namespace {

// a preview's pictures are small: decode and convert no more than this
constexpr int kLongSide = 640;

// The engine's sdl2_audio output (modules/sdl2): its own sound queue holds at least this many bytes
// (SDL_AUDIO_BUFFER_MIN_BYTES), or one device buffer if that is more; SDL's Core Audio output then
// keeps two device buffers queued (SDL_coreaudio.m, numAudioBuffers for a buffer over 15 ms).
constexpr int kEngineQueueBytes = 2048 * 2 * int(sizeof(float)) * 2;
constexpr int kDeviceBuffers = 2;

// The default output device's own delay, in ms: its latency, its safety offset, its stream's
// latency and its I/O buffer (what Core Audio adds after SDL hands it a buffer). 0 if unknown.
int outputLatencyMs()
{
    auto get = [](AudioObjectID object,
                  AudioObjectPropertySelector selector,
                  AudioObjectPropertyScope scope,
                  auto &value) {
        const AudioObjectPropertyAddress address = {selector,
                                                    scope,
                                                    kAudioObjectPropertyElementMain};
        UInt32 size = sizeof(value);
        return AudioObjectGetPropertyData(object, &address, 0, nullptr, &size, &value) == noErr;
    };
    AudioDeviceID device = kAudioObjectUnknown;
    if (!get(kAudioObjectSystemObject,
             kAudioHardwarePropertyDefaultOutputDevice,
             kAudioObjectPropertyScopeGlobal,
             device)
        || device == kAudioObjectUnknown)
        return 0;
    Float64 rate = 0;
    if (!get(device, kAudioDevicePropertyNominalSampleRate, kAudioObjectPropertyScopeGlobal, rate)
        || rate <= 0)
        return 0;
    UInt32 latency = 0, safety = 0, buffer = 0, streamLatency = 0;
    get(device, kAudioDevicePropertyLatency, kAudioObjectPropertyScopeOutput, latency);
    get(device, kAudioDevicePropertySafetyOffset, kAudioObjectPropertyScopeOutput, safety);
    get(device, kAudioDevicePropertyBufferFrameSize, kAudioObjectPropertyScopeGlobal, buffer);
    AudioStreamID stream = kAudioObjectUnknown; // the first output stream is enough
    if (get(device, kAudioDevicePropertyStreams, kAudioObjectPropertyScopeOutput, stream)
        && stream != kAudioObjectUnknown)
        get(stream, kAudioStreamPropertyLatency, kAudioObjectPropertyScopeGlobal, streamLatency);
    return qRound((double(latency) + safety + buffer + streamLatency) * 1000.0 / rate);
}

// A player that goes leaves its thread to close the engine and end; when the app quits, it waits
// for those threads
// (and the players that go after that close before they go), so no engine thread outlives the app's
// own shutdown.
bool quitting = false;

QList<QPointer<QThread>> &closingThreads()
{
    static QList<QPointer<QThread>> threads;
    return threads;
}

void watchQuit()
{
    static bool watching = false;
    if (watching || !QCoreApplication::instance())
        return;
    watching = true;
    QObject::connect(QCoreApplication::instance(), &QCoreApplication::aboutToQuit, []() {
        quitting = true;
        for (const QPointer<QThread> &thread : std::as_const(closingThreads()))
            if (thread)
                thread->wait(5000);
    });
}

} // namespace

// Everything the engine does happens here, on the preview's own thread (and the engine's threads it
// starts): opening
// a file and starting or stopping its sound device take long enough to be felt in the window.
struct PreviewPlayer::Engine
{
    QMutex lock;
    // cleared when the player goes: nothing is sent to it after that
    PreviewPlayer *owner = nullptr;
    std::unique_ptr<Mlt::Profile> profile;
    std::unique_ptr<Mlt::Producer> producer;
    std::unique_ptr<Mlt::Consumer> consumer;
    int width = 0;
    int height = 0;
    bool video = false;
    QAtomicInt framePending;
    // the play (its number) whose end hasn't reached the sound output yet; 0: none
    QAtomicInt endWatch;
    // from the moment the engine takes the clip's end to the moment it is heard, at most (ms)
    int drainMs = 0;

    // f(player) on the window's thread, if the player is still there
    void post(std::function<void(PreviewPlayer *)> f)
    {
        QMutexLocker locked(&lock);
        if (PreviewPlayer *p = owner)
            QMetaObject::invokeMethod(
                p, [p, f]() { f(p); }, Qt::QueuedConnection);
    }

    void halt()
    {
        endWatch.storeRelease(0);
        if (consumer && !consumer->is_stopped())
            consumer->stop();
        if (producer)
            producer->set_speed(0.0);
    }

    void close()
    {
        halt();
        consumer.reset();
        producer.reset();
    }

    bool open(const QString &file, bool video, int loops)
    {
        close();
        const QByteArray path = file.toUtf8();
        profile.reset(new Mlt::Profile());
        if (video) {
            // the clip's own rate and shape, made small
            Mlt::Producer probe(*profile, path.constData());
            if (probe.is_valid())
                profile->from_producer(probe);
            int w = profile->width(), h = profile->height();
            const double dar = profile->dar() > 0 ? profile->dar()
                                                  : (h > 0 ? double(w) / h : 16.0 / 9.0);
            if (dar >= 1.0) {
                w = qMin(kLongSide, qMax(w, 2));
                h = qRound(w / dar);
            } else {
                h = qMin(kLongSide, qMax(h, 2));
                w = qRound(h * dar);
            }
            profile->set_width(qMax(2, w & ~1));
            profile->set_height(qMax(2, h & ~1));
            profile->set_sample_aspect(1, 1);
            profile->set_display_aspect(profile->width(), profile->height());
            profile->set_progressive(1);
            profile->set_explicit(1);
        }
        width = profile->width();
        height = profile->height();
        producer.reset(new Mlt::Producer(*profile, path.constData()));
        if (!producer->is_valid()) {
            producer.reset();
            return false;
        }
        setLoops(loops);
        return true;
    }

    void setLoops(int loops)
    {
        if (producer)
            producer->set("eof", loops == QMediaPlayer::Infinite ? "loop" : "pause");
    }

    qint64 duration() const
    {
        if (!producer || profile->fps() <= 0)
            return 0;
        return qint64(producer->get_length() * 1000.0 / profile->fps());
    }

    bool atEnd() const
    {
        return producer && producer->get_length() > 0
               && producer->position() >= producer->get_length() - 1;
    }

    // How long the sound still in the engine plays once it has taken the clip's last frame and the
    // silent, paused frame after it, at most (#159): the rest of the engine's queue, SDL's two
    // device buffers and the output device's own delay. The engine's play position is that far
    // ahead of the speakers, so a one-shot preview stopped there lost its last 0.1-0.2 s.
    int soundLeftMs(bool sound) const
    {
        if (!sound || !consumer)
            return 0;
        const int rate = qMax(1, consumer->get_int("frequency"));
        const int channels = qMax(1, consumer->get_int("channels"));
        const int deviceFrames = qMax(0, consumer->get_int("audio_buffer"));
        const int queueFrames = qMax(deviceFrames, kEngineQueueBytes / (channels * 4));
        const int pausedFrame = profile->fps() > 0 ? qRound(rate / profile->fps()) : 0;
        const int frames = qMax(0, queueFrames - pausedFrame) + kDeviceBuffers * deviceFrames;
        return qRound(frames * 1000.0 / rate) + outputLatencyMs();
    }

    // false only when there is a clip but no sound output for it (a clip that didn't open was
    // reported by open)
    bool play(bool video, bool sound, double volume, int playing)
    {
        if (!producer)
            return true;
        if (!consumer) {
            consumer.reset(new Mlt::Consumer(*profile, "sdl2_audio"));
            if (!consumer->is_valid()) {
                consumer.reset();
                return false;
            }
            consumer->set("video_off", video ? 0 : 1);
            consumer->set("mlt_image_format", "rgba");
            consumer->set("rescale", "bilinear");
            consumer->set("scrub_audio", 0);
            consumer->connect(*producer);
            this->video = video;
            consumer->listen("consumer-frame-show", this, (mlt_listener) onFrameShow);
        }
        setAudio(sound, volume);
        // A sound-only preview never draws a picture, so the engine's deinterlacer never learns
        // that it needs no neighbouring frames; fetching the next frame of the one before the end
        // then paused the clip a frame early, and its last frame (up to 40 ms) played as silence
        // (#159).
        if (!this->video)
            producer->set("_need_previous_next", 0);
        // still playing out the last play's end (paused there, or moved since): start the engine
        // again, so its paused frames can't end this play
        if (!consumer->is_stopped() && producer->get_speed() == 0.0)
            consumer->stop();
        if (atEnd())
            producer->seek(0);
        drainMs = soundLeftMs(sound);
        endWatch.storeRelease(playing); // a looped clip never pauses; its end is ignored anyway
        producer->set_speed(1.0);
        if (consumer->is_stopped())
            consumer->start();
        return true;
    }

    // no output, or a muted one: the engine plays without opening a sound device at all
    void setAudio(bool sound, double volume)
    {
        if (!consumer)
            return;
        consumer->set("volume", sound ? volume : 0.0);
        consumer->set("audio_off", sound ? 0 : 1);
    }

    void seek(qint64 ms)
    {
        if (!producer)
            return;
        producer->seek(int(ms * profile->fps() / 1000.0));
        if (consumer && !consumer->is_stopped())
            consumer->purge();
    }

    // the engine's video thread: one picture for the sink, unless the window hasn't drawn the last
    // one yet. Its sound thread, once a one-shot clip has ended: the paused frame after the end,
    // whose (silent) sound it has just queued behind all of the clip's.
    static void onFrameShow(mlt_consumer, Engine *self, mlt_event_data data)
    {
        Mlt::Frame frame = Mlt::EventData(data).to_frame();
        if (!frame.is_valid())
            return;
        if (frame.get_double("_speed") == 0.0) {
            const int playing = self->endWatch.fetchAndStoreOrdered(0);
            if (playing) {
                const int ms = self->drainMs;
                self->post([playing, ms](PreviewPlayer *p) { p->soundEnds(playing, ms); });
            }
        }
        if (!self->video || !self->framePending.testAndSetOrdered(0, 1))
            return;
        mlt_image_format format = mlt_image_rgba;
        int w = self->width, h = self->height;
        const uint8_t *image = frame.get_image(format, w, h);
        if (!image || w <= 0 || h <= 0 || format != mlt_image_rgba) {
            self->framePending.storeRelease(0);
            return;
        }
        const QImage copy = QImage(image, w, h, w * 4, QImage::Format_RGBA8888).copy();
        self->post([self, copy](PreviewPlayer *p) {
            self->framePending.storeRelease(0);
            p->showFrame(copy);
        });
    }
};

PreviewPlayer::PreviewPlayer(QObject *parent)
    : QObject(parent)
    , m_engine(std::make_shared<Engine>())
{
    m_engine->owner = this;
    watchQuit();
    m_thread = new QThread; // no parent: it may finish closing the engine after this player is gone
    m_thread->setObjectName(QStringLiteral("letitedit preview"));
    m_worker = new QObject;
    m_worker->moveToThread(m_thread);
    connect(m_thread, &QThread::finished, m_worker, &QObject::deleteLater);
    connect(m_thread, &QThread::finished, m_thread, &QObject::deleteLater);
    m_thread->start();
    m_watch = new QTimer(this);
    m_watch->setInterval(100);
    connect(m_watch, &QTimer::timeout, this, &PreviewPlayer::checkEnd);
}

PreviewPlayer::~PreviewPlayer()
{
    {
        QMutexLocker locked(&m_engine->lock);
        m_engine->owner = nullptr;
    }
    // the last job: the engine's threads end, then this one. Stopping a sound device takes up to
    // about 150 ms, which
    // the window doesn't wait for, except while the app quits.
    QMetaObject::invokeMethod(
        m_worker,
        [engine = m_engine]() {
            engine->close();
            QThread::currentThread()->quit();
        },
        Qt::QueuedConnection);
    if (quitting) {
        m_thread->wait(5000);
        return;
    }
    closingThreads().removeAll(QPointer<QThread>());
    closingThreads().append(m_thread);
}

void PreviewPlayer::run(std::function<void(Engine &)> job)
{
    QMetaObject::invokeMethod(
        m_worker, [engine = m_engine, job]() { job(*engine); }, Qt::QueuedConnection);
}

void PreviewPlayer::setVideoSink(QVideoSink *sink)
{
    m_sink = sink;
}

void PreviewPlayer::setAudioOutput(QAudioOutput *output)
{
    if (m_output)
        disconnect(m_output, nullptr, this, nullptr);
    m_output = output;
    if (m_output) {
        connect(m_output, &QAudioOutput::volumeChanged, this, &PreviewPlayer::applyAudio);
        connect(m_output, &QAudioOutput::mutedChanged, this, &PreviewPlayer::applyAudio);
    }
    applyAudio();
}

void PreviewPlayer::setLoops(int loops)
{
    m_loops = loops;
    run([loops](Engine &e) { e.setLoops(loops); });
}

void PreviewPlayer::setSource(const QUrl &source)
{
    const int generation = ++m_generation;
    ++m_playing;
    m_watch->stop();
    m_source = source;
    m_duration = 0;
    setState(QMediaPlayer::StoppedState);
    if (source.isEmpty()) {
        run([](Engine &e) { e.close(); });
        emit mediaStatusChanged(QMediaPlayer::NoMedia);
        return;
    }
    const QString file = source.toLocalFile();
    const bool video = m_sink;
    const int loops = m_loops;
    run([file, video, loops, generation](Engine &e) {
        const bool ok = e.open(file, video, loops);
        const qint64 duration = e.duration();
        e.post([ok, duration, generation, file](PreviewPlayer *p) {
            if (generation != p->m_generation)
                return;
            if (ok) {
                p->m_duration = duration;
                emit p->mediaStatusChanged(QMediaPlayer::LoadedMedia);
                return;
            }
            LOG_WARNING() << "preview: the engine can't open" << file;
            p->m_watch->stop();
            p->setState(QMediaPlayer::StoppedState);
            emit p->mediaStatusChanged(QMediaPlayer::InvalidMedia);
            emit p->errorOccurred(QMediaPlayer::ResourceError,
                                  tr("This file can't be played here."));
        });
    });
}

void PreviewPlayer::setPosition(qint64 ms)
{
    run([ms](Engine &e) { e.seek(ms); });
}

void PreviewPlayer::play()
{
    if (m_source.isEmpty())
        return;
    const bool video = m_sink;
    const bool sound = m_output && !m_output->isMuted();
    const double volume = m_output ? double(m_output->volume()) : 0.0;
    const int generation = ++m_playing;
    m_endChecks = 0;
    run([video, sound, volume, generation](Engine &e) {
        if (e.play(video, sound, volume, generation))
            return;
        LOG_WARNING() << "preview: no sdl2_audio consumer";
        e.post([generation](PreviewPlayer *p) {
            if (generation != p->m_playing || p->m_state != QMediaPlayer::PlayingState)
                return;
            p->m_watch->stop();
            p->setState(QMediaPlayer::StoppedState);
            emit p->errorOccurred(QMediaPlayer::ResourceError,
                                  tr("No sound output for the preview."));
        });
    });
    m_watch->start();
    setState(QMediaPlayer::PlayingState);
}

void PreviewPlayer::pause()
{
    if (m_state != QMediaPlayer::PlayingState)
        return;
    ++m_playing;
    m_watch->stop();
    run([](Engine &e) { e.halt(); });
    setState(QMediaPlayer::PausedState);
}

void PreviewPlayer::stop()
{
    ++m_playing;
    m_watch->stop();
    run([](Engine &e) {
        e.halt();
        if (e.producer)
            e.producer->seek(0);
    });
    setState(QMediaPlayer::StoppedState);
}

void PreviewPlayer::setState(QMediaPlayer::PlaybackState state)
{
    if (state == m_state)
        return;
    m_state = state;
    emit playbackStateChanged(state);
}

void PreviewPlayer::applyAudio()
{
    const bool sound = m_output && !m_output->isMuted();
    const double volume = m_output ? double(m_output->volume()) : 0.0;
    run([sound, volume](Engine &e) { e.setAudio(sound, volume); });
}

// A clip that plays once stops at its end, as QMediaPlayer does: once its end has played, not when
// the engine has read it (#159). The engine says when it has taken the end (soundEnds). This is
// the safety net: an end the engine hasn't reported for about 2 s still stops.
void PreviewPlayer::checkEnd()
{
    if (m_state != QMediaPlayer::PlayingState || m_loops == QMediaPlayer::Infinite)
        return;
    const int generation = m_playing;
    run([generation](Engine &e) {
        if (!e.atEnd())
            return;
        e.post([generation](PreviewPlayer *p) {
            if (generation == p->m_playing && ++p->m_endChecks >= 20)
                p->endPlay(generation);
        });
    });
}

// the engine has taken the end of this play's clip; it is heard within ms
void PreviewPlayer::soundEnds(int playing, int ms)
{
    if (playing != m_playing || m_state != QMediaPlayer::PlayingState)
        return;
    m_watch->stop();
    LOG_DEBUG() << "preview: the end is in the sound output; stopping in" << ms << "ms";
    QTimer::singleShot(ms, this, [this, playing]() { endPlay(playing); });
}

void PreviewPlayer::endPlay(int playing)
{
    // only if this play is still the last one: nothing was asked since
    if (playing != m_playing || m_state != QMediaPlayer::PlayingState
        || m_loops == QMediaPlayer::Infinite)
        return;
    m_watch->stop();
    run([](Engine &e) { e.halt(); });
    setState(QMediaPlayer::StoppedState);
    emit mediaStatusChanged(QMediaPlayer::EndOfMedia);
}

void PreviewPlayer::showFrame(const QImage &image)
{
    if (m_sink && m_state == QMediaPlayer::PlayingState)
        m_sink->setVideoFrame(QVideoFrame(image));
}
