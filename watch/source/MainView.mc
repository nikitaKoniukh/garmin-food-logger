import Toybox.Graphics;
import Toybox.Lang;
import Toybox.System;
import Toybox.WatchUi;

class MainView extends WatchUi.View {
    var rec as Recorder;

    function initialize(recorder as Recorder) {
        View.initialize();
        rec = recorder;
    }

    function onShow() as Void {
        rec.shownAt = System.getTimer();
    }

    function onUpdate(dc as Dc) as Void {
        dc.setColor(Graphics.COLOR_WHITE, Graphics.COLOR_BLACK);
        dc.clear();
        var w = dc.getWidth();
        var h = dc.getHeight();
        var cx = w / 2;
        var small = Graphics.FONT_XTINY;
        var sh = dc.getFontHeight(small);
        var center = Graphics.TEXT_JUSTIFY_CENTER | Graphics.TEXT_JUSTIFY_VCENTER;
        var pending = rec.outbox.pending();

        if (rec.recording) {
            var secs = (System.getTimer() - rec.startAt) / 1000;
            var clock = (secs / 60) + ":" + (secs % 60).format("%02d");
            dc.setColor(Graphics.COLOR_RED, Graphics.COLOR_TRANSPARENT);
            dc.fillCircle(cx, h / 2 - 36, 10);
            dc.setColor(Graphics.COLOR_WHITE, Graphics.COLOR_TRANSPARENT);
            dc.drawText(cx, h / 2, Graphics.FONT_NUMBER_MEDIUM, clock, center);
            dc.setColor(Graphics.COLOR_LT_GRAY, Graphics.COLOR_TRANSPARENT);
            dc.drawText(cx, h / 2 + 42, small, "STOP — сохранить", center);
            dc.drawText(cx, h * 3 / 10, Graphics.FONT_MEDIUM, "Запись", center);
        } else {
            dc.setColor(Graphics.COLOR_WHITE, Graphics.COLOR_TRANSPARENT);
            dc.drawText(cx, h / 2 - 28, Graphics.FONT_MEDIUM, rec.headline(), center);
            dc.setColor(Graphics.COLOR_LT_GRAY, Graphics.COLOR_TRANSPARENT);
            dc.drawText(cx, h / 2 + 8, small, rec.statusLine, center);

            var y = h / 2 + sh * 2 + 10;
            if (rec.lastError.length() > 0) {
                dc.setColor(Graphics.COLOR_RED, Graphics.COLOR_TRANSPARENT);
                dc.drawText(cx, y, small, rec.lastError, center);
            } else if (pending[0] > 0) {
                dc.setColor(Graphics.COLOR_BLUE, Graphics.COLOR_TRANSPARENT);
                var queued = rec.configured() ? "Отправка..." : "В очереди";
                dc.drawText(cx, y, small, queued + " (" + pending[0] + ")", center);
            } else if (rec.serverLine.length() > 0) {
                dc.setColor(Graphics.COLOR_GREEN, Graphics.COLOR_TRANSPARENT);
                dc.drawText(cx, y, small, rec.serverLine, center);
            }

            dc.setColor(Graphics.COLOR_DK_GRAY, Graphics.COLOR_TRANSPARENT);
            dc.drawText(cx, h * 78 / 100, small, "START — запись", center);
        }
    }
}

class MainDelegate extends WatchUi.BehaviorDelegate {
    var rec as Recorder;
    const GUARD_MS = 800;
    var enterPressSeen = false;

    function initialize(recorder as Recorder) {
        BehaviorDelegate.initialize();
        rec = recorder;
    }

    function onKeyPressed(evt as WatchUi.KeyEvent) as Boolean {
        if (evt.getKey() == WatchUi.KEY_ENTER) {
            enterPressSeen = true;
        }
        rec.lastInputAt = System.getTimer();
        return false;
    }

    function onKey(evt as WatchUi.KeyEvent) as Boolean {
        if (evt.getKey() != WatchUi.KEY_ENTER) {
            return false;
        }
        rec.lastInputAt = System.getTimer();
        if (rec.recording) {
            rec.stop();
            return true;
        }
        startPress();
        return true;
    }

    function onSelect() as Boolean {
        rec.lastInputAt = System.getTimer();
        if (rec.recording) {
            rec.stop();
        } else {
            startPress();
        }
        return true;
    }

    function onTap(evt as WatchUi.ClickEvent) as Boolean {
        rec.lastInputAt = System.getTimer();
        if (rec.recording) {
            rec.stop();
        } else {
            startPress();
        }
        return true;
    }

    function startPress() as Void {
        if (System.getTimer() - rec.shownAt < GUARD_MS) {
            return;
        }
        rec.start();
    }

    function onMenu() as Boolean {
        rec.lastInputAt = System.getTimer();
        var menu = new WatchUi.Menu2({:title => "Food Logger"});
        menu.addItem(new WatchUi.MenuItem("Проверить связь", null, :ping, null));
        WatchUi.pushView(menu, new MainMenuDelegate(rec), WatchUi.SLIDE_UP);
        return true;
    }
}

class MainMenuDelegate extends WatchUi.Menu2InputDelegate {
    var rec as Recorder;

    function initialize(recorder as Recorder) {
        Menu2InputDelegate.initialize();
        rec = recorder;
    }

    function onSelect(item as WatchUi.MenuItem) as Void {
        WatchUi.popView(WatchUi.SLIDE_DOWN);
        if (item.getId() == :ping) {
            rec.ping();
        }
        rec.refreshNow();
    }

    function onBack() as Void {
        WatchUi.popView(WatchUi.SLIDE_DOWN);
    }
}
