import Toybox.Application;
import Toybox.Lang;
import Toybox.WatchUi;

class FoodLoggerApp extends Application.AppBase {
    var recorder as Recorder?;

    function initialize() {
        AppBase.initialize();
    }

    function getInitialView() {
        recorder = new Recorder();
        var view = new MainView(recorder);
        recorder.setView(view);
        return [view, new MainDelegate(recorder)];
    }

    function onStop(state as Dictionary?) as Void {
        if (recorder != null) {
            recorder.stopIfRecording();
            recorder.outbox.flush();
        }
    }
}
