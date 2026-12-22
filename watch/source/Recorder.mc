import Toybox.Application;
import Toybox.Attention;
import Toybox.Audio;
import Toybox.Communications;
import Toybox.Lang;
import Toybox.Math;
import Toybox.PersistedContent;
import Toybox.System;
import Toybox.Time;
import Toybox.Timer;
import Toybox.WatchUi;

typedef WebData as Null or ByteArray or Dictionary or String or PersistedContent.Iterator;

// Records Ogg/Opus 16 kHz mono. Blocks go to the on-watch outbox first, then
// upload when the phone or Wi-Fi path is available.
class Recorder {
    // Keep the capture window small so encoded pages are drained promptly.
    const WINDOW_SIZE = 2000;
    const BLOCK_FLUSH_AT = 12288;

    var pendingBlock as ByteArray? = null;
    var view as MainView?;
    var outbox as Outbox;

    var recording = false;
    var noteId = "";
    var shownAt = 0;
    var lastInputAt = 0;
    var startAt = 0;
    var tick as Timer.Timer?;

    var lastError = "";
    var statusLine = "START — запись еды";
    var serverLine = "";
    var lastDrawAt = 0;

    function initialize() {
        lastInputAt = System.getTimer();
        outbox = new Outbox(self);
        outbox.closeInterrupted();
        var pending = outbox.pending();
        if (pending[0] > 0) {
            statusLine = "В очереди: " + pending[0];
        }
        if (!configured()) {
            statusLine = "Задайте URL сервера";
        }
        outbox.pump();
    }

    function setView(v as MainView) as Void {
        view = v;
    }

    function headline() as String {
        if (!configured()) {
            return "Настройка";
        }
        if (outbox.pending()[0] > 0) {
            return configured() ? "Отправка" : "В очереди";
        }
        if (serverLine.length() > 0) {
            return "Сохранено";
        }
        return "Готово";
    }

    function baseUrl() as String {
        var u = Application.Properties.getValue("serverUrl");
        if (!(u instanceof String)) {
            return "";
        }
        var s = u as String;
        while (s.length() > 0 && s.substring(s.length() - 1, s.length()).equals("/")) {
            s = s.substring(0, s.length() - 1) as String;
        }
        return s;
    }

    function token() as String {
        var t = Application.Properties.getValue("token");
        return t == null ? "" : t as String;
    }

    function configured() as Boolean {
        return baseUrl().length() > 0;
    }

    function headers(contentType as String) as Dictionary {
        var h = {"X-Utc-Offset" => (System.getClockTime().timeZoneOffset / 60).toString()};
        if (contentType.length() > 0) {
            h["Content-Type"] = contentType;
        }
        if (token().length() > 0) {
            h["Authorization"] = "Bearer " + token();
        }
        return h;
    }

    function refresh() as Void {
        var now = System.getTimer();
        if (now - lastDrawAt >= 1000) {
            lastDrawAt = now;
            WatchUi.requestUpdate();
        }
    }

    function refreshNow() as Void {
        lastDrawAt = System.getTimer();
        WatchUi.requestUpdate();
    }

    function buzz(pulses as Number) as Void {
        if (Attention has :vibrate) {
            var pattern = [] as Array<Attention.VibeProfile>;
            for (var i = 0; i < pulses; i++) {
                if (i > 0) {
                    pattern.add(new Attention.VibeProfile(0, 180));
                }
                pattern.add(new Attention.VibeProfile(80, 250));
            }
            Attention.vibrate(pattern);
        }
    }

