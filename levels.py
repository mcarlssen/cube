"""Measure how loud the microphone and the Mac's own audio are, for the Blackbox station.

Blackbox writes its recording to disk only every 10 seconds, so this listens for itself. It keeps
loudness values only, never audio. Blackbox detects calls by looking for apps that use the
microphone and play sound at the same time; this never plays sound, so it doesn't look like a call.
"""
import sys
import threading
import time
from functools import cache

import numpy

YOU, MAC = 0, 1
BARS = 44
BAR_SECONDS = 0.125
QUIETEST, LOUDEST = -60, -12  # dBFS; speech is usually near -36
UNUSED_AFTER = 5  # seconds without a request, such as when another station is selected
RETRY_AFTER = 10
PERMISSION_DENIED = -3801


def height(samples):
    """Loudness of float samples, from 0 (quiet) to 1 (loud)."""
    if not len(samples):
        return 0.0
    rms = float(numpy.sqrt(numpy.mean(numpy.square(samples, dtype="f8"))))
    return float(numpy.clip((20 * numpy.log10(max(rms, 1e-9)) - QUIETEST) / (LOUDEST - QUIETEST), 0, 1))


class History:
    """The loudest moment of each source in each slice of time."""

    def __init__(self):
        self.slices, self.lock = {}, threading.Lock()

    def record(self, source, value, now):
        index = int(now / BAR_SECONDS)
        with self.lock:
            bar = self.slices.setdefault(index, [0.0, 0.0])
            bar[source] = max(bar[source], value)
            for old in [i for i in self.slices if i < index - 2 * BARS]:
                del self.slices[old]

    def recent(self, now):
        """Finished slices, oldest first, as (you, mac) pairs."""
        end = int(now / BAR_SECONDS)
        with self.lock:
            return [tuple(self.slices.get(i, (0.0, 0.0))) for i in range(end - BARS, end)]


class Listener:
    """Captures only while someone keeps asking for bars, so the mic isn't left on."""

    def __init__(self):
        self.history = History()
        self.stream = None
        self.heard_at = self.wanted_at = self.retry_at = 0
        self.starting = self.denied = False

    def bars(self):
        """Recent levels, or None when nothing is being captured."""
        now = self.wanted_at = time.monotonic()
        if not self.denied and not self.starting and now >= self.retry_at and now - self.heard_at > UNUSED_AFTER:
            self.retry_at = now + RETRY_AFTER
            self.start()
        return self.history.recent(now) if now - self.heard_at < 2 else None

    def start(self):
        import AppKit
        import CoreMedia
        import ScreenCaptureKit as sck

        self.stop()
        self.starting = True  # a permission prompt can hold this up for minutes
        AppKit.NSApplication.sharedApplication()  # ScreenCaptureKit aborts without a window server connection

        def ready(content, error):
            if error or not content.displays():
                return self.failed(error)
            config = sck.SCStreamConfiguration.alloc().init()
            # Video can't be turned off, so ask for as little as possible.
            config.setWidth_(2)
            config.setHeight_(2)
            config.setMinimumFrameInterval_(CoreMedia.CMTimeMake(1, 1))
            config.setCapturesAudio_(True)
            config.setCaptureMicrophone_(True)
            screen = sck.SCContentFilter.alloc().initWithDisplay_excludingWindows_(content.displays()[0], [])
            output = output_class().alloc().init()
            output.listener = self
            stream = sck.SCStream.alloc().initWithFilter_configuration_delegate_(screen, config, output)
            for kind in (sck.SCStreamOutputTypeScreen, sck.SCStreamOutputTypeAudio, sck.SCStreamOutputTypeMicrophone):
                added, problem = stream.addStreamOutput_type_sampleHandlerQueue_error_(output, kind, None, None)
                if not added:
                    return self.failed(problem)
            self.stream, self.output = stream, output  # the stream doesn't keep its delegate alive
            stream.startCaptureWithCompletionHandler_(started)

        def started(error):
            self.starting = False
            if error:
                self.failed(error)

        sck.SCShareableContent.getShareableContentWithCompletionHandler_(ready)

    def stop(self):
        stream, self.stream = self.stream, None
        if stream:
            stream.stopCaptureWithCompletionHandler_(lambda error: None)

    def failed(self, error):
        self.stream, self.starting = None, False
        if error and error.code() == PERMISSION_DENIED:
            self.denied = True
            print("macOS blocked the sound levels. Allow Terminal under Screen & System Audio Recording and "
                  "Microphone\nin System Settings > Privacy & Security, then restart this script.", file=sys.stderr)
        else:
            print("Sound levels stopped:", error.localizedDescription() if error else "no display", file=sys.stderr)

    def hear(self, source, samples):
        now = time.monotonic()
        if now - self.wanted_at > UNUSED_AFTER:
            return self.stop()
        self.heard_at = now
        self.history.record(source, height(samples), now)


@cache
def output_class():
    """Defined on first use because it needs macOS, and only once because Objective-C allows no more."""
    import CoreMedia
    import objc
    import ScreenCaptureKit as sck
    from Foundation import NSObject

    protocols = [objc.protocolNamed("SCStreamOutput"), objc.protocolNamed("SCStreamDelegate")]

    class CubeLevelOutput(NSObject, protocols=protocols):
        def stream_didOutputSampleBuffer_ofType_(self, stream, buffer, kind):
            if kind == sck.SCStreamOutputTypeScreen or stream != self.listener.stream:
                return
            block = CoreMedia.CMSampleBufferGetDataBuffer(buffer)
            if block is None:
                return
            status, data = CoreMedia.CMBlockBufferCopyDataBytes(
                block, 0, CoreMedia.CMBlockBufferGetDataLength(block), None)
            if status == 0:
                # ponytail: assumes 32-bit float samples, as Blackbox does; read the format if a mic shows noise
                samples = numpy.frombuffer(data, "f4")
                self.listener.hear(YOU if kind == sck.SCStreamOutputTypeMicrophone else MAC, samples)

        def stream_didStopWithError_(self, stream, error):
            if stream == self.listener.stream:
                self.listener.failed(error)

    return CubeLevelOutput
