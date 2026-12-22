import Toybox.Application;
import Toybox.Communications;
import Toybox.Lang;
import Toybox.System;
import Toybox.Timer;

// Store-then-send queue. A block is deleted only after HTTP 200.
// Layout:
//   "outbox"         Array of note ids
//   "m:<id>"         {w written, s sent, c closed, f failures, d done tries}
//   "b:<id>:<seq>"   ByteArray block
class Outbox {
    const META_SAVE_EVERY = 10;
    const BACKOFF_START_MS = 2000;
    const BACKOFF_MAX_MS = 60000;
    const MAX_DONE_TRIES = 5;
    const CHUNK_TIMEOUT_MS = 10000;
    // Transcription and food conversion run during /done, so allow longer.
    const DONE_TIMEOUT_MS = 90000;
    const QUIET_FAIL_MS = 60000;

    var rec as Recorder;
    var sending = false;
    var waiting = false;
    var backoffMs = BACKOFF_START_MS;
    var timer as Timer.Timer;
    var failingSince = 0;

    var curNote = "";
    var curSeq = -1;
    var curKind = "";

    var ids as Array<String>? = null;
    var metas as Dictionary = {};
    var dirty as Dictionary = {};
    var changes = 0;

    function initialize(recorder as Recorder) {
        rec = recorder;
        timer = new Timer.Timer();
    }

    function noteIds() as Array<String> {
        if (ids == null) {
            var stored = Application.Storage.getValue("outbox");
            ids = stored == null ? ([] as Array<String>) : (stored as Array<String>);
        }
        return ids as Array<String>;
    }

    function saveIds() as Void {
        Application.Storage.setValue("outbox", noteIds());
    }

    function meta(id as String) as Dictionary {
        var m = metas[id];
        if (m == null) {
            m = Application.Storage.getValue("m:" + id);
            if (m == null) {
                m = {"w" => 0, "s" => 0, "c" => false, "f" => 0};
            }
            metas[id] = m;
        }
        return m as Dictionary;
    }

    function touchMeta(id as String, m as Dictionary) as Void {
        metas[id] = m;
        dirty[id] = true;
        changes += 1;
        if (changes >= META_SAVE_EVERY) {
            flush();
        }
    }

    function saveMeta(id as String, m as Dictionary) as Void {
        metas[id] = m;
        dirty.remove(id);
        Application.Storage.setValue("m:" + id, m);
    }

    function flush() as Void {
        var keys = dirty.keys();
        for (var i = 0; i < keys.size(); i++) {
            var id = keys[i] as String;
            if (metas[id] != null) {
                Application.Storage.setValue("m:" + id, metas[id]);
            }
        }
        dirty = {};
        changes = 0;
    }

    function blockKey(id as String, seq as Number) as String {
        return "b:" + id + ":" + seq;
    }

    function openNote(id as String) as Void {
        noteIds().add(id);
        saveIds();
        saveMeta(id, {"w" => 0, "s" => 0, "c" => false, "f" => 0});
    }

    function append(id as String, bytes as ByteArray) as Boolean {
        var m = meta(id);
        var seq = m["w"] as Number;
        try {
            Application.Storage.setValue(blockKey(id, seq), bytes);
        } catch (e) {
            return false;
        }
        m["w"] = seq + 1;
        touchMeta(id, m);
        pump();
        return true;
    }

    function closeNote(id as String) as Void {
        var m = meta(id);
        m["c"] = true;
        saveMeta(id, m);
        pump();
    }

    function closeInterrupted() as Void {
        var list = noteIds();
        for (var i = 0; i < list.size(); i++) {
            var m = meta(list[i]);
            var written = m["w"] as Number;
            var found = written;
            while (Application.Storage.getValue(blockKey(list[i], found)) != null) {
                found += 1;
            }
            if (found != written || !(m["c"] as Boolean)) {
                m["w"] = found;
                m["c"] = true;
                saveMeta(list[i], m);
            }
        }
    }

    function pending() as Array<Number> {
        var list = noteIds();
        var blocks = 0;
        for (var i = 0; i < list.size(); i++) {
            var m = meta(list[i]);
            blocks += (m["w"] as Number) - (m["s"] as Number);
        }
        return [list.size(), blocks];
    }

    function pump() as Void {
        if (sending || waiting || rec.recording) {
            return;
        }
        if (!rec.configured()) {
            return;
        }
        var list = noteIds();
        if (list.size() == 0) {
            return;
        }
        var id = list[0];
        var m = meta(id);
        var written = m["w"] as Number;
        var sent = m["s"] as Number;
        if (sent < written) {
            sendChunk(id, sent);
        } else if (m["c"] as Boolean) {
            sendDone(id, written);
        }
    }

    function sendChunk(id as String, seq as Number) as Void {
        var data = Application.Storage.getValue(blockKey(id, seq));
        if (!(data instanceof ByteArray)) {
            markSent(id);
            pump();
            return;
        }
        startRequest(id, seq, "chunk");
        try {
            Communications.makeWebRequest(rec.baseUrl() + "/chunk?note=" + id + "&seq=" + seq, null, {
                :method => Communications.HTTP_REQUEST_METHOD_POST,
                :headers => rec.headers("application/octet-stream"),
                :body => data,
                :responseType => Communications.HTTP_RESPONSE_CONTENT_TYPE_JSON
            }, method(:onChunkSent));
        } catch (e) {
            endRequest();
            fail(id, "Request: " + e.getErrorMessage(), null);
        }
    }