    function start() as Void {
        var fmt = {
            :containerFormat => Audio.CONTAINER_OGG,
            :codec => Audio.CODEC_OPUS,
            :frequency => Audio.FREQ_16_KHZ,
            :channels => Audio.CHANNEL_MONO
        };
        try {
            if (!Audio.Capture.isFormatSupported(fmt)) {
                statusLine = "Ogg/Opus не поддерживается";
                refreshNow();
                return;
            }
            var filters = [];
            var supported = Audio.Capture.getSupportedFilters();
            for (var i = 0; i < supported.size(); i++) {
                if (supported[i] == Audio.Capture.FILTER_NREC) {
                    filters.add(Audio.Capture.FILTER_NREC);
                }
            }
            Audio.Capture.initializeAudioCapture(self, {
                :format => fmt,
                :windowSize => WINDOW_SIZE,
                :windowFilledBehavior => Audio.Capture.WINDOW_FILLED_CONTINUE,
                :filters => filters
            });
            noteId = Time.now().value().toString() + "-" + (Math.rand() % 10000).toString();
            serverLine = "";
            lastError = "";
            pendingBlock = null;
            outbox.openNote(noteId);
            Audio.Capture.start();
            recording = true;
            statusLine = "Запись...";
            startAt = System.getTimer();
            tick = new Timer.Timer();
            (tick as Timer.Timer).start(method(:onTick), 1000, true);
            buzz(1);
        } catch (e) {
            statusLine = "Старт не удался";
            lastError = e.getErrorMessage();
        }
        refreshNow();
    }

    function onTick() as Void {
        if (recording) {
            refreshNow();
        } else {
            stopTick();
        }
    }

    function stopTick() as Void {
        if (tick != null) {
            (tick as Timer.Timer).stop();
            tick = null;
        }
    }

    function stop() as Void {
        stopTick();
        try {
            Audio.Capture.stop();
        } catch (e) {
            lastError = "stop: " + e.getErrorMessage();
        }
        recording = false;
        if (!configured()) {
            statusLine = "В очереди";
        } else {
            statusLine = "Отправка...";
        }
        buzz(2);
        outbox.pump();
        refreshNow();
    }

    function stopIfRecording() as Void {
        if (recording) {
            stop();
        }
    }

    function onData(audioData as ByteArray) as Void {
        if (pendingBlock == null) {
            pendingBlock = []b;
        }
        (pendingBlock as ByteArray).addAll(audioData);
        if ((pendingBlock as ByteArray).size() >= BLOCK_FLUSH_AT) {
            if (!flushBlock()) {
                lastError = "Память заполнена";
                stop();
            }
        }
        refresh();
    }

    function onError(error as Audio.Capture.Error) as Void {
        lastError = "Ошибка записи " + error;
        recording = false;
        stopTick();
        flushBlock();
        outbox.closeNote(noteId);
        refreshNow();
    }

    function onComplete() as Void {
        flushBlock();
        outbox.closeNote(noteId);
        refreshNow();
    }

    function flushBlock() as Boolean {
        var block = pendingBlock;
        pendingBlock = null;
        if (block == null || block.size() == 0) {
            return true;
        }
        return outbox.append(noteId, block);
    }

    function noteFinished(id as String, line as String) as Void {
        serverLine = line;
        if (!recording) {
            var pending = outbox.pending();
            if (pending[0] > 0) {
                statusLine = "Отправка...";
            } else {
                statusLine = "Сохранено";
            }
        }
        refreshNow();
    }

    var pingStartAt = 0;

    function ping() as Void {
        if (!configured()) {
            serverLine = "Нет URL сервера";
            refreshNow();
            return;
        }
        pingStartAt = System.getTimer();
        serverLine = "Проверка...";
        refreshNow();
        Communications.makeWebRequest(baseUrl() + "/ping", null, {
            :method => Communications.HTTP_REQUEST_METHOD_GET,
            :headers => headers(""),
            :responseType => Communications.HTTP_RESPONSE_CONTENT_TYPE_JSON
        }, method(:onPing));
    }

    function onPing(code as Number, data as WebData) as Void {
        var ms = System.getTimer() - pingStartAt;
        if (code == 200) {
            serverLine = "Связь есть, " + ms + " мс";
        } else if (code == 401 || code == 403) {
            serverLine = "Токен отклонён";
        } else {
            serverLine = "Нет связи (" + code + ")";
        }
        refreshNow();
    }
}