    function startRequest(id as String, seq as Number, kind as String) as Void {
        sending = true;
        curNote = id;
        curSeq = seq;
        curKind = kind;
        timer.stop();
        timer.start(method(:onReplyTimeout), timeoutMs(kind), false);
    }

    function timeoutMs(kind as String) as Number {
        return kind.equals("done") ? DONE_TIMEOUT_MS : CHUNK_TIMEOUT_MS;
    }

    function endRequest() as Void {
        timer.stop();
        sending = false;
    }

    function onReplyTimeout() as Void {
        if (!sending) {
            return;
        }
        sending = false;
        Communications.cancelAllRequests();
        fail(curNote, "No reply", 0);
    }

    function isStale(kind as String, data as WebData) as Boolean {
        if (!sending || !curKind.equals(kind)) {
            return true;
        }
        if (kind.equals("chunk") && data instanceof Dictionary) {
            var seq = (data as Dictionary)["seq"];
            if (seq != null && seq != curSeq) {
                return true;
            }
        }
        return false;
    }

    function onChunkSent(code as Number, data as WebData) as Void {
        if (isStale("chunk", data)) {
            return;
        }
        endRequest();
        if (code == 200) {
            Application.Storage.deleteValue(blockKey(curNote, curSeq));
            markSent(curNote);
            succeeded();
            pump();
        } else {
            fail(curNote, "Send " + code, code);
        }
        rec.refresh();
    }

    function markSent(id as String) as Void {
        var m = meta(id);
        m["s"] = (m["s"] as Number) + 1;
        touchMeta(id, m);
    }

    function sendDone(id as String, count as Number) as Void {
        startRequest(id, -1, "done");
        try {
            Communications.makeWebRequest(rec.baseUrl() + "/done?note=" + id + "&count=" + count, null, {
                :method => Communications.HTTP_REQUEST_METHOD_POST,
                :headers => rec.headers("application/json"),
                :body => "{}",
                :responseType => Communications.HTTP_RESPONSE_CONTENT_TYPE_JSON
            }, method(:onDone));
        } catch (e) {
            endRequest();
            fail(id, "Request: " + e.getErrorMessage(), null);
        }
    }

    function onDone(code as Number, data as WebData) as Void {
        if (isStale("done", data)) {
            return;
        }
        endRequest();
        if (code == 200) {
            var line = "Сохранено";
            if (data instanceof Dictionary && (data as Dictionary)["line"] instanceof String) {
                line = (data as Dictionary)["line"] as String;
            }
            removeNote(curNote);
            succeeded();
            rec.noteFinished(curNote, line);
            pump();
        } else {
            var m = meta(curNote);
            var tries = (m["d"] == null ? 0 : m["d"] as Number) + 1;
            m["d"] = tries;
            saveMeta(curNote, m);
            if (tries >= MAX_DONE_TRIES) {
                removeNote(curNote);
                rec.lastError = "Сервер не завершил запись";
                pump();
            } else {
                fail(curNote, "Finish " + code, code);
            }
        }
        rec.refresh();
    }

    function succeeded() as Void {
        backoffMs = BACKOFF_START_MS;
        failingSince = 0;
        rec.lastError = "";
    }

    function screenMessage(code as Number?) as String {
        if (code == null) {
            return "Проверьте URL сервера";
        }
        if (code == 401 || code == 403) {
            return "Токен отклонён";
        }
        if (code == 404) {
            return "URL не найден";
        }
        if (code >= 400 && code < 500) {
            return "Сервер отказал (" + code + ")";
        }
        if (System.getTimer() - failingSince < QUIET_FAIL_MS) {
            return "";
        }
        if (code == -104 || code == -101 || code == -2) {
            return "Телефон не в сети. Запись на часах";
        }
        return "Нет связи. Запись на часах";
    }

    function removeNote(id as String) as Void {
        var m = meta(id);
        var written = m["w"] as Number;
        for (var seq = 0; seq < written; seq++) {
            Application.Storage.deleteValue(blockKey(id, seq));
        }
        Application.Storage.deleteValue("m:" + id);
        metas.remove(id);
        dirty.remove(id);
        noteIds().remove(id);
        saveIds();
    }

    function fail(id as String, why as String, code as Number?) as Void {
        var m = meta(id);
        m["f"] = (m["f"] as Number) + 1;
        saveMeta(id, m);
        if (failingSince == 0) {
            failingSince = System.getTimer();
        }
        rec.lastError = screenMessage(code);
        rec.statusLine = rec.configured() ? "В очереди" : "В очереди";
        System.println("outbox: " + id + " " + why);
        waiting = true;
        timer.start(method(:retry), backoffMs, false);
        backoffMs = backoffMs * 2 > BACKOFF_MAX_MS ? BACKOFF_MAX_MS : backoffMs * 2;
        rec.refreshNow();
    }

    function retry() as Void {
        waiting = false;
        pump();
    }
}
